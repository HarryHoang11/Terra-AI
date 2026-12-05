# Terra Trace — Runtime Architecture

## 1. ASGI Lifecycle & Concurrency Model
- **Server:** Uvicorn ASGI (`--workers 2 --timeout-graceful-shutdown 30` in `Dockerfile`), listening on `${PORT:-8080}`.
- **Lifespan (`apps/staging_app.py:lifespan`):**
  1. Loads `RuntimeSettings` via `packages/config/settings.py`.
  2. Initializes `PostgresEvidenceRepository` (`PostgresConnectionPoolManager`, shared pool per DSN with `pgvector.psycopg.register_vector`).
  3. Initializes `PolicyGateEngine`, `CriticAgent`, `QueryNormalizer`, `AdaptiveRetrievalEngine`, `AdaptiveReasoningEngine`.
  4. Initializes `PostgresAuditBackend` (`ConnectionPool(min_size=DB_POOL_MIN, max_size=DB_POOL_MAX, timeout=DB_POOL_TIMEOUT)`) and `PrivacyAuditLogger`.
  5. Registers `graceful shutdown` handler closing audit pool and evidence pool.

## 2. Database Connection Budget
With `Dockerfile` configured for `2` Uvicorn workers and `DB_POOL_MAX=5` (in `deploy/terraform/staging/main.tf` and `deploy/staging_service.yaml`):
- Per worker: up to `5` connections (Evidence Pool) + `5` connections (Audit Pool) = `10` connections.
- Per container instance (`2` workers): max `20` connections.
- At `max_scale = 10` Cloud Run instances: max `200` connections vs Cloud SQL `db-custom-2-7680` default `max_connections = 500` (40% utilization headroom).

## 3. Sync-to-Async Offloading
`verify_endpoint` offloads synchronous reasoning and database operations using `anyio.to_thread.run_sync(...)` so blocking I/O does not stall the ASGI event loop.
