# ADR-004: Binary PostgreSQL Driver & Hash-Locked Supply Chain

- **Status:** Accepted (Implemented in Phase 17.15, Verified in Phase 18)
- **Context:** Locking pure-Python `psycopg[pool]` omitted `psycopg-binary`, causing clean-room `ImportError: no pq wrapper available` on systems lacking `libpq` headers or libraries.
- **Decision:** Declare `psycopg[pool,binary]>=3.2.0` plus complete application runtime packages (`cryptography`, `pgvector`, `requests`, `Pillow`) in `requirements.in`, compile SHA-256 hashes in `requirements.lock`, enforce `--require-hashes` in `Dockerfile` and `cloudbuild.yaml`, and add `.dockerignore` to exclude `.bak*`, tests, and local artifacts.
- **Consequences:** Clean virtual environments and containers import `apps.staging_app` and connect via `psycopg_binary` with zero system `libpq` variance.
