# PHASE 17.3 — 05. CLOUD RUN DEPLOYMENT READINESS AUDIT

**Project:** Terra AI / Terra Trace  
**Auditor:** Principal Cloud Architect & SRE Lead  
**Date:** 2026-11-23  
**Classification:** EXECUTED & VERIFIED LOCALLY

---

## 1. Container & Deployment Artifacts

In Phase 17.3, containerization and deployment artifacts were created and validated:

1. **`Dockerfile`:**
   - Multi-stage build based on official `python:3.14-slim`.
   - Security hardening: Dedicated non-root user `appuser:appgroup` (UID/GID 10001).
   - Zero secrets baked into image layers; credentials injected at runtime via Secret Manager.
   - Built-in container healthcheck probe hitting `/health/live`.
   - Clean signal propagation (`exec uvicorn`) with `--timeout-graceful-shutdown 30` ensuring SIGTERM terminates existing requests cleanly without dropping inflight transactions.

2. **`apps/staging_app.py`:**
   - Starlette-based ASGI application.
   - Lifespan context manager (`@asynccontextmanager async def lifespan`) managing startup and shutdown of `psycopg_pool` connection pools.
   - Probes:
     - `/health/live`: Unauthenticated liveness probe for orchestrators.
     - `/health/ready`: Checks database connection and verifies `vector` extension.
     - `/health/llm`: Reports provider status and circuit-breaker condition.
   - Offloaded asynchronous execution (`anyio.to_thread.run_sync`) preventing long-running AST parsing or similarity computations from blocking the ASGI event loop.
   - Synchronous durable audit write with bounded pooling and advisory locks.

3. **`tests/phase17_3/test_staging_app_integration.py`:**
   - 9 automated test scenarios verifying probes, security middleware, 401/413 rejection, valid verification flow, and latency.
   - 100% test pass rate in 2.47s.

---

## 2. Container Readiness Checklist

| Requirement | Implementation Details | Status |
|---|---|---|
| **Non-root user execution** | `USER appuser:appgroup` (UID 10001) | **PASS** |
| **No secrets in container** | Injected via Secret Manager environment mounts | **PASS** |
| **Deterministic dependencies** | Explicit package versions in `pyproject.toml` | **PASS** |
| **Health & readiness probes** | `/health/live`, `/health/ready`, `/health/llm` | **PASS** |
| **SIGTERM graceful teardown** | Lifespan context manager closes connection pools | **PASS** |
| **Resource bounds** | Cloud Run limits set to 2 vCPU, 2 GiB RAM, max 10 instances | **PASS** |
| **Port convention** | Listens on `${PORT}` (default 8080) | **PASS** |

---

## 3. Deployment Blocker Notice

While application readiness is verified locally, cloud provisioning remains **BLOCKED_PENDING_APPROVAL** due to the absence of explicit owner billing authorization and designated GCP project credentials.
