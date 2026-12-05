"""Dedicated Local Ollama Provider, Health, Model, Stream Parser & Hardware Resource Manager (Phase 19.10).

Enforces strictly local inference through Ollama (`http://127.0.0.1:11434`) using
`deepseek-r1:8b` (or local custom `terra-deepseek`), with:
- Sync & async `/api/chat` (streaming NDJSON and non-streaming) via `httpx`.
- `<think>...</think>` and Ollama native `thinking` isolation (never leaks private CoT).
- Hardware-aware `OllamaResourceManager` calibrated for 32 GB RAM / 4 GB VRAM Quadro P2000
  (`num_ctx=4096`, `max_concurrency=1`, bounded FIFO queue, RAM pressure protection).
- Localhost-only URL enforcement and explicit rejection of `:cloud` models.
- Zero silent fallback to paid cloud APIs (Gemini, OpenAI, DeepSeek Cloud).
"""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from contextlib import asynccontextmanager, contextmanager
import contextvars
from dataclasses import dataclass
import hashlib
import json
import logging
import re
import threading
import time
from typing import Any, AsyncIterator, Dict, Iterator, List, Optional, Tuple

import httpx
from pydantic import BaseModel, ConfigDict, Field

from packages.config.settings import get_settings, validate_loopback_url
from packages.observability.metrics import metrics_registry
from packages.providers.llm import (
    BaseLLMProvider,
    CircuitBreaker,
    LLMAuthenticationError,
    LLMCircuitBreakerError,
    LLMConfigurationError,
    LLMInvalidRequestError,
    LLMOutputValidationError,
    LLMProviderError,
    LLMRateLimitError,
    LLMTimeoutError,
    MAX_REQUEST_PAYLOAD_BYTES,
    MAX_RESPONSE_CHARS,
    ModelTaskRouter,
    TaskType,
    TokenCostAccountant,
    sanitize_provider_error,
)
from packages.schemas.llm import (
    LLMProviderStatus,
    LLMRequest,
    LLMResponse,
    LLMUsage,
)

logger = logging.getLogger(__name__)

DEFAULT_OLLAMA_BASE_URL = "http://127.0.0.1:11434"
DEFAULT_OLLAMA_MODEL = "deepseek-r1:8b"
DEFAULT_OLLAMA_NUM_CTX = 4096

# Regex patterns to isolate DeepSeek reasoning tokens cleanly
_THINK_BLOCK_RE = re.compile(r"<think>([\s\S]*?)</think>", re.IGNORECASE)
_THINK_UNCLOSED_RE = re.compile(r"<think>[\s\S]*$", re.IGNORECASE)
_DS_THOUGHT_RE = re.compile(
    r"<[|｜]begin_of_thought[|｜]>([\s\S]*?)<[|｜]end_of_thought[|｜]>",
    re.IGNORECASE,
)


class LLMModelUnavailableError(LLMConfigurationError):
    """Raised when the requested local Ollama model is missing or remote-cloud only."""


class LLMResourceExhaustedError(LLMProviderError):
    """Raised on concurrency queue saturation, OOM, or VRAM exhaustion. Transient."""

    def __init__(self, message: str, provider_id: str = "ollama", model_id: str = DEFAULT_OLLAMA_MODEL):
        super().__init__(
            message=message,
            provider_id=provider_id,
            model_id=model_id,
            is_transient=True,
            status_code=503,
        )


class OllamaStreamChunk(BaseModel):
    """Parsed chunk emitted during streaming `/api/chat` execution."""

    model_config = ConfigDict(extra="forbid")

    delta_content: str = Field(default="")
    delta_thinking: str = Field(default="")
    done: bool = Field(default=False)
    done_reason: Optional[str] = Field(default=None)
    tool_calls: List[Dict[str, Any]] = Field(default_factory=list)
    prompt_eval_count: int = Field(default=0, ge=0)
    eval_count: int = Field(default=0, ge=0)


class OllamaHealthReport(BaseModel):
    """Structured diagnostic outcome of a local Ollama health probe."""

    model_config = ConfigDict(extra="forbid")

    reachable: bool
    base_url: str
    version: Optional[str] = None
    local_models: List[str] = Field(default_factory=list)
    loaded_models: List[Dict[str, Any]] = Field(default_factory=list)
    latency_ms: float = 0.0
    error: Optional[str] = None


def validate_local_ollama_url(base_url: str, local_only: bool = True) -> str:
    """Ensure Ollama base URL is valid HTTP(S) and strictly loopback when local_only is enabled."""
    clean = (base_url or "").strip().rstrip("/")
    if not clean:
        raise LLMConfigurationError("Ollama base_url must not be empty.", provider_id="ollama")
    if local_only:
        try:
            return validate_loopback_url(clean)
        except ValueError as exc:
            raise LLMConfigurationError(str(exc), provider_id="ollama") from exc
    return clean


def validate_local_model_name(model_name: str, local_only: bool = True) -> str:
    """Reject cloud-hosted model identifiers or remote prefixes when enforcing local inference."""
    clean = (model_name or "").strip()
    if not clean:
        raise LLMConfigurationError("Ollama model identifier cannot be empty.", provider_id="ollama")
    lowered = clean.lower()
    if local_only and (
        lowered.endswith(":cloud")
        or "cloud" in lowered.split(":")[-1:]
        or lowered.startswith(("gemini-", "gpt-", "deepseek-chat", "deepseek-reasoner", "claude-"))
    ):
        raise LLMModelUnavailableError(
            f"Model '{clean}' is disallowed in local-only mode. Use local Ollama model such as '{DEFAULT_OLLAMA_MODEL}'.",
            provider_id="ollama",
            model_id=clean,
        )
    return clean


def _classify_ollama_http_error(status_code: int, body_text: str, model_id: str) -> LLMProviderError:
    """Translate HTTP error status and Ollama error body into typed provider exceptions."""
    snippet = sanitize_provider_error((body_text or "")[:300])
    lower_body = snippet.lower()

    if status_code == 404 or ("model" in lower_body and "not found" in lower_body):
        return LLMModelUnavailableError(
            f"Local Ollama model '{model_id}' is not installed/available: {snippet}. Run `ollama pull {model_id}`.",
            provider_id="ollama",
            model_id=model_id,
            status_code=status_code,
        )
    if any(tok in lower_body for tok in ("out of memory", "requires more system memory", "cuda", "vram", "oom")):
        return LLMResourceExhaustedError(
            f"Ollama exhausted RAM/VRAM loading '{model_id}': {snippet}",
            model_id=model_id,
        )
    if status_code in (401, 403):
        return LLMAuthenticationError(
            f"Ollama authentication rejected (HTTP {status_code}).",
            provider_id="ollama",
            model_id=model_id,
            status_code=status_code,
        )
    if status_code == 429:
        return LLMRateLimitError(
            f"Ollama busy / rate limited (HTTP 429): {snippet}",
            provider_id="ollama",
            model_id=model_id,
        )
    if status_code == 400:
        return LLMInvalidRequestError(
            f"Ollama rejected /api/chat payload (HTTP 400): {snippet}",
            provider_id="ollama",
            model_id=model_id,
            status_code=400,
        )
    return LLMProviderError(
        f"Ollama HTTP {status_code}: {snippet}",
        provider_id="ollama",
        model_id=model_id,
        is_transient=status_code >= 500,
        status_code=status_code,
    )


def _build_ollama_chat_payload(
    request: LLMRequest,
    target_model: str,
    num_ctx: int,
    keep_alive: str,
    stream: bool,
    tools: Optional[List[Dict[str, Any]]] = None,
    think: Optional[bool] = None,
) -> Dict[str, Any]:
    """Assemble standard Ollama `/api/chat` JSON payload from an `LLMRequest`."""
    messages: List[Dict[str, Any]] = []
    if request.system_instruction:
        messages.append({"role": "system", "content": request.system_instruction})
    for msg in request.messages:
        messages.append({"role": msg.role.value, "content": msg.content})

    options: Dict[str, Any] = {
        "temperature": request.parameters.temperature,
        "num_ctx": int(num_ctx),
        "num_predict": int(request.parameters.max_tokens),
    }
    if request.parameters.top_p is not None:
        options["top_p"] = request.parameters.top_p
    if request.parameters.stop_sequences:
        options["stop"] = list(request.parameters.stop_sequences)

    payload: Dict[str, Any] = {
        "model": target_model,
        "messages": messages,
        "stream": bool(stream),
        "keep_alive": keep_alive,
        "options": options,
    }
    if request.parameters.response_format == "json_object":
        payload["format"] = "json"
    if tools:
        payload["tools"] = tools
    if think is not None:
        payload["think"] = bool(think)
    return payload


class OllamaResponseParser:
    """Safely parses `/api/chat` responses and NDJSON streams while isolating internal thinking."""

    @staticmethod
    def extract_thinking_and_answer(
        raw_content: str,
        raw_thinking: Optional[str] = None,
    ) -> Tuple[str, Optional[str]]:
        """Separate internal `<think>` / `thinking` traces from user-facing answer content."""
        thoughts: List[str] = []
        if raw_thinking and str(raw_thinking).strip():
            thoughts.append(str(raw_thinking).strip())

        text = str(raw_content or "")
        for m in _THINK_BLOCK_RE.finditer(text):
            snippet = m.group(1).strip()
            if snippet:
                thoughts.append(snippet)
        text = _THINK_BLOCK_RE.sub("", text)

        for m in _DS_THOUGHT_RE.finditer(text):
            snippet = m.group(1).strip()
            if snippet:
                thoughts.append(snippet)
        text = _DS_THOUGHT_RE.sub("", text)

        # Strip unclosed `<think>` if stream/token limit terminated mid-reasoning
        unclosed = _THINK_UNCLOSED_RE.search(text)
        if unclosed:
            trailing = unclosed.group(0)[len("<think>"):].strip()
            if trailing:
                thoughts.append(trailing)
            text = _THINK_UNCLOSED_RE.sub("", text)

        combined_thought = "\n".join(thoughts).strip() or None
        return text.strip(), combined_thought

    @classmethod
    def parse_ndjson_line(cls, raw_line: str) -> OllamaStreamChunk:
        """Parse one NDJSON line emitted by Ollama `/api/chat` stream."""
        line = (raw_line or "").strip()
        if not line:
            return OllamaStreamChunk()
        try:
            obj = json.loads(line)
        except json.JSONDecodeError as exc:
            raise LLMOutputValidationError(
                f"Malformed NDJSON chunk from Ollama: {exc}",
                provider_id="ollama",
            ) from exc

        if not isinstance(obj, dict):
            raise LLMOutputValidationError(
                f"Expected JSON object in Ollama stream, got {type(obj).__name__}.",
                provider_id="ollama",
            )
        if obj.get("error"):
            raise _classify_ollama_http_error(500, str(obj["error"]), str(obj.get("model", DEFAULT_OLLAMA_MODEL)))

        msg = obj.get("message") or {}
        if not isinstance(msg, dict):
            raise LLMOutputValidationError("Invalid 'message' payload in Ollama chunk.", provider_id="ollama")

        tool_calls = msg.get("tool_calls") or []
        if not isinstance(tool_calls, list):
            tool_calls = []

        return OllamaStreamChunk(
            delta_content=str(msg.get("content") or ""),
            delta_thinking=str(msg.get("thinking") or obj.get("thinking") or ""),
            done=bool(obj.get("done", False)),
            done_reason=obj.get("done_reason"),
            tool_calls=tool_calls,
            prompt_eval_count=int(obj.get("prompt_eval_count") or 0),
            eval_count=int(obj.get("eval_count") or 0),
        )

    @classmethod
    def parse_chat_response(
        cls,
        raw_data: Any,
        request_id: str,
        model_id: str,
        latency_ms: float = 0.0,
    ) -> LLMResponse:
        """Validate non-streaming `/api/chat` JSON body and isolate chain-of-thought."""
        if not isinstance(raw_data, dict):
            raise LLMOutputValidationError(
                f"Malformed Ollama response: expected JSON object, got {type(raw_data).__name__}.",
                provider_id="ollama",
                model_id=model_id,
            )
        if raw_data.get("error"):
            raise _classify_ollama_http_error(500, str(raw_data["error"]), model_id)
        if raw_data.get("done") is False:
            raise LLMOutputValidationError(
                "Ollama returned incomplete response (unexpected EOF / done=false).",
                provider_id="ollama",
                model_id=model_id,
            )

        msg = raw_data.get("message")
        if not isinstance(msg, dict):
            raise LLMOutputValidationError(
                "Malformed Ollama response: missing 'message' object.",
                provider_id="ollama",
                model_id=model_id,
            )

        raw_content = str(msg.get("content") or "")
        raw_thinking = msg.get("thinking") or raw_data.get("thinking")
        clean_answer, isolated_thought = cls.extract_thinking_and_answer(raw_content, raw_thinking)

        tool_calls = msg.get("tool_calls") or []
        if not clean_answer and not tool_calls:
            if isolated_thought:
                raise LLMOutputValidationError(
                    "DeepSeek exhausted generation budget inside internal thinking without emitting a final answer.",
                    provider_id="ollama",
                    model_id=model_id,
                )
            raise LLMOutputValidationError(
                "Ollama returned an empty response with no content or tool_calls.",
                provider_id="ollama",
                model_id=model_id,
            )

        if len(clean_answer) > MAX_RESPONSE_CHARS:
            raise LLMOutputValidationError(
                f"Ollama output exceeds MAX_RESPONSE_CHARS ({MAX_RESPONSE_CHARS}).",
                provider_id="ollama",
                model_id=model_id,
            )

        prompt_tok = int(raw_data.get("prompt_eval_count") or 0)
        eval_tok = int(raw_data.get("eval_count") or 0)
        usage = LLMUsage(
            prompt_tokens=max(0, prompt_tok),
            completion_tokens=max(0, eval_tok),
            total_tokens=max(0, prompt_tok + eval_tok),
        )

        # Store only safe non-sensitive reasoning telemetry in metadata (never expose private CoT raw dump by default)
        metadata: Dict[str, Any] = {
            "has_internal_thinking": bool(isolated_thought),
            "thinking_chars": len(isolated_thought) if isolated_thought else 0,
            "done_reason": raw_data.get("done_reason"),
            "eval_duration_ns": raw_data.get("eval_duration"),
            "load_duration_ns": raw_data.get("load_duration"),
            "local_inference": True,
        }
        if tool_calls:
            metadata["tool_calls"] = tool_calls

        return LLMResponse(
            request_id=request_id,
            provider_id="ollama",
            model_id=model_id,
            content=clean_answer,
            finish_reason=str(raw_data.get("done_reason") or "stop"),
            usage=usage,
            latency_ms=round(max(0.0, latency_ms), 2),
            fallback_applied=False,
            metadata=metadata,
        )

    @classmethod
    def finalize_stream(
        cls,
        chunks: List[OllamaStreamChunk],
        request_id: str,
        model_id: str,
        latency_ms: float = 0.0,
    ) -> LLMResponse:
        """Merge accumulated NDJSON chunks and reject premature stream EOF before `done=True`."""
        if not chunks:
            raise LLMOutputValidationError(
                "Ollama stream ended cleanly at EOF without emitting any data.",
                provider_id="ollama",
                model_id=model_id,
            )
        final_chunk = chunks[-1]
        if not any(c.done for c in chunks):
            raise LLMOutputValidationError(
                "Ollama stream terminated at premature EOF before completion (`done=true` missing).",
                provider_id="ollama",
                model_id=model_id,
            )

        raw_content = "".join(c.delta_content for c in chunks)
        raw_thinking = "".join(c.delta_thinking for c in chunks) or None
        all_tool_calls: List[Dict[str, Any]] = []
        for c in chunks:
            if c.tool_calls:
                all_tool_calls.extend(c.tool_calls)

        synthetic_raw = {
            "done": True,
            "done_reason": final_chunk.done_reason or "stop",
            "message": {
                "content": raw_content,
                "thinking": raw_thinking,
                "tool_calls": all_tool_calls,
            },
            "prompt_eval_count": max((c.prompt_eval_count for c in chunks), default=0),
            "eval_count": max((c.eval_count for c in chunks), default=0),
        }
        resp = cls.parse_chat_response(synthetic_raw, request_id=request_id, model_id=model_id, latency_ms=latency_ms)
        resp.metadata["streamed"] = True
        resp.metadata["chunk_count"] = len(chunks)
        return resp


class OllamaHealthChecker:
    """Sync and async connectivity & readiness checker for local Ollama runtime."""

    def __init__(
        self,
        base_url: str = DEFAULT_OLLAMA_BASE_URL,
        local_only: bool = True,
        timeout_seconds: float = 3.0,
        transport: Optional[httpx.BaseTransport] = None,
        async_transport: Optional[httpx.AsyncBaseTransport] = None,
    ):
        self.base_url = validate_local_ollama_url(base_url, local_only=local_only)
        self.local_only = local_only
        self.timeout_seconds = timeout_seconds
        self._transport = transport
        self._async_transport = async_transport

    @staticmethod
    def _extract_local_model_names(tags_data: Dict[str, Any], local_only: bool) -> List[str]:
        names: List[str] = []
        for entry in tags_data.get("models", []) or []:
            if not isinstance(entry, dict):
                continue
            if local_only and entry.get("remote_host"):
                continue
            name = str(entry.get("name") or entry.get("model") or "").strip()
            if name:
                if local_only and name.lower().endswith(":cloud"):
                    continue
                names.append(name)
        return names

    def check_health(self) -> OllamaHealthReport:
        """Perform synchronous health probe (`/api/version`, `/api/tags`, `/api/ps`)."""
        t0 = time.perf_counter()
        try:
            with httpx.Client(base_url=self.base_url, timeout=self.timeout_seconds, transport=self._transport) as client:
                ver_resp = client.get("/api/version")
                if ver_resp.status_code != 200:
                    return OllamaHealthReport(
                        reachable=False,
                        base_url=self.base_url,
                        latency_ms=round((time.perf_counter() - t0) * 1000, 2),
                        error=f"/api/version returned HTTP {ver_resp.status_code}",
                    )
                version = str((ver_resp.json() or {}).get("version") or "unknown")
                tags_resp = client.get("/api/tags")
                tags_data = tags_resp.json() if tags_resp.status_code == 200 else {}
                ps_resp = client.get("/api/ps")
                ps_data = ps_resp.json() if ps_resp.status_code == 200 else {}
                return OllamaHealthReport(
                    reachable=True,
                    base_url=self.base_url,
                    version=version,
                    local_models=self._extract_local_model_names(tags_data, self.local_only),
                    loaded_models=list(ps_data.get("models") or []),
                    latency_ms=round((time.perf_counter() - t0) * 1000, 2),
                )
        except Exception as exc:
            return OllamaHealthReport(
                reachable=False,
                base_url=self.base_url,
                latency_ms=round((time.perf_counter() - t0) * 1000, 2),
                error=sanitize_provider_error(str(exc)),
            )

    async def acheck_health(self) -> OllamaHealthReport:
        """Perform asynchronous health probe against local Ollama daemon."""
        t0 = time.perf_counter()
        try:
            async with httpx.AsyncClient(
                base_url=self.base_url,
                timeout=self.timeout_seconds,
                transport=self._async_transport,
            ) as client:
                ver_resp = await client.get("/api/version")
                if ver_resp.status_code != 200:
                    return OllamaHealthReport(
                        reachable=False,
                        base_url=self.base_url,
                        latency_ms=round((time.perf_counter() - t0) * 1000, 2),
                        error=f"/api/version returned HTTP {ver_resp.status_code}",
                    )
                version = str((ver_resp.json() or {}).get("version") or "unknown")
                tags_resp = await client.get("/api/tags")
                tags_data = tags_resp.json() if tags_resp.status_code == 200 else {}
                ps_resp = await client.get("/api/ps")
                ps_data = ps_resp.json() if ps_resp.status_code == 200 else {}
                return OllamaHealthReport(
                    reachable=True,
                    base_url=self.base_url,
                    version=version,
                    local_models=self._extract_local_model_names(tags_data, self.local_only),
                    loaded_models=list(ps_data.get("models") or []),
                    latency_ms=round((time.perf_counter() - t0) * 1000, 2),
                )
        except Exception as exc:
            return OllamaHealthReport(
                reachable=False,
                base_url=self.base_url,
                latency_ms=round((time.perf_counter() - t0) * 1000, 2),
                error=sanitize_provider_error(str(exc)),
            )


class OllamaModelManager:
    """Manages local Ollama model discovery, verification, loading, and unloading."""

    def __init__(
        self,
        base_url: str = DEFAULT_OLLAMA_BASE_URL,
        local_only: bool = True,
        timeout_seconds: float = 10.0,
        health_checker: Optional[OllamaHealthChecker] = None,
        transport: Optional[httpx.BaseTransport] = None,
        async_transport: Optional[httpx.AsyncBaseTransport] = None,
    ):
        self.base_url = validate_local_ollama_url(base_url, local_only=local_only)
        self.local_only = local_only
        self.timeout_seconds = timeout_seconds
        self._transport = transport
        self._async_transport = async_transport
        self.health_checker = health_checker or OllamaHealthChecker(
            base_url=self.base_url,
            local_only=local_only,
            timeout_seconds=min(timeout_seconds, 5.0),
            transport=transport,
            async_transport=async_transport,
        )

    def list_local_models(self) -> List[str]:
        """List locally stored Ollama models (excluding remote `:cloud` tags)."""
        report = self.health_checker.check_health()
        if not report.reachable:
            raise LLMProviderError(
                f"Cannot reach local Ollama at {self.base_url}: {report.error}",
                provider_id="ollama",
                is_transient=True,
            )
        return report.local_models

    def is_model_available(self, model_name: str) -> bool:
        """Check synchronously if `model_name` exists in local Ollama storage."""
        clean = validate_local_model_name(model_name, local_only=self.local_only)
        report = self.health_checker.check_health()
        if not report.reachable:
            return False
        if clean in report.local_models:
            return True
        if ":" not in clean:
            return f"{clean}:latest" in report.local_models
        return False

    async def ais_model_available(self, model_name: str) -> bool:
        """Check asynchronously if `model_name` exists in local Ollama storage."""
        clean = validate_local_model_name(model_name, local_only=self.local_only)
        report = await self.health_checker.acheck_health()
        if not report.reachable:
            return False
        if clean in report.local_models:
            return True
        if ":" not in clean:
            return f"{clean}:latest" in report.local_models
        return False

    def ensure_model_available(self, model_name: str) -> str:
        """Verify model availability or raise `LLMModelUnavailableError` fail-closed."""
        clean = validate_local_model_name(model_name, local_only=self.local_only)
        report = self.health_checker.check_health()
        if not report.reachable:
            raise LLMModelUnavailableError(
                f"Local Ollama service unavailable at {self.base_url} ({report.error}).",
                provider_id="ollama",
                model_id=clean,
            )
        if clean not in report.local_models and (":" in clean or f"{clean}:latest" not in report.local_models):
            raise LLMModelUnavailableError(
                f"Model '{clean}' not found in local Ollama ({report.local_models}). Run `ollama pull {clean}`.",
                provider_id="ollama",
                model_id=clean,
            )
        return clean

    def load_model(
        self,
        model_name: str = DEFAULT_OLLAMA_MODEL,
        num_ctx: int = DEFAULT_OLLAMA_NUM_CTX,
        keep_alive: str = "5m",
    ) -> Dict[str, Any]:
        """Explicitly pre-load a local model with the target context window into Ollama."""
        clean = validate_local_model_name(model_name, local_only=self.local_only)
        payload = {
            "model": clean,
            "messages": [],
            "stream": False,
            "keep_alive": keep_alive,
            "options": {"num_ctx": int(num_ctx)},
        }
        with httpx.Client(base_url=self.base_url, timeout=self.timeout_seconds, transport=self._transport) as client:
            resp = client.post("/api/chat", json=payload)
            if resp.status_code != 200:
                raise _classify_ollama_http_error(resp.status_code, resp.text, clean)
            return resp.json()

    def unload_model(self, model_name: str = DEFAULT_OLLAMA_MODEL) -> Dict[str, Any]:
        """Explicitly unload a model from VRAM/RAM using `keep_alive=0`."""
        clean = validate_local_model_name(model_name, local_only=self.local_only)
        payload = {"model": clean, "messages": [], "stream": False, "keep_alive": 0}
        with httpx.Client(base_url=self.base_url, timeout=self.timeout_seconds, transport=self._transport) as client:
            resp = client.post("/api/chat", json=payload)
            if resp.status_code != 200:
                raise _classify_ollama_http_error(resp.status_code, resp.text, clean)
            return resp.json()

    def get_loaded_memory_info(self) -> List[Dict[str, Any]]:
        """Inspect `/api/ps` to report real CPU/VRAM allocation (never fabricated)."""
        report = self.health_checker.check_health()
        return report.loaded_models


@dataclass
class HardwareMemorySnapshot:
    total_ram_mb: float
    available_ram_mb: float
    used_ram_pct: float
    max_concurrency: int
    active_requests: int
    queued_requests: int
    effective_num_ctx: int
    last_queue_wait_ms: float = 0.0
    total_queue_wait_ms: float = 0.0


_LAST_QUEUE_WAIT_MS: contextvars.ContextVar[float] = contextvars.ContextVar("ollama_last_queue_wait_ms", default=0.0)


def estimate_context_tokens(text: str) -> int:
    """Fast conservative token estimator (~3.5 chars/token for mixed VI/EN) for 4096-ctx budget control."""
    if not text:
        return 0
    return max(1, (len(text) + 2) // 3)


def trim_messages_to_budget(
    messages: List[Any],
    system_instruction: Optional[str],
    max_context_tokens: int = 4096,
    reserve_output_tokens: int = 512,
) -> Tuple[List[Any], int, int]:
    """Prune non-critical middle history when conversation exceeds safe local context budget.

    Never drops `system_instruction` or the latest user message.
    Returns `(kept_messages, estimated_prompt_tokens, trimmed_count)`.
    """
    budget = max(512, int(max_context_tokens) - int(reserve_output_tokens))
    sys_tokens = estimate_context_tokens(system_instruction or "")
    msg_tokens = [estimate_context_tokens(getattr(m, "content", str(m))) for m in messages]
    total = sys_tokens + sum(msg_tokens)
    if total <= budget or len(messages) <= 1:
        return list(messages), total, 0

    kept = list(messages)
    tokens = list(msg_tokens)
    trimmed = 0
    # Preserve first user query (index 0) and most recent turn (index -1) when possible; trim oldest middle turns
    while (sys_tokens + sum(tokens)) > budget and len(kept) > 2:
        del kept[1]
        del tokens[1]
        trimmed += 1

    # If final single message is still oversized, truncate its middle keeping head & tail
    if (sys_tokens + sum(tokens)) > budget and kept:
        avail_chars = max(256, (budget - sys_tokens) * 3)
        last_msg = kept[-1]
        raw = str(getattr(last_msg, "content", ""))
        if len(raw) > avail_chars:
            half = avail_chars // 2
            clipped = raw[:half] + "\n...[context truncated to preserve num_ctx budget]...\n" + raw[-half:]
            if hasattr(last_msg, "model_copy"):
                kept[-1] = last_msg.model_copy(update={"content": clipped})
                tokens[-1] = estimate_context_tokens(clipped)
                trimmed += 1

    return kept, sys_tokens + sum(tokens), trimmed


class IntermediateResultCache:
    """Thread-safe bounded LRU+TTL cache for reusing validated intermediate tool/evidence results."""

    def __init__(self, max_entries: int = 128, ttl_seconds: float = 300.0):
        self.max_entries = max(8, int(max_entries))
        self.ttl_seconds = max(1.0, float(ttl_seconds))
        self._store: OrderedDict[str, Tuple[float, Any]] = OrderedDict()
        self._lock = threading.Lock()
        self.hits = 0
        self.misses = 0

    @staticmethod
    def make_key(namespace: str, payload: Any, tenant_id: Optional[str] = None) -> str:
        raw = json.dumps({"ns": namespace, "tenant": tenant_id or "", "p": payload}, sort_keys=True, default=str)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]

    def get(self, key: str) -> Tuple[bool, Any]:
        now = time.monotonic()
        with self._lock:
            item = self._store.get(key)
            if item is None:
                self.misses += 1
                return False, None
            ts, val = item
            if (now - ts) > self.ttl_seconds:
                del self._store[key]
                self.misses += 1
                return False, None
            self._store.move_to_end(key)
            self.hits += 1
            return True, val

    def set(self, key: str, value: Any) -> None:
        now = time.monotonic()
        with self._lock:
            self._store[key] = (now, value)
            self._store.move_to_end(key)
            while len(self._store) > self.max_entries:
                self._store.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._store.clear()
            self.hits = 0
            self.misses = 0


class OllamaResourceManager:
    """Hardware-calibrated concurrency, queue, context window & RAM pressure controller.

    Tuned for Intel Core i7-9850H / 32 GB RAM / NVIDIA Quadro P2000 4 GB VRAM:
    - Defaults to `num_ctx=4096` to avoid 10+ GB KV-cache bloat at `32768`.
    - Limits parallel inference to `max_concurrency=1` with bounded queue (`max_queue_size=8`).
    - Steps down context or fails gracefully when free RAM drops below `min_free_ram_mb`.
    """

    def __init__(
        self,
        num_ctx: int = DEFAULT_OLLAMA_NUM_CTX,
        max_concurrency: int = 1,
        max_queue_size: int = 8,
        min_free_ram_mb: int = 1024,
        acquire_timeout_seconds: float = 10.0,
    ):
        self.num_ctx = max(512, min(32768, int(num_ctx)))
        self.max_concurrency = max(1, int(max_concurrency))
        self.max_queue_size = max(1, int(max_queue_size))
        self.min_free_ram_mb = max(256, int(min_free_ram_mb))
        self.acquire_timeout_seconds = max(0.1, float(acquire_timeout_seconds))

        self._lock = threading.Lock()
        self._sync_sem = threading.Semaphore(self.max_concurrency)
        self._active_requests = 0
        self._queued_requests = 0
        self._last_queue_wait_ms = 0.0
        self._total_queue_wait_ms = 0.0

        self._async_sem_loop: Optional[int] = None
        self._async_sem: Optional[asyncio.Semaphore] = None

    def get_memory_snapshot(self, model_id: str = DEFAULT_OLLAMA_MODEL) -> HardwareMemorySnapshot:
        """Read actual host RAM metrics via psutil without fabricating GPU claims."""
        try:
            import psutil

            vm = psutil.virtual_memory()
            total_mb = round(vm.total / (1024 * 1024), 1)
            avail_mb = round(vm.available / (1024 * 1024), 1)
            used_pct = float(vm.percent)
        except Exception:
            total_mb = 0.0
            avail_mb = 4096.0
            used_pct = 0.0

        with self._lock:
            active = self._active_requests
            queued = self._queued_requests
            last_q = self._last_queue_wait_ms
            tot_q = self._total_queue_wait_ms

        return HardwareMemorySnapshot(
            total_ram_mb=total_mb,
            available_ram_mb=avail_mb,
            used_ram_pct=used_pct,
            max_concurrency=self.max_concurrency,
            active_requests=active,
            queued_requests=queued,
            effective_num_ctx=self.select_context_length(avail_mb),
            last_queue_wait_ms=round(last_q, 2),
            total_queue_wait_ms=round(tot_q, 2),
        )

    def select_context_length(self, available_ram_mb: Optional[float] = None) -> int:
        """Select safe `num_ctx` bounded by current host memory headroom."""
        if available_ram_mb is None:
            try:
                import psutil

                available_ram_mb = psutil.virtual_memory().available / (1024 * 1024)
            except Exception:
                return self.num_ctx

        if available_ram_mb < self.min_free_ram_mb:
            return min(self.num_ctx, 2048)
        if available_ram_mb < self.min_free_ram_mb * 2:
            return min(self.num_ctx, 3072)
        return self.num_ctx

    def check_memory_pressure(self, model_id: str = DEFAULT_OLLAMA_MODEL) -> int:
        """Fail gracefully under severe memory exhaustion and return safe `num_ctx`."""
        snap = self.get_memory_snapshot(model_id=model_id)
        if snap.total_ram_mb > 0 and snap.available_ram_mb < self.min_free_ram_mb * 0.5:
            metrics_registry.increment("ollama_memory_pressure_rejections_total")
            raise LLMResourceExhaustedError(
                f"Insufficient host RAM for local inference ({snap.available_ram_mb:.0f} MiB free < "
                f"{self.min_free_ram_mb * 0.5:.0f} MiB minimum floor).",
                model_id=model_id,
            )
        return snap.effective_num_ctx

    def _enter_queue(self, model_id: str) -> None:
        with self._lock:
            if self._queued_requests >= self.max_queue_size:
                metrics_registry.increment("ollama_queue_rejections_total")
                raise LLMResourceExhaustedError(
                    f"Ollama request queue full ({self._queued_requests}/{self.max_queue_size} waiting).",
                    model_id=model_id,
                )
            self._queued_requests += 1

    def _exit_queue(self) -> None:
        with self._lock:
            self._queued_requests = max(0, self._queued_requests - 1)

    @contextmanager
    def acquire_sync(self, model_id: str = DEFAULT_OLLAMA_MODEL) -> Iterator[int]:
        """Acquire bounded queue + concurrency slot for synchronous inference."""
        effective_ctx = self.check_memory_pressure(model_id=model_id)
        self._enter_queue(model_id)
        t_q0 = time.perf_counter()
        acquired = False
        try:
            try:
                acquired = self._sync_sem.acquire(timeout=self.acquire_timeout_seconds)
            finally:
                self._exit_queue()
            q_wait_ms = round((time.perf_counter() - t_q0) * 1000.0, 2)
            _LAST_QUEUE_WAIT_MS.set(q_wait_ms)
            if not acquired:
                raise LLMTimeoutError(
                    f"Timed out after {self.acquire_timeout_seconds}s waiting for local Ollama inference slot.",
                    provider_id="ollama",
                    model_id=model_id,
                )
            with self._lock:
                self._active_requests += 1
                self._last_queue_wait_ms = q_wait_ms
                self._total_queue_wait_ms += q_wait_ms
            yield effective_ctx
        finally:
            if acquired:
                with self._lock:
                    self._active_requests = max(0, self._active_requests - 1)
                self._sync_sem.release()

    def _get_async_sem(self) -> asyncio.Semaphore:
        loop_id = id(asyncio.get_running_loop())
        if self._async_sem is None or self._async_sem_loop != loop_id:
            self._async_sem = asyncio.Semaphore(self.max_concurrency)
            self._async_sem_loop = loop_id
        return self._async_sem

    @asynccontextmanager
    async def acquire_async(self, model_id: str = DEFAULT_OLLAMA_MODEL):
        """Acquire bounded queue + asyncio concurrency slot safely supporting task cancellation."""
        effective_ctx = self.check_memory_pressure(model_id=model_id)
        sem = self._get_async_sem()
        self._enter_queue(model_id)
        t_q0 = time.perf_counter()
        acquired = False
        try:
            try:
                await asyncio.wait_for(sem.acquire(), timeout=self.acquire_timeout_seconds)
                acquired = True
            except asyncio.TimeoutError as exc:
                raise LLMTimeoutError(
                    f"Timed out after {self.acquire_timeout_seconds}s waiting for async Ollama inference slot.",
                    provider_id="ollama",
                    model_id=model_id,
                ) from exc
            finally:
                self._exit_queue()

            q_wait_ms = round((time.perf_counter() - t_q0) * 1000.0, 2)
            _LAST_QUEUE_WAIT_MS.set(q_wait_ms)
            with self._lock:
                self._active_requests += 1
                self._last_queue_wait_ms = q_wait_ms
                self._total_queue_wait_ms += q_wait_ms
            yield effective_ctx
        finally:
            if acquired:
                with self._lock:
                    self._active_requests = max(0, self._active_requests - 1)
                sem.release()


class OllamaProvider(BaseLLMProvider):
    """Dedicated local Ollama provider using `/api/chat` with streaming, resource bounds & CoT isolation."""

    def __init__(
        self,
        base_url: Optional[str] = None,
        default_model: Optional[str] = None,
        num_ctx: Optional[int] = None,
        keep_alive: Optional[str] = None,
        timeout_seconds: Optional[float] = None,
        max_retries: int = 1,
        local_only: Optional[bool] = None,
        think: Optional[bool] = None,
        circuit_breaker: Optional[CircuitBreaker] = None,
        accountant: Optional[TokenCostAccountant] = None,
        task_router: Optional[ModelTaskRouter] = None,
        resource_manager: Optional[OllamaResourceManager] = None,
        health_checker: Optional[OllamaHealthChecker] = None,
        model_manager: Optional[OllamaModelManager] = None,
        transport: Optional[httpx.BaseTransport] = None,
        async_transport: Optional[httpx.AsyncBaseTransport] = None,
    ):
        settings = get_settings()
        eff_local_only = settings.local_only_llm if local_only is None else bool(local_only)
        eff_url = validate_local_ollama_url(base_url or settings.ollama_base_url, local_only=eff_local_only)
        eff_model = validate_local_model_name(default_model or settings.ollama_model, local_only=eff_local_only)
        eff_timeout = float(timeout_seconds if timeout_seconds is not None else settings.ollama_timeout_seconds)
        eff_ctx = int(num_ctx if num_ctx is not None else settings.ollama_num_ctx)
        eff_router = task_router or ModelTaskRouter({t.value: eff_model for t in TaskType})

        super().__init__(
            default_model=eff_model,
            timeout_seconds=eff_timeout,
            max_retries=max_retries,
            circuit_breaker=circuit_breaker,
            accountant=accountant,
            task_router=eff_router,
        )
        self.base_url = eff_url
        self.local_only = eff_local_only
        self.num_ctx = eff_ctx
        self.keep_alive = keep_alive or settings.ollama_keep_alive
        self.think = think
        self._transport = transport
        self._async_transport = async_transport

        self.resource_manager = resource_manager or OllamaResourceManager(
            num_ctx=eff_ctx,
            max_concurrency=settings.ollama_max_concurrency,
            max_queue_size=settings.ollama_max_queue_size,
        )
        self.health_checker = health_checker or OllamaHealthChecker(
            base_url=self.base_url,
            local_only=self.local_only,
            timeout_seconds=min(eff_timeout, 5.0),
            transport=transport,
            async_transport=async_transport,
        )
        self.model_manager = model_manager or OllamaModelManager(
            base_url=self.base_url,
            local_only=self.local_only,
            timeout_seconds=eff_timeout,
            health_checker=self.health_checker,
            transport=transport,
            async_transport=async_transport,
        )

    @property
    def provider_id(self) -> str:
        return "ollama"

    def is_configured(self) -> bool:
        try:
            validate_local_ollama_url(self.base_url, local_only=self.local_only)
            validate_local_model_name(self.default_model, local_only=self.local_only)
            return True
        except LLMConfigurationError:
            return False

    def get_status(self) -> LLMProviderStatus:
        report = self.health_checker.check_health()
        model_ready = self.default_model in report.local_models
        return LLMProviderStatus(
            provider_id=self.provider_id,
            is_configured=self.is_configured(),
            is_live=report.reachable and model_ready,
            model_id=self.default_model,
            last_error=report.error or (
                None if (not report.reachable or model_ready)
                else f"Model '{self.default_model}' missing locally."
            ),
        )

    def _resolve_target_model(self, request: LLMRequest) -> str:
        raw_target = request.model_override
        if not raw_target and getattr(request, "task_type", None):
            raw_target = self.task_router.get_model_for_task(request.task_type)
        target = raw_target or self.default_model
        return validate_local_model_name(target, local_only=self.local_only)

    def _validate_request_bounds(self, request: LLMRequest, target_model: str) -> None:
        if not self.circuit_breaker.can_execute():
            raise LLMCircuitBreakerError(
                f"Circuit breaker is OPEN for local Ollama provider '{self.provider_id}'. Fast-failing request.",
                provider_id=self.provider_id,
                model_id=target_model,
            )
        total_msg_len = sum(len(m.content) for m in request.messages)
        if total_msg_len > MAX_REQUEST_PAYLOAD_BYTES:
            raise LLMInvalidRequestError(
                f"Total request size ({total_msg_len} chars) exceeds limit ({MAX_REQUEST_PAYLOAD_BYTES}).",
                provider_id=self.provider_id,
                model_id=target_model,
            )

    def _execute_single_request(
        self,
        request: LLMRequest,
        target_model: str,
        tools: Optional[List[Dict[str, Any]]] = None,
        think: Optional[bool] = None,
    ) -> LLMResponse:
        target = validate_local_model_name(target_model, local_only=self.local_only)
        use_think = self.think if think is None else think

        with self.resource_manager.acquire_sync(model_id=target) as effective_ctx:
            payload = _build_ollama_chat_payload(
                request=request,
                target_model=target,
                num_ctx=effective_ctx,
                keep_alive=self.keep_alive,
                stream=False,
                tools=tools,
                think=use_think,
            )
            t0 = time.perf_counter()
            try:
                with httpx.Client(
                    base_url=self.base_url,
                    timeout=request.timeout_seconds,
                    transport=self._transport,
                ) as client:
                    resp = client.post("/api/chat", json=payload)
            except httpx.TimeoutException as exc:
                raise LLMTimeoutError(
                    f"Ollama /api/chat request timed out after {request.timeout_seconds}s.",
                    provider_id=self.provider_id,
                    model_id=target,
                ) from exc
            except (httpx.RemoteProtocolError, httpx.ReadError) as exc:
                raise LLMProviderError(
                    f"Ollama connection terminated / EOF during /api/chat: {exc}",
                    provider_id=self.provider_id,
                    model_id=target,
                    is_transient=True,
                ) from exc
            except httpx.HTTPError as exc:
                raise LLMProviderError(
                    f"Ollama local HTTP connection error: {exc}",
                    provider_id=self.provider_id,
                    model_id=target,
                    is_transient=True,
                ) from exc

            if resp.status_code != 200:
                raise _classify_ollama_http_error(resp.status_code, resp.text, target)

            try:
                data = resp.json()
            except ValueError as exc:
                raise LLMOutputValidationError(
                    f"Ollama returned non-JSON body on HTTP 200: {exc}",
                    provider_id=self.provider_id,
                    model_id=target,
                ) from exc

            latency_ms = (time.perf_counter() - t0) * 1000.0
            parsed = OllamaResponseParser.parse_chat_response(
                raw_data=data,
                request_id=request.request_id,
                model_id=target,
                latency_ms=latency_ms,
            )
            parsed.metadata["num_ctx_applied"] = effective_ctx
            parsed.metadata["queue_wait_ms"] = round(_LAST_QUEUE_WAIT_MS.get(), 2)
            parsed.metadata["inference_ms"] = round(latency_ms, 2)
            return parsed

    def generate_with_tools(
        self,
        request: LLMRequest,
        tools: Optional[List[Dict[str, Any]]] = None,
        think: Optional[bool] = None,
        max_retries: Optional[int] = None,
    ) -> LLMResponse:
        """Invoke `/api/chat` synchronously with optional Ollama tool definitions and retries."""
        target = self._resolve_target_model(request)
        self._validate_request_bounds(request, target)
        if not tools and think is None:
            return self.generate(request, max_retries=max_retries)

        allowed_retries = max_retries if max_retries is not None else self.max_retries
        last_err: Optional[Exception] = None
        for attempt in range(allowed_retries + 1):
            try:
                t0 = time.perf_counter()
                resp = self._execute_single_request(request, target, tools=tools, think=think)
                resp.latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                resp.metadata["attempt_count"] = attempt + 1
                self.circuit_breaker.record_success()
                self.accountant.record_usage(target, resp.usage.prompt_tokens, resp.usage.completion_tokens)
                return resp
            except (LLMAuthenticationError, LLMInvalidRequestError, LLMOutputValidationError, LLMConfigurationError):
                raise
            except LLMProviderError as exc:
                last_err = exc
                self.circuit_breaker.record_failure()
                if not exc.is_transient or attempt >= allowed_retries:
                    raise
                time.sleep(min(2.0, 0.25 * (2 ** attempt)))
        raise last_err  # pragma: no cover

    def stream_generate(
        self,
        request: LLMRequest,
        tools: Optional[List[Dict[str, Any]]] = None,
        think: Optional[bool] = None,
    ) -> Iterator[OllamaStreamChunk]:
        """Stream parsed `/api/chat` NDJSON chunks synchronously with EOF & cancellation guards."""
        target = self._resolve_target_model(request)
        self._validate_request_bounds(request, target)
        use_think = self.think if think is None else think
        chunks: List[OllamaStreamChunk] = []

        with self.resource_manager.acquire_sync(model_id=target) as effective_ctx:
            payload = _build_ollama_chat_payload(
                request=request,
                target_model=target,
                num_ctx=effective_ctx,
                keep_alive=self.keep_alive,
                stream=True,
                tools=tools,
                think=use_think,
            )
            try:
                with httpx.Client(
                    base_url=self.base_url,
                    timeout=request.timeout_seconds,
                    transport=self._transport,
                ) as client:
                    with client.stream("POST", "/api/chat", json=payload) as resp:
                        if resp.status_code != 200:
                            body = resp.read().decode("utf-8", errors="replace")
                            raise _classify_ollama_http_error(resp.status_code, body, target)
                        for line in resp.iter_lines():
                            if not line:
                                continue
                            chunk = OllamaResponseParser.parse_ndjson_line(line)
                            chunks.append(chunk)
                            yield chunk
            except httpx.TimeoutException as exc:
                self.circuit_breaker.record_failure()
                raise LLMTimeoutError(
                    f"Ollama streaming request timed out after {request.timeout_seconds}s.",
                    provider_id=self.provider_id,
                    model_id=target,
                ) from exc
            except (httpx.RemoteProtocolError, httpx.ReadError) as exc:
                self.circuit_breaker.record_failure()
                raise LLMOutputValidationError(
                    f"Ollama stream interrupted by EOF/disconnect: {exc}",
                    provider_id=self.provider_id,
                    model_id=target,
                ) from exc
            except httpx.HTTPError as exc:
                self.circuit_breaker.record_failure()
                raise LLMProviderError(
                    f"Ollama streaming HTTP error: {exc}",
                    provider_id=self.provider_id,
                    model_id=target,
                    is_transient=True,
                ) from exc

        # Validate complete stream state (raises LLMOutputValidationError on truncated EOF)
        resp_obj = OllamaResponseParser.finalize_stream(chunks, request_id=request.request_id, model_id=target)
        self.circuit_breaker.record_success()
        self.accountant.record_usage(target, resp_obj.usage.prompt_tokens, resp_obj.usage.completion_tokens)

    async def agenerate(
        self,
        request: LLMRequest,
        tools: Optional[List[Dict[str, Any]]] = None,
        think: Optional[bool] = None,
        max_retries: Optional[int] = None,
    ) -> LLMResponse:
        """Asynchronously execute `/api/chat` with cancellation safety, retries & resource bounds."""
        target = self._resolve_target_model(request)
        self._validate_request_bounds(request, target)
        use_think = self.think if think is None else think
        allowed_retries = max_retries if max_retries is not None else self.max_retries
        last_err: Optional[Exception] = None

        for attempt in range(allowed_retries + 1):
            try:
                async with self.resource_manager.acquire_async(model_id=target) as effective_ctx:
                    payload = _build_ollama_chat_payload(
                        request=request,
                        target_model=target,
                        num_ctx=effective_ctx,
                        keep_alive=self.keep_alive,
                        stream=False,
                        tools=tools,
                        think=use_think,
                    )
                    t0 = time.perf_counter()
                    async with httpx.AsyncClient(
                        base_url=self.base_url,
                        timeout=request.timeout_seconds,
                        transport=self._async_transport,
                    ) as client:
                        resp = await client.post("/api/chat", json=payload)

                    if resp.status_code != 200:
                        raise _classify_ollama_http_error(resp.status_code, resp.text, target)

                    try:
                        data = resp.json()
                    except ValueError as exc:
                        raise LLMOutputValidationError(
                            f"Ollama returned non-JSON body on async /api/chat: {exc}",
                            provider_id=self.provider_id,
                            model_id=target,
                        ) from exc

                    latency_ms = (time.perf_counter() - t0) * 1000.0
                    parsed = OllamaResponseParser.parse_chat_response(
                        raw_data=data,
                        request_id=request.request_id,
                        model_id=target,
                        latency_ms=latency_ms,
                    )
                    parsed.metadata["num_ctx_applied"] = effective_ctx
                    parsed.metadata["attempt_count"] = attempt + 1
                    parsed.metadata["queue_wait_ms"] = round(_LAST_QUEUE_WAIT_MS.get(), 2)
                    parsed.metadata["inference_ms"] = round(latency_ms, 2)
                    self.circuit_breaker.record_success()
                    self.accountant.record_usage(target, parsed.usage.prompt_tokens, parsed.usage.completion_tokens)
                    return parsed
            except asyncio.CancelledError:
                logger.info("Async Ollama generation cancelled cleanly for request_id=%s", request.request_id)
                raise
            except httpx.TimeoutException as exc:
                last_err = LLMTimeoutError(
                    f"Async Ollama /api/chat timed out after {request.timeout_seconds}s.",
                    provider_id=self.provider_id,
                    model_id=target,
                )
                self.circuit_breaker.record_failure()
                if attempt >= allowed_retries:
                    raise last_err from exc
            except (httpx.RemoteProtocolError, httpx.ReadError) as exc:
                last_err = LLMProviderError(
                    f"Async Ollama connection terminated / EOF: {exc}",
                    provider_id=self.provider_id,
                    model_id=target,
                    is_transient=True,
                )
                self.circuit_breaker.record_failure()
                if attempt >= allowed_retries:
                    raise last_err from exc
            except httpx.HTTPError as exc:
                last_err = LLMProviderError(
                    f"Async Ollama network error: {exc}",
                    provider_id=self.provider_id,
                    model_id=target,
                    is_transient=True,
                )
                self.circuit_breaker.record_failure()
                if attempt >= allowed_retries:
                    raise last_err from exc
            except (LLMAuthenticationError, LLMInvalidRequestError, LLMOutputValidationError, LLMConfigurationError):
                raise
            except LLMProviderError as exc:
                last_err = exc
                self.circuit_breaker.record_failure()
                if not exc.is_transient or attempt >= allowed_retries:
                    raise

            await asyncio.sleep(min(2.0, 0.25 * (2 ** attempt)))

        raise last_err  # pragma: no cover

    async def astream_generate(
        self,
        request: LLMRequest,
        tools: Optional[List[Dict[str, Any]]] = None,
        think: Optional[bool] = None,
    ) -> AsyncIterator[OllamaStreamChunk]:
        """Asynchronously stream parsed `/api/chat` NDJSON chunks with EOF & cancellation guards."""
        target = self._resolve_target_model(request)
        self._validate_request_bounds(request, target)
        use_think = self.think if think is None else think
        chunks: List[OllamaStreamChunk] = []

        async with self.resource_manager.acquire_async(model_id=target) as effective_ctx:
            payload = _build_ollama_chat_payload(
                request=request,
                target_model=target,
                num_ctx=effective_ctx,
                keep_alive=self.keep_alive,
                stream=True,
                tools=tools,
                think=use_think,
            )
            try:
                async with httpx.AsyncClient(
                    base_url=self.base_url,
                    timeout=request.timeout_seconds,
                    transport=self._async_transport,
                ) as client:
                    async with client.stream("POST", "/api/chat", json=payload) as resp:
                        if resp.status_code != 200:
                            body = (await resp.aread()).decode("utf-8", errors="replace")
                            raise _classify_ollama_http_error(resp.status_code, body, target)
                        async for line in resp.aiter_lines():
                            if not line:
                                continue
                            chunk = OllamaResponseParser.parse_ndjson_line(line)
                            chunks.append(chunk)
                            yield chunk
            except asyncio.CancelledError:
                logger.info("Async Ollama stream cancelled cleanly for request_id=%s", request.request_id)
                raise
            except httpx.TimeoutException as exc:
                self.circuit_breaker.record_failure()
                raise LLMTimeoutError(
                    f"Async Ollama stream timed out after {request.timeout_seconds}s.",
                    provider_id=self.provider_id,
                    model_id=target,
                ) from exc
            except (httpx.RemoteProtocolError, httpx.ReadError) as exc:
                self.circuit_breaker.record_failure()
                raise LLMOutputValidationError(
                    f"Async Ollama stream terminated at unexpected EOF: {exc}",
                    provider_id=self.provider_id,
                    model_id=target,
                ) from exc
            except httpx.HTTPError as exc:
                self.circuit_breaker.record_failure()
                raise LLMProviderError(
                    f"Async Ollama stream HTTP error: {exc}",
                    provider_id=self.provider_id,
                    model_id=target,
                    is_transient=True,
                ) from exc

        resp_obj = OllamaResponseParser.finalize_stream(chunks, request_id=request.request_id, model_id=target)
        self.circuit_breaker.record_success()
        self.accountant.record_usage(target, resp_obj.usage.prompt_tokens, resp_obj.usage.completion_tokens)


class CentralModelManager:
    """Thread-safe shared singleton registry ensuring all agents reuse ONE local provider instance."""

    _lock = threading.RLock()
    _instance: Optional[BaseLLMProvider] = None

    @classmethod
    def get_provider(cls, force_refresh: bool = False, **kwargs: Any) -> BaseLLMProvider:
        """Return the process-wide shared local LLM provider instance."""
        with cls._lock:
            if cls._instance is None or force_refresh or kwargs:
                settings = get_settings()
                chosen = (settings.llm_provider or "ollama").strip().lower()
                if chosen in ("ollama", "deepseek", "local"):
                    provider: BaseLLMProvider = OllamaProvider(**kwargs)
                else:
                    from packages.providers.llm import get_llm_provider

                    provider = get_llm_provider(chosen, **kwargs)
                if not kwargs:
                    cls._instance = provider
                return provider
            return cls._instance

    @classmethod
    def set_provider(cls, provider: Optional[BaseLLMProvider]) -> None:
        """Override or reset the central shared provider (primarily for deterministic test injection)."""
        with cls._lock:
            cls._instance = provider

    @classmethod
    def reset(cls) -> None:
        """Reset cached singleton instance."""
        cls.set_provider(None)
