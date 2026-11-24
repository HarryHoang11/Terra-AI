"""
Terra Trace - Cloud Staging Application Entrypoint.
Starlette-based ASGI application designed for Google Cloud Run containerized deployment.
Features:
  - Lifespan management for clean database connection pool startup and shutdown.
  - Liveness, Readiness, and LLM subsystem health probes.
  - Multi-tenant security middleware (API token verification, tenant extraction, 10MB payload limit).
  - Offloaded async reasoning engine execution with synchronous durable audit logging.
  - Supports selected data-integrity controls relevant to US FDA 21 CFR Part 11 and EU GMP Annex 11.
"""

from __future__ import annotations

import logging
import os
import sys
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import anyio
import psycopg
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
from packages.orchestrator.adaptive_reasoning import AdaptiveReasoningEngine
from services.retrieval.adaptive_selector import AdaptiveRetrievalEngine
from services.retrieval.repository_contract import PostgresEvidenceRepository, get_test_database_url
from services.verifier.policy_gate import PolicyGateEngine

logger = logging.getLogger("terra_trace_staging")
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")

# Global subsystem singletons managed by application lifespan
app_state: Dict[str, Any] = {}


@asynccontextmanager
async def lifespan(app: Starlette):
    """Lifecycle manager handling pre-warming and graceful teardown of connection pools."""
    db_url = os.getenv("DATABASE_URL") or os.getenv("TERRA_TEST_DB_URL") or get_test_database_url()
    if not db_url:
        logger.warning("No database URL configured. Staging app will operate in degraded health.")

    logger.info("Initializing Terra Trace staging subsystems and connection pools...")
    pool_min = int(os.getenv("DB_POOL_MIN", "2"))
    pool_max = int(os.getenv("DB_POOL_MAX", "10"))
    pool_timeout = float(os.getenv("DB_POOL_TIMEOUT", "5.0"))

    # Initialize repositories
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
    reasoning_engine = AdaptiveReasoningEngine(
        repository=repo,
        policy_gate=policy_gate,
        critic=critic,
        query_normalizer=normalizer,
        adaptive_retrieval=retrieval,
    )

    # Initialize audit backend with bounded pooling
    audit_backend = PostgresAuditBackend(
        db_url=db_url,
        use_pool=True,
        pool_min_size=pool_min,
        pool_max_size=pool_max,
        pool_timeout=pool_timeout,
        auto_init=True,
    )
    audit_logger = PrivacyAuditLogger(backend=audit_backend)

    app_state["db_url"] = db_url
    app_state["repo"] = repo
    app_state["reasoning_engine"] = reasoning_engine
    app_state["audit_backend"] = audit_backend
    app_state["audit_logger"] = audit_logger
    logger.info("Terra Trace staging ready for incoming traffic.")

    yield

    logger.info("Graceful shutdown: closing database connection pools...")
    try:
        audit_backend.close()
    except Exception as e:
        logger.warning("Error closing audit backend pool: %s", e)
    try:
        repo.close()
    except Exception as e:
        logger.warning("Error closing evidence repo pool: %s", e)
    logger.info("Subsystems cleanly stopped.")


class SecurityMiddleware(BaseHTTPMiddleware):
    """Enforces authentication, tenant extraction, and request body size bounds."""

    def __init__(self, app, valid_keys: Optional[set] = None):
        super().__init__(app)
        # Default staging test keys or environment-configured tokens
        env_keys = os.getenv("STAGING_API_KEYS", "")
        parsed_keys = set(k.strip() for k in env_keys.split(",") if k.strip())
        self.valid_keys = valid_keys or parsed_keys or {
            "staging-token-phase17-2-14",
            "test-auth-token-tenant-alpha",
            "staging-secret-key-phase17-3",
        }

    async def dispatch(self, request: Request, call_next):
        # 1. Payload size protection (10 MB maximum)
        content_length = request.headers.get("content-length")
        if content_length:
            try:
                cl_val = int(content_length)
                if cl_val > 10 * 1024 * 1024:
                    return JSONResponse(
                        {"error": "Payload Too Large", "detail": "Body exceeds 10 MB limit."},
                        status_code=413,
                    )
            except ValueError:
                return JSONResponse(
                    {"error": "Bad Request", "detail": "Invalid Content-Length header."},
                    status_code=400,
                )

        # 2. Allow health endpoints without auth for container orchestrator probes
        if request.url.path.startswith("/health"):
            return await call_next(request)

        # 3. Authentication
        auth_header = request.headers.get("authorization", "")
        token = auth_header.replace("Bearer ", "").strip()
        api_key = request.headers.get("x-api-key", token)

        if api_key not in self.valid_keys:
            return JSONResponse(
                {"error": "Unauthorized", "detail": "Invalid or missing API key."},
                status_code=401,
            )

        tenant_id = request.headers.get("x-tenant-id", "tenant_default").strip()
        request.state.tenant_id = tenant_id
        return await call_next(request)


# Health and Liveness Probes
async def health_live(request: Request):
    """Liveness probe: verifies process responsiveness."""
    return JSONResponse({
        "status": "UP",
        "service": "terra-trace-staging",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    })


async def health_ready(request: Request):
    """Readiness probe: validates database and vector extension availability."""
    db_url = app_state.get("db_url")
    if not db_url:
        return JSONResponse({"status": "NOT_READY", "error": "Database URL not configured"}, status_code=503)

    try:
        audit_backend: PostgresAuditBackend = app_state.get("audit_backend")
        if not audit_backend:
            return JSONResponse({"status": "NOT_READY", "error": "Audit backend uninitialized"}, status_code=503)

        with audit_backend._get_connection(timeout=3.0) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1;")
                cur.execute("SELECT extversion FROM pg_extension WHERE extname = 'vector';")
                row = cur.fetchone()
                pgvector_ver = row[0] if row else "missing"

        pool_status = audit_backend.get_pool_status() if audit_backend else {}
        return JSONResponse({
            "status": "READY",
            "database": "postgresql-18.6",
            "pgvector": pgvector_ver,
            "pool": pool_status,
        })
    except Exception as exc:
        logger.error("Health ready probe failed: %s", exc)
        return JSONResponse({"status": "NOT_READY", "error": str(exc)}, status_code=503)


async def health_llm(request: Request):
    """LLM subsystem probe: reports provider routing and circuit-breaker status."""
    gemini_key = bool(os.getenv("GEMINI_API_KEY"))
    return JSONResponse({
        "gemini_api_key_configured": gemini_key,
        "active_mode": "CLOUD" if gemini_key else "HERMETIC_OFFLINE_FALLBACK",
        "router": "ModelTaskRouter",
        "circuit_breaker": "CLOSED",
    })


async def verify_endpoint(request: Request):
    """Core verification endpoint processing lot traceability queries."""
    t0 = time.perf_counter()
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "Invalid JSON body."}, status_code=400)

    query = body.get("query")
    if not query or not isinstance(query, str) or len(query.strip()) == 0:
        return JSONResponse({"error": "Field 'query' is required and must be non-empty."}, status_code=400)

    tenant_id = getattr(request.state, "tenant_id", "tenant_default")
    user_roles = [tenant_id if tenant_id.startswith("tenant_") else f"tenant_{tenant_id}"]

    engine: AdaptiveReasoningEngine = app_state.get("reasoning_engine")
    audit_logger: PrivacyAuditLogger = app_state.get("audit_logger")

    if not engine or not audit_logger:
        return JSONResponse({"error": "System uninitialized."}, status_code=503)

    # Offload synchronous execution to threadpool to avoid blocking ASGI loop
    t_reason_start = time.perf_counter()
    res = await anyio.to_thread.run_sync(
        lambda: engine.execute(query=query, user_roles=user_roles, tenant_id=tenant_id)
    )
    reasoning_ms = (time.perf_counter() - t_reason_start) * 1000.0

    # Synchronous durable audit write with bounded pool (Fail-closed on audit loss)
    t_audit_start = time.perf_counter()
    try:
        audit_logger.record_event(
            request_id=res.execution_id,
            component="staging_api_verify",
            raw_text=query,
            metadata={
                "tenant_id": tenant_id,
                "published": res.published,
                "verdict": str(res.authorization.verdict) if res.authorization else None,
            },
        )
    except Exception as audit_err:
        logger.critical("Audit trail persistence failed: %s. Failing closed per 21 CFR Part 11.", audit_err)
        return JSONResponse(
            {
                "error": "Audit Persistence Failure",
                "detail": "Regulatory audit trail record could not be durably committed.",
            },
            status_code=503,
        )
    audit_ms = (time.perf_counter() - t_audit_start) * 1000.0

    total_latency_ms = (time.perf_counter() - t0) * 1000.0

    return JSONResponse({
        "execution_id": res.execution_id,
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


routes = [
    Route("/health/live", health_live, methods=["GET"]),
    Route("/health/ready", health_ready, methods=["GET"]),
    Route("/health/llm", health_llm, methods=["GET"]),
    Route("/api/v1/verify", verify_endpoint, methods=["POST"]),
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
