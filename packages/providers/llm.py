"""Secure, Pluggable LLM Provider Adapter Framework for Terra AI (Phase 9E).

Provides:
1. BaseLLMProvider: Abstract base class with bounded retry, exponential backoff,
   secret scrubbing, and strict latency measurement.
2. Concrete Adapters:
   - MockLLMProvider: Hermetic, scriptable offline provider for unit tests and CI/CD.
   - GeminiRESTProvider: Direct Google AI Studio / Gemini REST API adapter.
   - OpenAICompatibleProvider: Generic OpenAI-compatible REST API adapter (Ollama, vLLM, OpenAI).
   - DeterministicFallbackProvider: Safe rule-based fallback when live providers are unavailable.
3. Typed Exceptions: Granular error hierarchy for failure isolation.
4. Output Validation & Secret Scrubbing: Prevents credential leakage and rejects oversized payloads.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
import json
import logging
import os
from pathlib import Path
import random
import re
import threading
import time
from enum import Enum
from typing import Any, Callable, Dict, List, Optional, Set, Tuple
import urllib.parse

from packages.config.settings import load_env_var
from packages.observability.metrics import metrics_registry
from packages.schemas.llm import (
    LLMGenerationParams,
    LLMMessage,
    LLMProviderStatus,
    LLMRequest,
    LLMResponse,
    LLMRole,
    LLMUsage,
)

logger = logging.getLogger(__name__)

# Maximum response length in characters to protect against denial-of-service / memory exhaustion
MAX_RESPONSE_CHARS = 65536
MAX_REQUEST_PAYLOAD_BYTES = 262144  # 256 KB


# ============================================================================
# Typed Exception Hierarchy
# ============================================================================

class LLMProviderError(Exception):
    """Base exception for all LLM provider errors."""

    def __init__(
        self,
        message: str,
        provider_id: str = "unknown",
        model_id: str = "unknown",
        is_transient: bool = False,
        retry_after: Optional[float] = None,
        status_code: Optional[int] = None,
    ):
        sanitized_msg = sanitize_provider_error(message)
        super().__init__(sanitized_msg)
        self.message = sanitized_msg
        self.provider_id = provider_id
        self.model_id = model_id
        self.is_transient = is_transient
        self.retry_after = retry_after
        self.status_code = status_code


class LLMConfigurationError(LLMProviderError):
    """Raised when provider configuration or credentials are missing or invalid."""
    pass


class LLMAuthenticationError(LLMProviderError):
    """Raised when authentication fails (HTTP 401/403). Non-transient; must not be retried."""
    pass


class LLMTimeoutError(LLMProviderError):
    """Raised when provider execution exceeds allowed duration. Transient."""

    def __init__(self, message: str, provider_id: str = "unknown", model_id: str = "unknown"):
        super().__init__(
            message=message,
            provider_id=provider_id,
            model_id=model_id,
            is_transient=True,
        )


class LLMRateLimitError(LLMProviderError):
    """Raised when provider rate limit is exceeded (HTTP 429). Transient."""

    def __init__(
        self,
        message: str,
        provider_id: str = "unknown",
        model_id: str = "unknown",
        retry_after: Optional[float] = None,
    ):
        super().__init__(
            message=message,
            provider_id=provider_id,
            model_id=model_id,
            is_transient=True,
            retry_after=retry_after,
            status_code=429,
        )


class LLMInvalidRequestError(LLMProviderError):
    """Raised when request payload or parameters violate model constraints. Non-transient."""
    pass


class LLMOutputValidationError(LLMProviderError):
    """Raised when output is malformed, truncated, or violates schema contracts."""
    pass


class LLMRefusalError(LLMProviderError):
    """Raised when provider safety filter or model refuses to generate completion."""
    pass


class LLMCircuitBreakerError(LLMProviderError):
    """Raised when circuit breaker trips due to repeated consecutive failures. Transient fast-fail."""
    pass


# ============================================================================
# Official Gemini Models, Deprecation Management & Routing Constants
# ============================================================================

ACTIVE_GEMINI_MODELS: Dict[str, Dict[str, Any]] = {
    "gemini-2.0-flash": {
        "status": "production_primary",
        "input_price_per_m": 0.10,
        "output_price_per_m": 0.40,
        "max_context": 1048576,
        "description": "Primary multimodal model for extraction, synthesis, and verification.",
    },
    "gemini-1.5-pro": {
        "status": "production_reasoning",
        "input_price_per_m": 1.25,
        "output_price_per_m": 5.00,
        "max_context": 2097152,
        "description": "High-capability reasoning model for complex multi-hop verification and critical adversarial review.",
    },
    "gemini-1.5-flash": {
        "status": "production_fast",
        "input_price_per_m": 0.075,
        "output_price_per_m": 0.30,
        "max_context": 1048576,
        "description": "Production fast multimodal model for high-throughput synthesis and general tasks.",
    },
    "gemini-2.0-flash-lite": {
        "status": "lightweight_fallback",
        "input_price_per_m": 0.05,
        "output_price_per_m": 0.20,
        "max_context": 1048576,
        "description": "Ultra-fast low-cost model for classification, intent routing, and transient fallback.",
    },
}

DEPRECATED_MODELS: Dict[str, str] = {
    "gemini-1.0-pro": "gemini-1.5-flash",
    "gemini-1.5-flash-001": "gemini-1.5-flash",
    "gemini-1.5-flash-latest": "gemini-1.5-flash",
    "gemini-1.5-pro-latest": "gemini-1.5-pro",
    "gemini-pro": "gemini-1.5-flash",
}


def resolve_active_model(model_name: str) -> Tuple[str, bool]:
    """Resolve model string to active supported Gemini model, transparently migrating deprecated models.

    Returns:
        (resolved_model_name, was_migrated)
    """
    clean_name = model_name.strip()
    if clean_name in DEPRECATED_MODELS:
        replacement = DEPRECATED_MODELS[clean_name]
        logger.warning(
            "[MODEL_DEPRECATION_MIGRATION] Model '%s' is deprecated/shut down by Google. "
            "Automatically migrating to active supported model '%s'.",
            clean_name,
            replacement,
        )
        return replacement, True
    return clean_name, False


class TaskType(str, Enum):
    ROUTING = "routing"
    EXTRACTION = "extraction"
    SYNTHESIS = "synthesis"
    COMPLEX_REASONING = "complex_reasoning"
    CRITIC = "critic"
    CRITICISM = "criticism"
    VERIFICATION = "verification"
    GENERAL = "general"


class ModelTaskRouter:
    """Configuration-driven task-specific model routing."""

    DEFAULT_MAP: Dict[TaskType, str] = {
        TaskType.ROUTING: "gemini-2.0-flash-lite",
        TaskType.EXTRACTION: "gemini-2.0-flash-lite",
        TaskType.SYNTHESIS: "gemini-2.0-flash",
        TaskType.COMPLEX_REASONING: "gemini-1.5-pro",
        TaskType.CRITIC: "gemini-1.5-pro",
        TaskType.CRITICISM: "gemini-1.5-pro",
        TaskType.VERIFICATION: "gemini-2.0-flash",
        TaskType.GENERAL: "gemini-2.0-flash",
    }

    def __init__(self, task_model_overrides: Optional[Dict[str, str]] = None):
        self.routing_table = dict(self.DEFAULT_MAP)
        if task_model_overrides:
            for k, v in task_model_overrides.items():
                try:
                    t_enum = TaskType(k)
                    self.routing_table[t_enum] = v
                except ValueError:
                    continue

    def get_model_for_task(self, task_type: TaskType | str) -> str:
        if isinstance(task_type, str):
            try:
                task_type = TaskType(task_type.lower())
            except ValueError:
                return self.routing_table.get(TaskType.GENERAL, "gemini-2.0-flash")
        return self.routing_table.get(task_type, "gemini-2.0-flash")

    @classmethod
    def route(cls, task_type: TaskType | str) -> str:
        """Class-level routing helper utilizing default routing table."""
        return cls().get_model_for_task(task_type)

    @classmethod
    def for_local_ollama(cls, model_name: str = "deepseek-r1:8b") -> "ModelTaskRouter":
        """Build a ModelTaskRouter mapping every task tier to local Ollama inference."""
        return cls({t.value: model_name for t in TaskType})


class CircuitBreakerState(str, Enum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


class CircuitBreaker:
    """Thread-safe circuit breaker preventing cascading failures and hammering unavailable providers."""

    def __init__(
        self,
        failure_threshold: int = 3,
        recovery_timeout_seconds: float = 30.0,
        emit_metrics: bool = False,
    ):
        self.failure_threshold = failure_threshold
        self.recovery_timeout_seconds = recovery_timeout_seconds
        self.emit_metrics = emit_metrics
        self.state = CircuitBreakerState.CLOSED
        self.consecutive_failures = 0
        self.last_failure_time: Optional[float] = None
        self._lock = threading.Lock()
        if self.emit_metrics:
            metrics_registry.set_gauge("llm_circuit_breaker_state", self.state.value.upper())

    def can_execute(self) -> bool:
        with self._lock:
            if self.state == CircuitBreakerState.CLOSED:
                return True
            if self.state == CircuitBreakerState.OPEN:
                if self.last_failure_time and (time.time() - self.last_failure_time) >= self.recovery_timeout_seconds:
                    self.state = CircuitBreakerState.HALF_OPEN
                    if self.emit_metrics:
                        metrics_registry.set_gauge("llm_circuit_breaker_state", self.state.value.upper())
                    logger.info("Circuit breaker entered HALF_OPEN state (canary request permitted).")
                    return True
                return False
            return True  # HALF_OPEN permits one canary

    def record_success(self):
        with self._lock:
            self.consecutive_failures = 0
            if self.state != CircuitBreakerState.CLOSED:
                logger.info("Circuit breaker recovered to CLOSED state.")
            self.state = CircuitBreakerState.CLOSED
            if self.emit_metrics:
                metrics_registry.set_gauge("llm_circuit_breaker_state", self.state.value.upper())

    def record_failure(self, is_fatal: bool = False):
        with self._lock:
            self.consecutive_failures += 1
            self.last_failure_time = time.time()
            if self.consecutive_failures >= self.failure_threshold or is_fatal:
                self.state = CircuitBreakerState.OPEN
                if self.emit_metrics:
                    metrics_registry.set_gauge("llm_circuit_breaker_state", self.state.value.upper())
                    metrics_registry.increment("llm_circuit_breaker_trips_total")
                logger.warning(
                    "Circuit breaker tripped to OPEN state after %d consecutive failures. "
                    "Failing fast for %.1fs.",
                    self.consecutive_failures,
                    self.recovery_timeout_seconds,
                )


class TokenCostAccountant:
    """Thread-safe token and financial cost accounting for provider invocations."""

    def __init__(self):
        self.total_prompt_tokens: int = 0
        self.total_completion_tokens: int = 0
        self.total_cost_usd: float = 0.0
        self._lock = threading.Lock()

    def record_usage(self, model: str, prompt_tokens: int, completion_tokens: int):
        with self._lock:
            self.total_prompt_tokens += prompt_tokens
            self.total_completion_tokens += completion_tokens
            low = (model or "").lower()
            if low.startswith(("deepseek-r1", "terra-deepseek", "llama", "qwen", "mistral", "ollama:")):
                rates = {"input_price_per_m": 0.0, "output_price_per_m": 0.0}
            else:
                rates = ACTIVE_GEMINI_MODELS.get(model, {"input_price_per_m": 0.075, "output_price_per_m": 0.30})
            input_cost = (prompt_tokens / 1_000_000.0) * rates["input_price_per_m"]
            output_cost = (completion_tokens / 1_000_000.0) * rates["output_price_per_m"]
            self.total_cost_usd += (input_cost + output_cost)

    def get_summary(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "total_prompt_tokens": self.total_prompt_tokens,
                "total_completion_tokens": self.total_completion_tokens,
                "total_tokens": self.total_prompt_tokens + self.total_completion_tokens,
                "total_cost_usd": round(self.total_cost_usd, 6),
            }


def compute_jittered_backoff(attempt: int, base: float = 0.5, max_backoff: float = 8.0) -> float:
    """Compute exponential backoff with full randomized jitter to prevent thundering herds."""
    exp_backoff = min(base * (2 ** attempt), max_backoff)
    return random.uniform(0.5 * exp_backoff, exp_backoff)


# ============================================================================
# Secret Scrubbing & Utility Functions
# ============================================================================

def sanitize_provider_error(error_str: str) -> str:
    """Scrub potential API keys, bearer tokens, and secrets from error strings."""
    if not error_str:
        return ""
    # Mask Bearer tokens
    scrubbed = re.sub(r"(Bearer\s+)[A-Za-z0-9_\-\.]{8,}", r"\1[REDACTED_TOKEN]", error_str, flags=re.IGNORECASE)
    # Mask API key parameters in URLs: ?key=AIza... or &key=...
    scrubbed = re.sub(r"([?&]key=)[^&\s]+", r"\1[REDACTED_KEY]", scrubbed, flags=re.IGNORECASE)
    # Mask Authorization headers
    scrubbed = re.sub(r"(x-goog-api-key['\"]?:\s*['\"]?)[^'\",\s]+", r"\1[REDACTED_KEY]", scrubbed, flags=re.IGNORECASE)
    # Mask standard OpenAI-like or general keys
    scrubbed = re.sub(r"(sk-[a-zA-Z0-9_\-]{16,})", "[REDACTED_API_KEY]", scrubbed)
    scrubbed = re.sub(r"(AIza[0-9A-Za-z\-_]{25,})", "[REDACTED_API_KEY]", scrubbed)
    return scrubbed


# ============================================================================
# Abstract Base LLM Provider
# ============================================================================

class BaseLLMProvider(ABC):
    """Abstract base class for all pluggable LLM provider adapters."""

    def __init__(
        self,
        default_model: str,
        timeout_seconds: float = 15.0,
        max_retries: int = 2,
        circuit_breaker: Optional[CircuitBreaker] = None,
        accountant: Optional[TokenCostAccountant] = None,
        task_router: Optional[ModelTaskRouter] = None,
    ):
        resolved_default, _ = resolve_active_model(default_model)
        self.default_model = resolved_default
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self.circuit_breaker = circuit_breaker or CircuitBreaker()
        self.accountant = accountant or TokenCostAccountant()
        self.task_router = task_router or ModelTaskRouter()

    @property
    @abstractmethod
    def provider_id(self) -> str:
        """Normalized unique identifier for the provider adapter."""
        pass

    @abstractmethod
    def is_configured(self) -> bool:
        """Return True if credentials and endpoint configuration are ready."""
        pass

    @abstractmethod
    def _execute_single_request(self, request: LLMRequest, target_model: str) -> LLMResponse:
        """Subclass implementation of single round-trip HTTP or in-memory invocation."""
        pass

    def get_status(self) -> LLMProviderStatus:
        """Report provider health and configuration readiness."""
        return LLMProviderStatus(
            provider_id=self.provider_id,
            is_configured=self.is_configured(),
            is_live=self.provider_id not in ("mock", "fallback"),
            model_id=self.default_model,
        )

    def generate(
        self,
        request: LLMRequest,
        max_retries: Optional[int] = None,
    ) -> LLMResponse:
        """Execute model generation with bounded retries, exponential backoff, and secret protection."""
        raw_target = request.model_override
        if not raw_target and getattr(request, "task_type", None):
            raw_target = self.task_router.get_model_for_task(request.task_type)
        if not raw_target:
            raw_target = self.default_model
        target_model, _ = resolve_active_model(raw_target)

        allowed_retries = max_retries if max_retries is not None else self.max_retries

        # Check circuit breaker before attempting execution
        if not self.circuit_breaker.can_execute():
            raise LLMCircuitBreakerError(
                f"Circuit breaker is OPEN for provider '{self.provider_id}'. Fast-failing request.",
                provider_id=self.provider_id,
                model_id=target_model,
            )

        # Validate request payload size
        total_msg_len = sum(len(m.content) for m in request.messages)
        if total_msg_len > MAX_REQUEST_PAYLOAD_BYTES:
            raise LLMInvalidRequestError(
                f"Total request message size ({total_msg_len} chars) exceeds maximum limit "
                f"({MAX_REQUEST_PAYLOAD_BYTES} chars).",
                provider_id=self.provider_id,
                model_id=target_model,
            )

        last_error: Optional[Exception] = None

        for attempt in range(allowed_retries + 1):
            try:
                t0 = time.perf_counter()
                response = self._execute_single_request(request, target_model)
                latency_ms = (time.perf_counter() - t0) * 1000.0

                # Validate response bounds
                if len(response.content) > MAX_RESPONSE_CHARS:
                    raise LLMOutputValidationError(
                        f"Response content length ({len(response.content)} chars) exceeds maximum "
                        f"allowed bound ({MAX_RESPONSE_CHARS} chars).",
                        provider_id=self.provider_id,
                        model_id=target_model,
                    )

                response.latency_ms = round(latency_ms, 2)
                response.metadata["attempt_count"] = attempt + 1

                # Record success in circuit breaker and usage accountant
                self.circuit_breaker.record_success()
                if response.usage:
                    self.accountant.record_usage(
                        target_model,
                        response.usage.prompt_tokens,
                        response.usage.completion_tokens,
                    )

                return response

            except LLMAuthenticationError:
                # Fatal: Never retry authentication errors
                self.circuit_breaker.record_failure(is_fatal=True)
                raise
            except LLMInvalidRequestError:
                # Fatal: Never retry invalid requests
                raise
            except LLMOutputValidationError:
                # Fatal: Never retry output validation failures
                raise
            except LLMRefusalError:
                # Fatal: Never retry safety refusals
                raise
            except LLMConfigurationError:
                # Fatal: Configuration missing
                self.circuit_breaker.record_failure(is_fatal=True)
                raise
            except (LLMTimeoutError, LLMRateLimitError) as transient_err:
                last_error = transient_err
                self.circuit_breaker.record_failure()
                if attempt < allowed_retries:
                    backoff = transient_err.retry_after or compute_jittered_backoff(attempt)
                    logger.warning(
                        "LLM transient error on %s/%s (attempt %d/%d): %s. Backing off %.2fs.",
                        self.provider_id,
                        target_model,
                        attempt + 1,
                        allowed_retries + 1,
                        transient_err.message,
                        backoff,
                    )
                    time.sleep(backoff)
                else:
                    break
            except Exception as unhandled:
                last_error = unhandled
                self.circuit_breaker.record_failure()
                if attempt < allowed_retries:
                    backoff = compute_jittered_backoff(attempt)
                    logger.warning(
                        "LLM unexpected exception on %s/%s (attempt %d/%d): %s. Backing off %.2fs.",
                        self.provider_id,
                        target_model,
                        attempt + 1,
                        allowed_retries + 1,
                        sanitize_provider_error(str(unhandled)),
                        backoff,
                    )
                    time.sleep(backoff)
                else:
                    break

        # Retries exhausted
        if isinstance(last_error, LLMProviderError):
            raise last_error
        raise LLMProviderError(
            f"Provider '{self.provider_id}' call failed after {allowed_retries + 1} attempts: {last_error}",
            provider_id=self.provider_id,
            model_id=target_model,
        )


# ============================================================================
# Hermetic Mock LLM Provider
# ============================================================================

class MockLLMProvider(BaseLLMProvider):
    """Hermetic, offline mock provider for automated tests, benchmarks, and CI/CD."""

    def __init__(
        self,
        default_model: str = "mock-model-v1",
        timeout_seconds: float = 5.0,
        max_retries: int = 2,
        **kwargs,
    ):
        super().__init__(
            default_model=default_model,
            timeout_seconds=timeout_seconds,
            max_retries=max_retries,
            **kwargs,
        )
        self.canned_responses: List[str] = []
        self.canned_dict: Dict[str, str] = {}
        self.simulated_errors: List[Exception] = []
        self.call_history: List[LLMRequest] = []

    @property
    def provider_id(self) -> str:
        return "mock"

    def is_configured(self) -> bool:
        return True

    def register_response(self, text: str) -> None:
        """Enqueue a canned response to be returned sequentially."""
        self.canned_responses.append(text)

    def register_keyword_response(self, keyword: str, text: str) -> None:
        """Map a prompt keyword to a canned response."""
        self.canned_dict[keyword.lower()] = text

    def register_simulated_error(self, exc: Exception) -> None:
        """Enqueue an exception to be raised on subsequent invocation."""
        self.simulated_errors.append(exc)

    def _execute_single_request(self, request: LLMRequest, target_model: str) -> LLMResponse:
        self.call_history.append(request)

        # 1. Pop simulated error if queued
        if self.simulated_errors:
            err = self.simulated_errors.pop(0)
            raise err

        # 2. Check keyword responses
        query_text = " ".join(m.content for m in request.messages).lower()
        for kw, resp_text in self.canned_dict.items():
            if kw in query_text:
                return LLMResponse(
                    request_id=request.request_id,
                    provider_id=self.provider_id,
                    model_id=target_model,
                    content=resp_text,
                    finish_reason="stop",
                    usage=LLMUsage(
                        prompt_tokens=max(1, len(query_text) // 4),
                        completion_tokens=max(1, len(resp_text) // 4),
                        total_tokens=max(2, (len(query_text) + len(resp_text)) // 4),
                    ),
                    latency_ms=1.5,
                    fallback_applied=False,
                )

        # 3. Pop sequential canned response
        if self.canned_responses:
            resp_text = self.canned_responses.pop(0)
            return LLMResponse(
                request_id=request.request_id,
                provider_id=self.provider_id,
                model_id=target_model,
                content=resp_text,
                finish_reason="stop",
                usage=LLMUsage(
                    prompt_tokens=max(1, len(query_text) // 4),
                    completion_tokens=max(1, len(resp_text) // 4),
                    total_tokens=max(2, (len(query_text) + len(resp_text)) // 4),
                ),
                latency_ms=1.2,
                fallback_applied=False,
            )

        # 4. Default structured mock response
        default_resp = json.dumps({
            "status": "success",
            "message": "Deterministic mock response for Terra AI.",
            "request_id": request.request_id,
        })
        return LLMResponse(
            request_id=request.request_id,
            provider_id=self.provider_id,
            model_id=target_model,
            content=default_resp,
            finish_reason="stop",
            usage=LLMUsage(prompt_tokens=10, completion_tokens=15, total_tokens=25),
            latency_ms=1.0,
            fallback_applied=False,
        )


# ============================================================================
# Google Gemini REST Provider
# ============================================================================

def get_gemini_api_key(explicit_key: Optional[str] = None) -> Optional[str]:
    """Retrieve Gemini API key from explicit argument, environment, or gitignored .env.local."""
    if explicit_key and explicit_key.strip():
        return explicit_key.strip()
    return load_env_var(("TERRA_GEMINI_API_KEY", "GEMINI_API_KEY"))


class GeminiRESTProvider(BaseLLMProvider):
    """Google Gemini REST API adapter using standard HTTP transport.
    
    Zero third-party vendor SDK dependencies; relies strictly on requests or standard library.
    Configured via GEMINI_API_KEY / TERRA_GEMINI_API_KEY environment variable.
    """

    DEFAULT_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"

    def __init__(
        self,
        api_key: Optional[str] = None,
        default_model: str = "gemini-2.0-flash",
        fallback_model: Optional[str] = "gemini-2.0-flash-lite",
        enable_fallback: bool = True,
        base_url: Optional[str] = None,
        timeout_seconds: float = 15.0,
        max_retries: int = 2,
    ):
        resolved_default, _ = resolve_active_model(default_model)
        super().__init__(
            default_model=resolved_default,
            timeout_seconds=timeout_seconds,
            max_retries=max_retries,
        )
        self._api_key = get_gemini_api_key(api_key)
        self.base_url = (base_url or os.environ.get("GEMINI_BASE_URL") or self.DEFAULT_BASE_URL).rstrip("/")
        fb_raw = fallback_model or os.environ.get("GEMINI_FALLBACK_MODEL", "gemini-2.0-flash-lite")
        resolved_fb, _ = resolve_active_model(fb_raw)
        self.fallback_model = resolved_fb
        self.enable_fallback = enable_fallback

    @property
    def provider_id(self) -> str:
        return "gemini"

    def is_configured(self) -> bool:
        return bool(self._api_key and len(self._api_key.strip()) > 0)

    def generate(
        self,
        request: LLMRequest,
        max_retries: Optional[int] = None,
    ) -> LLMResponse:
        """Execute model generation with bounded retries and automated model fallback (DEFECT-GEM-01)."""
        target_model = request.model_override or self.default_model
        try:
            return super().generate(request, max_retries=max_retries)
        except (LLMRateLimitError, LLMTimeoutError, LLMProviderError) as exc:
            # Fallback eligibility: transient errors only (429 rate limit, 5xx overload, timeout)
            # Never fallback on authentication failures (401/403), bad payloads (400), or configuration errors.
            is_eligible_transient = (
                getattr(exc, "is_transient", False)
                or getattr(exc, "status_code", 0) in (429, 500, 502, 503, 504)
                or isinstance(exc, (LLMRateLimitError, LLMTimeoutError))
            )
            if (
                self.enable_fallback
                and self.fallback_model
                and self.fallback_model != target_model
                and is_eligible_transient
            ):
                logger.warning(
                    "Gemini primary model '%s' transient failure (%s: %s). "
                    "Initiating automated fallback to '%s'.",
                    target_model,
                    type(exc).__name__,
                    sanitize_provider_error(str(exc)),
                    self.fallback_model,
                )
                fallback_req = request.model_copy(update={"model_override": self.fallback_model})
                try:
                    resp = super().generate(fallback_req, max_retries=max_retries)
                    resp.fallback_applied = True
                    resp.metadata["fallback_from_model"] = target_model
                    resp.metadata["fallback_to_model"] = self.fallback_model
                    resp.metadata["fallback_reason"] = f"{type(exc).__name__}: {sanitize_provider_error(str(exc))}"
                    return resp
                except Exception as fb_exc:
                    logger.error(
                        "Gemini fallback model '%s' also failed: %s",
                        self.fallback_model,
                        sanitize_provider_error(str(fb_exc)),
                    )
                    raise fb_exc
            raise

    def _execute_single_request(self, request: LLMRequest, target_model: str) -> LLMResponse:
        if not self.is_configured():
            raise LLMConfigurationError(
                "Gemini REST provider is not configured. Missing GEMINI_API_KEY or TERRA_GEMINI_API_KEY.",
                provider_id=self.provider_id,
                model_id=target_model,
            )

        import requests

        url = f"{self.base_url}/models/{target_model}:generateContent"
        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": self._api_key,
        }

        # Build contents structure
        contents: List[Dict[str, Any]] = []
        for msg in request.messages:
            role = "user" if msg.role in (LLMRole.USER, LLMRole.SYSTEM) else "model"
            contents.append({"role": role, "parts": [{"text": msg.content}]})

        body: Dict[str, Any] = {
            "contents": contents,
            "generationConfig": {
                "temperature": request.parameters.temperature,
                "maxOutputTokens": request.parameters.max_tokens,
            },
        }

        if request.parameters.top_p is not None:
            body["generationConfig"]["topP"] = request.parameters.top_p
        if request.parameters.stop_sequences:
            body["generationConfig"]["stopSequences"] = request.parameters.stop_sequences
        if request.parameters.response_format == "json_object":
            body["generationConfig"]["responseMimeType"] = "application/json"
        if request.system_instruction:
            body["systemInstruction"] = {
                "parts": [{"text": request.system_instruction}]
            }

        try:
            resp = requests.post(
                url,
                headers=headers,
                json=body,
                timeout=request.timeout_seconds,
            )
        except requests.Timeout as timeout_err:
            raise LLMTimeoutError(
                f"Gemini API request timed out after {request.timeout_seconds}s.",
                provider_id=self.provider_id,
                model_id=target_model,
            ) from timeout_err
        except requests.RequestException as req_err:
            raise LLMProviderError(
                f"Gemini API network connection error: {req_err}",
                provider_id=self.provider_id,
                model_id=target_model,
                is_transient=True,
            ) from req_err

        # Handle HTTP error status codes
        if resp.status_code == 401 or resp.status_code == 403:
            raise LLMAuthenticationError(
                f"Gemini API authentication failed (HTTP {resp.status_code}). Check API key credentials.",
                provider_id=self.provider_id,
                model_id=target_model,
                status_code=resp.status_code,
            )
        elif resp.status_code == 429:
            retry_after = None
            retry_header = resp.headers.get("Retry-After")
            if retry_header and retry_header.isdigit():
                retry_after = float(retry_header)
            raise LLMRateLimitError(
                f"Gemini API rate limit exceeded (HTTP 429).",
                provider_id=self.provider_id,
                model_id=target_model,
                retry_after=retry_after,
            )
        elif resp.status_code == 400:
            raise LLMInvalidRequestError(
                f"Gemini API rejected request payload (HTTP 400): {resp.text[:200]}",
                provider_id=self.provider_id,
                model_id=target_model,
                status_code=400,
            )
        elif resp.status_code >= 500:
            raise LLMProviderError(
                f"Gemini API internal service error (HTTP {resp.status_code}).",
                provider_id=self.provider_id,
                model_id=target_model,
                is_transient=True,
                status_code=resp.status_code,
            )
        elif resp.status_code != 200:
            raise LLMProviderError(
                f"Gemini API unexpected HTTP {resp.status_code}: {resp.text[:200]}",
                provider_id=self.provider_id,
                model_id=target_model,
                status_code=resp.status_code,
            )

        data = resp.json()
        candidates = data.get("candidates", [])
        if not candidates:
            # Check for safety filter refusal
            prompt_feedback = data.get("promptFeedback", {})
            block_reason = prompt_feedback.get("blockReason")
            if block_reason:
                raise LLMRefusalError(
                    f"Gemini prompt blocked by safety filter: {block_reason}",
                    provider_id=self.provider_id,
                    model_id=target_model,
                )
            raise LLMOutputValidationError(
                "Gemini returned empty candidates list with no text.",
                provider_id=self.provider_id,
                model_id=target_model,
            )

        first_candidate = candidates[0]
        content_obj = first_candidate.get("content", {})
        parts = content_obj.get("parts", [])
        text = "".join(p.get("text", "") for p in parts)
        finish_reason = first_candidate.get("finishReason", "stop")

        usage_meta = data.get("usageMetadata", {})
        usage = LLMUsage(
            prompt_tokens=usage_meta.get("promptTokenCount", 0),
            completion_tokens=usage_meta.get("candidatesTokenCount", 0),
            total_tokens=usage_meta.get("totalTokenCount", 0),
        )

        return LLMResponse(
            request_id=request.request_id,
            provider_id=self.provider_id,
            model_id=target_model,
            content=text,
            finish_reason=finish_reason.lower(),
            usage=usage,
            latency_ms=0.0,
            fallback_applied=False,
        )


# ============================================================================
# OpenAI-Compatible REST Provider
# ============================================================================

class OpenAICompatibleProvider(BaseLLMProvider):
    """Generic OpenAI-compatible REST API adapter.
    
    Compatible with OpenAI, Ollama, vLLM, LocalAI, Azure OpenAI, and compatible endpoints.
    Configured via OPENAI_API_KEY / TERRA_OPENAI_API_KEY and OPENAI_BASE_URL.
    """

    DEFAULT_BASE_URL = "https://api.openai.com/v1"

    def __init__(
        self,
        api_key: Optional[str] = None,
        default_model: str = "gpt-4o-mini",
        base_url: Optional[str] = None,
        timeout_seconds: float = 15.0,
        max_retries: int = 2,
    ):
        super().__init__(
            default_model=default_model,
            timeout_seconds=timeout_seconds,
            max_retries=max_retries,
        )
        self._api_key = api_key or os.environ.get("OPENAI_API_KEY") or os.environ.get("TERRA_OPENAI_API_KEY")
        self.base_url = (base_url or os.environ.get("OPENAI_BASE_URL") or self.DEFAULT_BASE_URL).rstrip("/")

    @property
    def provider_id(self) -> str:
        return "openai_compatible"

    def is_configured(self) -> bool:
        # Some local providers (Ollama / LocalAI) may run without an explicit API key
        if "localhost" in self.base_url or "127.0.0.1" in self.base_url:
            return True
        return bool(self._api_key and len(self._api_key.strip()) > 0)

    def _execute_single_request(self, request: LLMRequest, target_model: str) -> LLMResponse:
        if not self.is_configured():
            raise LLMConfigurationError(
                "OpenAI-compatible provider is not configured. Missing OPENAI_API_KEY.",
                provider_id=self.provider_id,
                model_id=target_model,
            )

        import requests

        url = f"{self.base_url}/chat/completions"
        headers = {"Content-Type": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"

        messages: List[Dict[str, Any]] = []
        if request.system_instruction:
            messages.append({"role": "system", "content": request.system_instruction})
        for msg in request.messages:
            messages.append({"role": msg.role.value, "content": msg.content})

        body: Dict[str, Any] = {
            "model": target_model,
            "messages": messages,
            "temperature": request.parameters.temperature,
            "max_tokens": request.parameters.max_tokens,
        }

        if request.parameters.top_p is not None:
            body["top_p"] = request.parameters.top_p
        if request.parameters.stop_sequences:
            body["stop"] = request.parameters.stop_sequences
        if request.parameters.response_format == "json_object":
            body["response_format"] = {"type": "json_object"}

        try:
            resp = requests.post(
                url,
                headers=headers,
                json=body,
                timeout=request.timeout_seconds,
            )
        except requests.Timeout as timeout_err:
            raise LLMTimeoutError(
                f"OpenAI-compatible request timed out after {request.timeout_seconds}s.",
                provider_id=self.provider_id,
                model_id=target_model,
            ) from timeout_err
        except requests.RequestException as req_err:
            raise LLMProviderError(
                f"OpenAI-compatible network error: {req_err}",
                provider_id=self.provider_id,
                model_id=target_model,
                is_transient=True,
            ) from req_err

        if resp.status_code in (401, 403):
            raise LLMAuthenticationError(
                f"OpenAI-compatible authentication failure (HTTP {resp.status_code}). Check API credentials.",
                provider_id=self.provider_id,
                model_id=target_model,
                status_code=resp.status_code,
            )
        elif resp.status_code == 429:
            retry_after = None
            retry_header = resp.headers.get("Retry-After")
            if retry_header and retry_header.isdigit():
                retry_after = float(retry_header)
            raise LLMRateLimitError(
                f"OpenAI-compatible rate limit reached (HTTP 429).",
                provider_id=self.provider_id,
                model_id=target_model,
                retry_after=retry_after,
            )
        elif resp.status_code == 400:
            raise LLMInvalidRequestError(
                f"OpenAI-compatible rejected request (HTTP 400): {resp.text[:200]}",
                provider_id=self.provider_id,
                model_id=target_model,
                status_code=400,
            )
        elif resp.status_code >= 500:
            raise LLMProviderError(
                f"OpenAI-compatible service error (HTTP {resp.status_code}).",
                provider_id=self.provider_id,
                model_id=target_model,
                is_transient=True,
                status_code=resp.status_code,
            )
        elif resp.status_code != 200:
            raise LLMProviderError(
                f"OpenAI-compatible unexpected HTTP {resp.status_code}: {resp.text[:200]}",
                provider_id=self.provider_id,
                model_id=target_model,
                status_code=resp.status_code,
            )

        data = resp.json()
        choices = data.get("choices", [])
        if not choices:
            raise LLMOutputValidationError(
                "OpenAI-compatible response missing 'choices' list.",
                provider_id=self.provider_id,
                model_id=target_model,
            )

        first_choice = choices[0]
        msg = first_choice.get("message", {})
        text = msg.get("content", "")
        finish_reason = first_choice.get("finish_reason", "stop")

        raw_usage = data.get("usage", {})
        usage = LLMUsage(
            prompt_tokens=raw_usage.get("prompt_tokens", 0),
            completion_tokens=raw_usage.get("completion_tokens", 0),
            total_tokens=raw_usage.get("total_tokens", 0),
        )

        return LLMResponse(
            request_id=request.request_id,
            provider_id=self.provider_id,
            model_id=target_model,
            content=text,
            finish_reason=finish_reason,
            usage=usage,
            latency_ms=0.0,
            fallback_applied=False,
        )


# ============================================================================
# Deterministic Fallback Provider
# ============================================================================

class DeterministicFallbackProvider(BaseLLMProvider):
    """Guaranteed fallback provider returning deterministic, safe structured responses.
    
    Used when external providers are unconfigured, unauthenticated, or offline.
    Guarantees zero unhandled crashes while explicitly setting fallback_applied=True.
    """

    def __init__(self, default_model: str = "deterministic-rule-v1"):
        super().__init__(default_model=default_model, timeout_seconds=1.0, max_retries=0)

    @property
    def provider_id(self) -> str:
        return "fallback"

    def is_configured(self) -> bool:
        return True

    def _execute_single_request(self, request: LLMRequest, target_model: str) -> LLMResponse:
        # Build safe deterministic response text
        fallback_data = {
            "status": "deterministic_fallback",
            "message": "Nội dung được tạo bởi cơ chế fallback an toàn của Terra AI.",
            "request_id": request.request_id,
            "fallback_applied": True,
        }
        return LLMResponse(
            request_id=request.request_id,
            provider_id=self.provider_id,
            model_id=target_model,
            content=json.dumps(fallback_data, ensure_ascii=False),
            finish_reason="stop",
            usage=LLMUsage(prompt_tokens=0, completion_tokens=0, total_tokens=0),
            latency_ms=0.1,
            fallback_applied=True,
            metadata={"reason": "deterministic_fallback_invoked"},
        )


# ============================================================================
# Provider Factory Function
# ============================================================================

def get_llm_provider(
    provider_name: Optional[str] = None,
    **kwargs,
) -> BaseLLMProvider:
    """Instantiate and return an LLM provider based on name or environment variable."""
    chosen = (provider_name or os.environ.get("TERRA_LLM_PROVIDER") or os.environ.get("LLM_PROVIDER") or "ollama").strip().lower()

    if chosen in ("ollama", "deepseek", "local"):
        from packages.providers.ollama import OllamaProvider

        return OllamaProvider(**kwargs)
    elif chosen in ("mock", "fake", "test"):
        return MockLLMProvider(**kwargs)
    elif chosen in ("gemini", "google"):
        return GeminiRESTProvider(**kwargs)
    elif chosen in ("openai", "openai_compatible", "vllm"):
        return OpenAICompatibleProvider(**kwargs)
    elif chosen in ("fallback", "deterministic"):
        return DeterministicFallbackProvider(**kwargs)
    else:
        logger.warning("Unrecognized provider '%s'. Falling back to MockLLMProvider.", chosen)
        return MockLLMProvider(**kwargs)
