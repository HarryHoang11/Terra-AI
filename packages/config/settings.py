"""Centralized Typed Configuration, DSN Resolution, and Credential Sanitization.

Lives at the lowest package layer so both `packages/*` and `services/*` can depend on it
without upward layer inversion or circular imports.
"""

from __future__ import annotations

import os
from pathlib import Path
import re
from typing import Any, List, Optional
import urllib.parse
from pydantic import BaseModel, ConfigDict, Field


SQL_IDENTIFIER_PATTERN = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]{0,62}$")


def validate_sql_identifier(identifier: str, kind: str = "table") -> str:
    """Validate SQL identifier against strict PostgreSQL naming allowlist."""
    if not identifier or not isinstance(identifier, str) or not SQL_IDENTIFIER_PATTERN.match(identifier):
        raise ValueError(
            f"Invalid PostgreSQL {kind} identifier: {identifier!r}. "
            "Must match ^[a-zA-Z_][a-zA-Z0-9_]{{0,62}}$."
        )
    return identifier


def sanitize_db_url(url: Optional[str]) -> str:
    """Mask password and credentials in database URL for safe, leak-free audit logging."""
    if not url:
        return "<unset>"
    try:
        parsed = urllib.parse.urlparse(url)
        if parsed.password:
            netloc = f"{parsed.username}:***@{parsed.hostname}"
            if parsed.port:
                netloc += f":{parsed.port}"
            return urllib.parse.urlunparse(
                (parsed.scheme, netloc, parsed.path, parsed.params, parsed.query, parsed.fragment)
            )
        return url
    except Exception:
        return "postgresql://***:***@***"


def sanitize_error_message(msg: Any) -> str:
    """Strip embedded credentials (passwords, API keys, bearer tokens) from error text."""
    text = str(msg or "")
    text = re.sub(r":([^:@\s/]+)@", ":***@", text)
    text = re.sub(r"AIza[0-9A-Za-z-_]{35}", "[REDACTED_API_KEY]", text)
    text = re.sub(r"(?i)(api[_-]?key|token|secret|password)\s*[:=]\s*([^\s,;]+)", r"\1=[REDACTED]", text)
    text = re.sub(r"(?i)bearer\s+[A-Za-z0-9\-\._~\+\/]+=*", "Bearer [REDACTED]", text)
    return text


def load_env_var(keys: tuple[str, ...]) -> Optional[str]:
    """Resolve configuration value from environment or local gitignored .env files without logging."""
    for k in keys:
        val = os.environ.get(k)
        if val and val.strip():
            return val.strip()

    repo_root = Path(__file__).resolve().parent.parent.parent
    candidates = [
        Path.cwd() / ".env.local",
        repo_root / ".env.local",
        Path.cwd() / ".env",
        repo_root / ".env",
    ]
    for candidate in candidates:
        if candidate.exists() and candidate.is_file():
            try:
                for line in candidate.read_text(encoding="utf-8", errors="ignore").splitlines():
                    stripped = line.strip()
                    if not stripped or stripped.startswith("#"):
                        continue
                    for k in keys:
                        prefix = f"{k}="
                        if stripped.startswith(prefix):
                            val = stripped[len(prefix):].strip().strip("\"'")
                            if val:
                                return val
            except OSError:
                continue
    return None


def get_test_database_url() -> Optional[str]:
    """Retrieve database URL from environment or gitignored local config file."""
    url = os.environ.get("TERRA_TEST_DB_URL")
    if url:
        return url
    found = load_env_var(("TERRA_TEST_DB_URL",))
    if found:
        os.environ["TERRA_TEST_DB_URL"] = found
    return found


def validate_loopback_url(url: str) -> str:
    """Validate that an endpoint URL resolves/points strictly to localhost loopback."""
    parsed = urllib.parse.urlparse((url or "").strip())
    if parsed.scheme not in ("http", "https"):
        raise ValueError(f"Unsupported scheme for local LLM URL: {parsed.scheme!r}")
    host = (parsed.hostname or "").strip().lower()
    if host not in ("127.0.0.1", "localhost", "::1"):
        raise ValueError(
            f"Non-loopback host '{host}' rejected when local_only_llm=True; "
            "must bind to 127.0.0.1, localhost, or ::1."
        )
    return url.rstrip("/")


class RuntimeSettings(BaseModel):
    """Explicit, validated runtime configuration for Terra Trace."""

    model_config = ConfigDict(extra="forbid")

    environment: str = Field(default="test", description="Runtime environment (test, local, staging, production).")
    database_url: Optional[str] = Field(default=None, description="Primary PostgreSQL connection DSN.")
    audit_database_url: Optional[str] = Field(default=None, description="Optional separate audit ledger DSN.")
    db_pool_min: int = Field(default=2, ge=1, le=100)
    db_pool_max: int = Field(default=10, ge=1, le=200)
    db_pool_timeout: float = Field(default=5.0, ge=0.1, le=60.0)
    max_request_bytes: int = Field(default=10 * 1024 * 1024, ge=1024)
    log_level: str = Field(default="INFO")
    structured_logs: bool = Field(default=False)
    staging_api_keys: List[str] = Field(default_factory=list)
    allow_dev_fallback_keys: bool = Field(default=False)

    # Local-first AI / Ollama DeepSeek configuration (Phase 19.10)
    llm_provider: str = Field(default="ollama")
    ollama_base_url: str = Field(default="http://127.0.0.1:11434")
    ollama_model: str = Field(default="deepseek-r1:8b")
    ollama_custom_model: Optional[str] = Field(default=None)
    ollama_num_ctx: int = Field(default=4096, ge=512, le=32768)
    ollama_max_tokens: int = Field(default=512, ge=64, le=8192)
    ollama_timeout_seconds: float = Field(default=500.0, ge=1.0, le=600.0)
    ollama_max_concurrency: int = Field(default=1, ge=1, le=8)
    ollama_max_queue_size: int = Field(default=8, ge=1, le=64)
    ollama_keep_alive: str = Field(default="5m")
    default_language: str = Field(default="vi")
    local_only_llm: bool = Field(default=True)

    # Phase 19.11: Bounded Planning, Recovery, Context & Cache Controls
    max_planning_iterations: int = Field(default=3, ge=1, le=10)
    max_plan_steps: int = Field(default=10, ge=1, le=25)
    max_step_retries: int = Field(default=2, ge=0, le=5)
    max_replan_attempts: int = Field(default=2, ge=0, le=5)
    max_execution_seconds: float = Field(default=300.0, ge=10.0, le=1800.0)
    max_context_tokens: int = Field(default=4096, ge=512, le=32768)
    max_output_correction_retries: int = Field(default=2, ge=0, le=3)
    enable_intermediate_cache: bool = Field(default=True)

    @property
    def is_production(self) -> bool:
        return self.environment.lower() in ("production", "prod")

    @property
    def is_non_prod_dev(self) -> bool:
        return self.environment.lower() in ("test", "local", "dev", "development")


def get_settings() -> RuntimeSettings:
    """Build current runtime settings from environment variables."""
    env = (os.getenv("ENVIRONMENT") or os.getenv("TERRA_ENV") or "test").strip().lower()
    raw_keys = os.getenv("STAGING_API_KEYS", "")
    parsed_keys = [k.strip() for k in raw_keys.split(",") if k.strip()]

    db_url = os.getenv("DATABASE_URL") or get_test_database_url()
    audit_url = os.getenv("TERRA_AUDIT_DB_URL") or db_url

    allow_dev = os.getenv("TERRA_ALLOW_DEV_TOKENS", "").lower() in ("1", "true", "yes")
    if env in ("production", "prod"):
        allow_dev = False

    local_only_raw = load_env_var(("TERRA_LOCAL_ONLY_LLM",))
    local_only = True if local_only_raw is None else local_only_raw.lower() in ("1", "true", "yes")

    raw_base_url = load_env_var(("TERRA_OLLAMA_BASE_URL", "OLLAMA_BASE_URL")) or "http://127.0.0.1:11434"
    if local_only:
        raw_base_url = validate_loopback_url(raw_base_url)

    return RuntimeSettings(
        environment=env,
        database_url=db_url,
        audit_database_url=audit_url,
        db_pool_min=int(os.getenv("DB_POOL_MIN", "2")),
        db_pool_max=int(os.getenv("DB_POOL_MAX", "10")),
        db_pool_timeout=float(os.getenv("DB_POOL_TIMEOUT", "5.0")),
        max_request_bytes=int(os.getenv("MAX_REQUEST_BYTES", str(10 * 1024 * 1024))),
        log_level=(os.getenv("LOG_LEVEL") or os.getenv("TERRA_LOG_LEVEL") or "INFO").upper(),
        structured_logs=os.getenv("TERRA_STRUCTURED_LOGS", "0").lower() in ("1", "true", "yes"),
        staging_api_keys=parsed_keys,
        allow_dev_fallback_keys=allow_dev,
        llm_provider=(load_env_var(("TERRA_LLM_PROVIDER", "LLM_PROVIDER")) or "ollama").lower(),
        ollama_base_url=raw_base_url,
        ollama_model=load_env_var(("TERRA_OLLAMA_MODEL", "OLLAMA_MODEL")) or "deepseek-r1:8b",
        ollama_custom_model=load_env_var(("TERRA_OLLAMA_CUSTOM_MODEL",)),
        ollama_num_ctx=int(load_env_var(("TERRA_OLLAMA_NUM_CTX",)) or "4096"),
        ollama_max_tokens=int(load_env_var(("TERRA_OLLAMA_MAX_TOKENS",)) or "512"),
        ollama_timeout_seconds=float(load_env_var(("TERRA_OLLAMA_TIMEOUT",)) or "500.0"),
        ollama_max_concurrency=int(load_env_var(("TERRA_OLLAMA_MAX_CONCURRENCY",)) or "1"),
        ollama_max_queue_size=int(load_env_var(("TERRA_OLLAMA_MAX_QUEUE_SIZE",)) or "8"),
        ollama_keep_alive=load_env_var(("TERRA_OLLAMA_KEEP_ALIVE",)) or "5m",
        default_language=(load_env_var(("TERRA_DEFAULT_LANGUAGE",)) or "vi").lower(),
        local_only_llm=local_only,
        max_planning_iterations=int(load_env_var(("TERRA_MAX_PLANNING_ITERATIONS",)) or "3"),
        max_plan_steps=int(load_env_var(("TERRA_MAX_PLAN_STEPS",)) or "10"),
        max_step_retries=int(load_env_var(("TERRA_MAX_STEP_RETRIES",)) or "2"),
        max_replan_attempts=int(load_env_var(("TERRA_MAX_REPLAN_ATTEMPTS",)) or "2"),
        max_execution_seconds=float(load_env_var(("TERRA_MAX_EXECUTION_SECONDS",)) or "300.0"),
        max_context_tokens=int(load_env_var(("TERRA_MAX_CONTEXT_TOKENS",)) or "4096"),
        max_output_correction_retries=int(load_env_var(("TERRA_MAX_OUTPUT_CORRECTION_RETRIES",)) or "2"),
        enable_intermediate_cache=(load_env_var(("TERRA_ENABLE_INTERMEDIATE_CACHE",)) or "1").lower() in ("1", "true", "yes"),
    )
