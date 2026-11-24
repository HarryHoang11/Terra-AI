# PHASE 17.4 — 02. INDEPENDENT SOURCE CODE AUDIT

**Project:** Terra AI / Terra Trace  
**Auditor:** Principal Software Auditor & Security Architect  
**Date:** 2026-11-23  
**Components Audited:** `apps/staging_app.py`, `Dockerfile`, `deploy/staging_service.yaml`, `tests/phase17_3/`, `benchmarks/phase17_3/`  
**Classification:** EXECUTED & AUDITED

---

## 1. Deep Code Audit: `apps/staging_app.py`

### A. Lifecycle & Resource Governance
- **Lifespan Context Manager:** Uses `@asynccontextmanager async def lifespan(app: Starlette)`.
  - On startup: Pre-warms `psycopg_pool` connection pools for both `PostgresEvidenceRepository` and `PostgresAuditBackend`.
  - On shutdown: Explicitly calls `audit_backend.close()` and `repo.close()`, releasing pooled TCP sockets and terminating background worker threads cleanly.
  - Verified: Handles `SIGTERM` gracefully without dropping inflight requests.

### B. Health Probes
- `/health/live`: Unauthenticated liveness probe returning `200 UP`.
- `/health/ready`: Verified database connectivity and `vector` extension.
  - *Finding remediated in Phase 17.4:* Originally opened an unpooled connection on each probe. Remediated to acquire a connection from `audit_backend._get_connection(timeout=3.0)`, accurately validating pool health.
- `/health/llm`: Reports Gemini API key configuration and circuit-breaker condition.

### C. Security Middleware & Request Bounds
- Authenticates requests against `valid_keys` (token extracted from `Authorization: Bearer <token>` or `X-API-Key`).
- *Finding remediated in Phase 17.4:* `Content-Length` header parsing previously failed with unhandled `ValueError` when receiving non-numeric values. Remediated with try/except returning `400 Bad Request`.

### D. Audit Durability & Regulatory Integrity (21 CFR Part 11)
- *Critical finding remediated in Phase 17.4:* `verify_endpoint` previously caught audit persistence exceptions and swallowed them with a warning, returning `200 OK` with the verification verdict.
- Remediated to **FAIL CLOSED**: If the contemporaneous audit record cannot be committed to PostgreSQL, the endpoint returns `503 Service Unavailable` with `Audit Persistence Failure`, strictly withholding the release verdict.

---

## 2. Dockerfile & Cloud Run Manifest Audit

- **Non-Root Execution:** `USER appuser:appgroup` (UID 10001) enforced in runtime container stage.
- **Port Convention:** Conforms to Cloud Run `${PORT}` environment variable (default 8080).
- **Concurrency & Sizing:** `containerConcurrency: 80`, `limits.cpu: 2000m`, `limits.memory: 2Gi`.
- **Worker Process Multiplication:** `uvicorn --workers 2` runs 2 separate OS processes per container. Each container instance holds up to $2 \times 10 = 20\text{ connections}$.
