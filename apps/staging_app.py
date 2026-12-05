"""
Terra Trace - Cloud Staging & Production ASGI Application Entrypoint.
Starlette-based ASGI application designed for Google Cloud Run containerized deployment.
Features:
  - Lifespan management for clean database connection pool startup and shutdown.
  - Liveness, Readiness (real DB version probe), LLM circuit-breaker, and authenticated Metrics probes.
  - Multi-tenant security middleware (constant-time API token verification, fail-closed prod auth,
    tenant format & binding validation, 10MB header + streaming payload limit, correlation IDs).
  - Offloaded async reasoning engine execution with synchronous durable audit logging.
  - Supports selected data-integrity controls relevant to US FDA 21 CFR Part 11 and EU GMP Annex 11.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime, timezone
import hmac
import json
import logging
import os
import re
import sys
import time
from typing import Any, Dict, Optional, Set
import uuid

import anyio
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from packages.agents.critic import CriticAgent
from packages.agents.query_normalizer import QueryNormalizer
from packages.audit.privacy_logger import PrivacyAuditLogger
from packages.audit.storage_backend import PostgresAuditBackend
from packages.config.settings import (
    RuntimeSettings,
    get_settings,
    sanitize_error_message,
)
from packages.observability import (
    clear_correlation_id,
    configure_structured_logging,
    get_correlation_id,
    metrics_registry,
    set_correlation_id,
)
from packages.orchestrator.adaptive_reasoning import AdaptiveReasoningEngine
from packages.orchestrator.reasoning_engine import DeepSeekReasoningEngine
from packages.orchestrator.tools import create_default_tool_registry
from packages.providers.ollama import CentralModelManager, OllamaProvider
from services.retrieval.adaptive_selector import AdaptiveRetrievalEngine
from services.retrieval.repository_contract import PostgresEvidenceRepository
from services.verifier.policy_gate import PolicyGateEngine

logger = logging.getLogger("terra_trace_staging")
_runtime_settings = get_settings()
if _runtime_settings.structured_logs:
    configure_structured_logging(
        level=_runtime_settings.log_level,
        service="terra-trace-staging",
        environment=_runtime_settings.environment,
    )
else:
    logging.basicConfig(
        level=getattr(logging, _runtime_settings.log_level, logging.INFO),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

TENANT_ID_PATTERN = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")

_DEV_FALLBACK_KEYS: Set[str] = {
    "staging-token-phase17-2-14",
    "test-auth-token-tenant-alpha",
    "staging-secret-key-phase17-3",
}

# Global subsystem singletons managed by application lifespan
app_state: Dict[str, Any] = {}


@asynccontextmanager
async def lifespan(app: Starlette):
    """Lifecycle manager handling pre-warming and graceful teardown of connection pools."""
    settings: RuntimeSettings = get_settings()
    db_url = settings.database_url
    app_state["settings"] = settings
    app_state["db_url"] = db_url

    if not db_url:
        logger.warning("No database URL configured. Staging app running in degraded mode (/health/ready=503).")
        yield
        app_state.clear()
        return

    logger.info("Initializing Terra Trace staging subsystems and connection pools...")
    pool_min = settings.db_pool_min
    pool_max = settings.db_pool_max
    pool_timeout = settings.db_pool_timeout

    repo = PostgresEvidenceRepository(
        db_url=db_url,
        pool_min_size=pool_min,
        pool_max_size=pool_max,
        pool_timeout=pool_timeout,
    )
    policy_gate = PolicyGateEngine()
    critic = CriticAgent()
    normalizer = QueryNormalizer()
    retrieval = AdaptiveRetrievalEngine(repository=repo)
    from packages.providers.llm import CircuitBreaker

    llm_provider = CentralModelManager.get_provider(
        force_refresh=True,
        circuit_breaker=CircuitBreaker(emit_metrics=True),
    )
    reasoning_engine = AdaptiveReasoningEngine(
        repository=repo,
        policy_gate=policy_gate,
        critic=critic,
        query_normalizer=normalizer,
        adaptive_retrieval=retrieval,
        llm_provider=llm_provider,
    )

    audit_backend = PostgresAuditBackend(
        db_url=settings.audit_database_url or db_url,
        use_pool=True,
        pool_min_size=pool_min,
        pool_max_size=pool_max,
        pool_timeout=pool_timeout,
        auto_init=True,
    )
    audit_logger = PrivacyAuditLogger(backend=audit_backend)

    app_state["repo"] = repo
    app_state["reasoning_engine"] = reasoning_engine
    app_state["deepseek_engine"] = DeepSeekReasoningEngine(
        llm_provider=llm_provider,
        tool_registry=create_default_tool_registry(evidence_repository=repo, policy_gate=policy_gate),
        policy_gate=policy_gate,
    )
    app_state["audit_backend"] = audit_backend
    app_state["audit_logger"] = audit_logger
    app_state["llm_provider"] = llm_provider
    app_state["llm_circuit_breaker"] = getattr(llm_provider, "circuit_breaker", CircuitBreaker(emit_metrics=True))
    metrics_registry.set_gauge("llm_circuit_breaker_state", "CLOSED")
    metrics_registry.set_gauge("app_ready", True)
    logger.info("Terra Trace staging ready for incoming traffic (env=%s).", settings.environment)

    yield

    metrics_registry.set_gauge("app_ready", False)
    logger.info("Graceful shutdown: closing database connection pools...")
    try:
        audit_backend.close()
    except Exception as e:
        logger.warning("Error closing audit backend pool: %s", sanitize_error_message(e))
    try:
        repo.close()
    except Exception as e:
        logger.warning("Error closing evidence repo pool: %s", sanitize_error_message(e))
    logger.info("Subsystems cleanly stopped.")


def _load_tenant_key_bindings() -> Dict[str, str]:
    raw = os.getenv("TENANT_KEY_BINDINGS", "").strip()
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            return {str(k): str(v) for k, v in parsed.items()}
    except ValueError:
        logger.warning("Invalid JSON in TENANT_KEY_BINDINGS; ignoring optional bindings.")
    return {}


class SecurityMiddleware(BaseHTTPMiddleware):
    """Enforces correlation IDs, constant-time API auth, tenant validation, and 10MB payload bounds."""

    def __init__(
        self,
        app,
        valid_keys: Optional[Set[str]] = None,
        max_request_bytes: Optional[int] = None,
    ):
        super().__init__(app)
        settings = get_settings()
        self.max_request_bytes = max_request_bytes or settings.max_request_bytes
        self.key_tenant_bindings = _load_tenant_key_bindings()

        if valid_keys is not None:
            self.valid_keys = set(valid_keys)
        elif settings.staging_api_keys:
            self.valid_keys = set(settings.staging_api_keys)
        elif settings.is_non_prod_dev or settings.allow_dev_fallback_keys:
            self.valid_keys = set(_DEV_FALLBACK_KEYS)
        else:
            # Production / staging without explicit STAGING_API_KEYS fails closed.
            logger.critical(
                "SecurityMiddleware: No STAGING_API_KEYS configured in environment '%s'. Failing closed.",
                settings.environment,
            )
            self.valid_keys = set()

    def _authenticate(self, candidate: str) -> bool:
        if not candidate or not self.valid_keys:
            return False
        matched = False
        for key in self.valid_keys:
            if hmac.compare_digest(candidate.encode("utf-8"), key.encode("utf-8")):
                matched = True
        return matched

    async def dispatch(self, request: Request, call_next):
        corr_id = (
            request.headers.get("x-correlation-id")
            or request.headers.get("x-request-id")
            or f"cor_{uuid.uuid4().hex[:12]}"
        ).strip()[:64]
        token_ctx = set_correlation_id(corr_id)
        request.state.correlation_id = corr_id

        try:
            # 1. Payload size protection via Content-Length header
            content_length = request.headers.get("content-length")
            if content_length is not None:
                try:
                    cl_val = int(content_length)
                except ValueError:
                    resp = JSONResponse(
                        {"error": "Bad Request", "detail": "Invalid Content-Length header."},
                        status_code=400,
                    )
                    resp.headers["X-Correlation-ID"] = corr_id
                    return resp
                if cl_val < 0 or cl_val > self.max_request_bytes:
                    resp = JSONResponse(
                        {"error": "Payload Too Large", "detail": "Body exceeds 10 MB limit."},
                        status_code=413,
                    )
                    resp.headers["X-Correlation-ID"] = corr_id
                    return resp

            # 2. Allow health endpoints without auth for container orchestrator probes
            if request.url.path.startswith("/health"):
                response = await call_next(request)
                response.headers["X-Correlation-ID"] = corr_id
                return response

            # 3. Constant-time API key authentication
            auth_header = request.headers.get("authorization", "").strip()
            bearer_token = auth_header[7:].strip() if auth_header.lower().startswith("bearer ") else ""
            api_key = request.headers.get("x-api-key", bearer_token).strip()

            if not self._authenticate(api_key):
                metrics_registry.increment("auth_failures_total")
                resp = JSONResponse(
                    {"error": "Unauthorized", "detail": "Invalid or missing API key."},
                    status_code=401,
                )
                resp.headers["X-Correlation-ID"] = corr_id
                return resp

            # 4. Streaming payload bound protection (prevents chunked transfer bypass)
            if request.method in ("POST", "PUT", "PATCH"):
                raw_body = await request.body()
                if len(raw_body) > self.max_request_bytes:
                    resp = JSONResponse(
                        {"error": "Payload Too Large", "detail": "Body exceeds 10 MB limit."},
                        status_code=413,
                    )
                    resp.headers["X-Correlation-ID"] = corr_id
                    return resp

            # 5. Tenant validation and optional key-to-tenant binding enforcement
            tenant_id = request.headers.get("x-tenant-id", "tenant_default").strip()
            if not TENANT_ID_PATTERN.match(tenant_id):
                resp = JSONResponse(
                    {"error": "Bad Request", "detail": "Invalid X-Tenant-ID header format."},
                    status_code=400,
                )
                resp.headers["X-Correlation-ID"] = corr_id
                return resp

            bound_tenant = self.key_tenant_bindings.get(api_key)
            if bound_tenant and bound_tenant != tenant_id:
                metrics_registry.increment("tenant_binding_violations_total")
                resp = JSONResponse(
                    {"error": "Forbidden", "detail": "API key is not authorized for the requested tenant."},
                    status_code=403,
                )
                resp.headers["X-Correlation-ID"] = corr_id
                return resp

            request.state.tenant_id = tenant_id
            response = await call_next(request)
            response.headers["X-Correlation-ID"] = corr_id
            return response
        finally:
            clear_correlation_id(token_ctx)


# Health, Readiness, and Metrics Probes
async def health_live(request: Request):
    """Liveness probe: verifies process responsiveness without exposing internals."""
    return JSONResponse({
        "status": "UP",
        "service": "terra-trace-staging",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    })


async def health_ready(request: Request):
    """Readiness probe: validates live database connectivity and pgvector extension."""
    db_url = app_state.get("db_url")
    if not db_url:
        return JSONResponse({"status": "NOT_READY", "error": "Database URL not configured."}, status_code=503)

    try:
        audit_backend: Optional[PostgresAuditBackend] = app_state.get("audit_backend")
        if not audit_backend:
            return JSONResponse({"status": "NOT_READY", "error": "Audit backend uninitialized."}, status_code=503)

        with audit_backend._get_connection(timeout=3.0) as conn:
            with conn.cursor() as cur:
                cur.execute("SHOW server_version;")
                ver_row = cur.fetchone()
                raw_ver = str(ver_row[0]).split()[0] if ver_row and ver_row[0] else "unknown"
                cur.execute("SELECT extversion FROM pg_extension WHERE extname = 'vector';")
                ext_row = cur.fetchone()
                pgvector_ver = ext_row[0] if ext_row else "missing"

        pool_status = audit_backend.get_pool_status()
        return JSONResponse({
            "status": "READY",
            "database": f"postgresql-{raw_ver}",
            "pgvector": pgvector_ver,
            "pool": pool_status,
        })
    except Exception as exc:
        logger.error("Health ready probe failed: %s", sanitize_error_message(exc))
        metrics_registry.increment("health_ready_failures_total")
        settings: Optional[RuntimeSettings] = app_state.get("settings")
        detail = (
            f"Database readiness probe failed: {sanitize_error_message(exc)}"
            if (settings is not None and settings.is_non_prod_dev)
            else "Database readiness probe failed."
        )
        return JSONResponse({"status": "NOT_READY", "error": detail}, status_code=503)


async def health_llm(request: Request):
    """LLM subsystem probe: reports real local Ollama DeepSeek status and circuit-breaker state."""
    settings: RuntimeSettings = app_state.get("settings") or get_settings()
    provider = app_state.get("llm_provider") or CentralModelManager.get_provider()
    cb = app_state.get("llm_circuit_breaker") or getattr(provider, "circuit_breaker", None)
    breaker_state = (
        cb.state.value.upper()
        if cb is not None
        else metrics_registry.snapshot().get("gauges", {}).get("llm_circuit_breaker_state", "CLOSED")
    )
    ollama_reachable = False
    model_available = False
    if isinstance(provider, OllamaProvider):
        report = await provider.health_checker.acheck_health()
        ollama_reachable = report.reachable
        model_available = provider.default_model in report.local_models
    return JSONResponse({
        "provider_id": getattr(provider, "provider_id", "ollama"),
        "model_id": getattr(provider, "default_model", settings.ollama_model),
        "local_only": settings.local_only_llm,
        "ollama_reachable": ollama_reachable,
        "model_available": model_available,
        "num_ctx": getattr(provider, "num_ctx", settings.ollama_num_ctx),
        "active_mode": "LOCAL_OLLAMA" if (ollama_reachable and model_available) else "HERMETIC_OFFLINE_FALLBACK",
        "router": "ModelTaskRouter",
        "circuit_breaker": breaker_state,
    })


async def metrics_endpoint(request: Request):
    """Authenticated operational metrics endpoint."""
    snap = metrics_registry.snapshot()
    audit_backend: Optional[PostgresAuditBackend] = app_state.get("audit_backend")
    repo: Optional[PostgresEvidenceRepository] = app_state.get("repo")
    return JSONResponse({
        "service": "terra-trace-staging",
        "metrics": snap,
        "audit_pool": audit_backend.get_pool_status() if audit_backend else None,
        "evidence_pool": repo.get_pool_status() if repo else None,
    })


async def verify_endpoint(request: Request):
    """Core verification endpoint processing lot traceability queries."""
    t0 = time.perf_counter()
    metrics_registry.increment("verify_requests_total")

    try:
        body = await request.json()
    except (ValueError, TypeError):
        metrics_registry.increment("verify_bad_requests_total")
        return JSONResponse({"error": "Invalid JSON body."}, status_code=400)

    if not isinstance(body, dict):
        metrics_registry.increment("verify_bad_requests_total")
        return JSONResponse({"error": "Request body must be a JSON object."}, status_code=400)

    query = body.get("query")
    if not query or not isinstance(query, str) or len(query.strip()) == 0:
        metrics_registry.increment("verify_bad_requests_total")
        return JSONResponse({"error": "Field 'query' is required and must be non-empty."}, status_code=400)

    tenant_id = getattr(request.state, "tenant_id", "tenant_default")
    user_roles = [tenant_id if tenant_id.startswith("tenant_") else f"tenant_{tenant_id}"]

    engine: Optional[AdaptiveReasoningEngine] = app_state.get("reasoning_engine")
    audit_logger: Optional[PrivacyAuditLogger] = app_state.get("audit_logger")

    if not engine or not audit_logger:
        return JSONResponse({"error": "System uninitialized."}, status_code=503)

    t_reason_start = time.perf_counter()
    try:
        res = await anyio.to_thread.run_sync(
            lambda: engine.execute(query=query, user_roles=user_roles, tenant_id=tenant_id)
        )
    except Exception as exec_err:
        metrics_registry.increment("verify_execution_errors_total")
        logger.error("AdaptiveReasoning execution failed: %s", sanitize_error_message(exec_err))
        return JSONResponse(
            {
                "error": "Verification Execution Error",
                "detail": "An internal error occurred while processing the verification request.",
                "correlation_id": get_correlation_id(),
            },
            status_code=500,
        )
    reasoning_ms = (time.perf_counter() - t_reason_start) * 1000.0
    metrics_registry.observe_latency("verify_reasoning_ms", reasoning_ms)

    # Synchronous durable audit write with bounded pool (Fail-closed on audit loss)
    t_audit_start = time.perf_counter()
    try:
        audit_logger.record_event(
            request_id=res.execution_id,
            component="staging_api_verify",
            raw_text=query,
            metadata={
                "tenant_id": tenant_id,
                "correlation_id": get_correlation_id(),
                "published": res.published,
                "verdict": str(res.authorization.verdict) if res.authorization else None,
            },
        )
    except Exception as audit_err:
        metrics_registry.increment("audit_persistence_failures_total")
        logger.critical(
            "Audit trail persistence failed: %s. Failing closed per 21 CFR Part 11.",
            sanitize_error_message(audit_err),
        )
        return JSONResponse(
            {
                "error": "Audit Persistence Failure",
                "detail": "Regulatory audit trail record could not be durably committed.",
                "correlation_id": get_correlation_id(),
            },
            status_code=503,
        )
    audit_ms = (time.perf_counter() - t_audit_start) * 1000.0
    metrics_registry.observe_latency("verify_audit_ms", audit_ms)

    total_latency_ms = (time.perf_counter() - t0) * 1000.0
    metrics_registry.observe_latency("verify_total_ms", total_latency_ms)

    return JSONResponse({
        "execution_id": res.execution_id,
        "correlation_id": get_correlation_id(),
        "query": query,
        "published": res.published,
        "verdict": res.authorization.verdict.value if res.authorization else "UNKNOWN",
        "reasons": res.authorization.reasons if res.authorization else [],
        "confidence_score": res.candidate_answer.confidence_score,
        "calibrated_confidence": res.candidate_answer.calibrated_confidence,
        "epistemic_status": res.candidate_answer.epistemic_status.value,
        "match_status": res.candidate_answer.match_status.value,
        "evidence_gathered_count": len(res.evidence_gathered),
        "reasoning_ms": round(reasoning_ms, 2),
        "audit_ms": round(audit_ms, 2),
        "total_latency_ms": round(total_latency_ms, 2),
    })


async def reason_endpoint(request: Request):
    """Phase 19.11 structured reasoning & verification endpoint using local DeepSeek engine."""
    t0 = time.perf_counter()
    metrics_registry.increment("reason_requests_total")

    try:
        body = await request.json()
    except (ValueError, TypeError):
        return JSONResponse({"error": "Invalid JSON body."}, status_code=400)

    if not isinstance(body, dict):
        return JSONResponse({"error": "Request body must be a JSON object."}, status_code=400)

    query = body.get("query")
    if not query or not isinstance(query, str) or not query.strip():
        return JSONResponse({"error": "Field 'query' is required and must be non-empty."}, status_code=400)

    tenant_id = getattr(request.state, "tenant_id", "tenant_default")
    user_roles = [tenant_id if tenant_id.startswith("tenant_") else f"tenant_{tenant_id}"]
    audit_logger: Optional[PrivacyAuditLogger] = app_state.get("audit_logger")
    if not audit_logger:
        return JSONResponse({"error": "System uninitialized."}, status_code=503)

    ds_engine: Optional[DeepSeekReasoningEngine] = app_state.get("deepseek_engine")
    if ds_engine is None:
        policy_gate = PolicyGateEngine()
        repo = app_state.get("repo")
        ds_engine = DeepSeekReasoningEngine(
            llm_provider=app_state.get("llm_provider") or CentralModelManager.get_provider(),
            tool_registry=create_default_tool_registry(evidence_repository=repo, policy_gate=policy_gate),
            policy_gate=policy_gate,
        )

    use_llm = bool(body.get("use_llm", True))
    expect_json = bool(body.get("expect_json", False))
    explicit_language = body.get("language")

    try:
        res = await anyio.to_thread.run_sync(
            lambda: ds_engine.solve(
                query=query,
                metadata=body.get("metadata") if isinstance(body.get("metadata"), dict) else {},
                tenant_id=tenant_id,
                user_roles=user_roles,
                explicit_language=explicit_language,
                use_llm=use_llm,
                expect_json=expect_json,
                require_evidence=body.get("require_evidence"),
            )
        )
    except Exception as exc:
        metrics_registry.increment("reason_execution_errors_total")
        logger.error("DeepSeekReasoningEngine.solve failed: %s", sanitize_error_message(exc))
        return JSONResponse(
            {
                "error": "Reasoning Execution Error",
                "detail": "An internal error occurred while processing the reasoning request.",
                "correlation_id": get_correlation_id(),
            },
            status_code=500,
        )

    try:
        audit_logger.record_event(
            request_id=res.execution_id,
            component="staging_api_reason",
            raw_text=query,
            metadata={
                "tenant_id": tenant_id,
                "correlation_id": get_correlation_id(),
                "verification_state": res.verification_state.value,
                "can_publish": res.can_publish,
                "policy_verdict": res.policy_verdict,
            },
        )
    except Exception as audit_err:
        metrics_registry.increment("audit_persistence_failures_total")
        logger.critical("Audit trail persistence failed on /api/v1/reason: %s", sanitize_error_message(audit_err))
        return JSONResponse(
            {
                "error": "Audit Persistence Failure",
                "detail": "Regulatory audit trail record could not be durably committed.",
                "correlation_id": get_correlation_id(),
            },
            status_code=503,
        )

    total_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return JSONResponse({
        "execution_id": res.execution_id,
        "correlation_id": get_correlation_id(),
        "status": res.status,
        "language": res.language,
        "verification_state": res.verification_state.value,
        "can_publish": res.can_publish,
        "policy_verdict": res.policy_verdict,
        "answer_text": res.final_output_text,
        "structured_json": res.structured_json,
        "sections": res.sections.model_dump(),
        "audit_artifact": res.audit_artifact.model_dump(),
        "plan_task_id": res.plan.task_id,
        "plan_complexity": res.plan.complexity.value,
        "telemetry": {
            "llm_calls": res.llm_calls,
            "tool_calls": res.tool_calls,
            "cache_hits": res.cache_hits,
            "queue_wait_ms": res.queue_wait_ms,
            "inference_ms": res.inference_ms,
            "total_latency_ms": total_ms,
            "cost_usd": res.cost_usd,
        },
    })


routes = [
    Route("/health/live", health_live, methods=["GET"]),
    Route("/health/ready", health_ready, methods=["GET"]),
    Route("/health/llm", health_llm, methods=["GET"]),
    Route("/metrics", metrics_endpoint, methods=["GET"]),
    Route("/api/v1/verify", verify_endpoint, methods=["POST"]),
    Route("/api/v1/reason", reason_endpoint, methods=["POST"]),
]

app = Starlette(
    routes=routes,
    middleware=[Middleware(SecurityMiddleware)],
    lifespan=lifespan,
)

if __name__ == "__main__":
    import argparse
    import uvicorn

    parser = argparse.ArgumentParser(description="Terra Trace Staging Server")
    parser.add_argument("--port", type=int, default=8001)
    parser.add_argument("--host", type=str, default="127.0.0.1")
    args = parser.parse_args()
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")
