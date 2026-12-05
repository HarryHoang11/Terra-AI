# Terra Trace — Operations & Deployment Runbook

> **Compliance Notice:** Supports selected data-integrity controls relevant to US FDA 21 CFR Part 11 and EU GMP Annex 11.

## 1. Environment Configuration (`packages/config/settings.py`)

All runtime settings are validated by `RuntimeSettings` (`extra="forbid"`).

| Environment Variable | Default | Production Requirement | Description |
| :--- | :--- | :--- | :--- |
| `ENVIRONMENT` / `TERRA_ENV` | `test` | `staging` or `production` | Controls fail-closed middleware and KMS checks |
| `DATABASE_URL` | `None` (falls back to `TERRA_TEST_DB_URL` in test) | **Required** via Secret Manager | Primary PostgreSQL 18 + pgvector DSN |
| `TERRA_AUDIT_DB_URL` | `DATABASE_URL` | Optional dedicated DSN | Audit ledger PostgreSQL connection string |
| `STAGING_API_KEYS` | `""` | **Required** non-empty CSV | Constant-time verified API keys; fails closed if unset in non-dev envs |
| `TENANT_KEY_BINDINGS` | `""` | Recommended JSON map | Optional `{"<api_key>": "<tenant_id>"}` strict key-to-tenant binding |
| `TERRA_ALLOW_DEV_TOKENS` | `false` | Forced `false` in `production`/`prod` | Explicitly gates fallback dev tokens outside dev/test |
| `DB_POOL_MIN` / `DB_POOL_MAX` | `2` / `10` (`5` in Cloud Run) | `2` / `5` per worker (`<= 20` per container) | Bounds PostgreSQL connections across `repo` + `audit_backend` pools |
| `DB_POOL_TIMEOUT` | `5.0` | `5.0` seconds | Pool acquire timeout before fail-closed 503 |
| `MAX_REQUEST_BYTES` | `10485760` (10 MB) | `<= 10 MB` | Enforced on both `Content-Length` header and streamed body |
| `LOG_LEVEL` / `TERRA_LOG_LEVEL` | `INFO` | `INFO` | Root logger severity |
| `TERRA_STRUCTURED_LOGS` | `0` | `1` in containers | Enables `StructuredJSONFormatter` with correlation IDs and secret scrubbing |
| `GEMINI_API_KEY` / `TERRA_GEMINI_API_KEY` | Unset | Optional via Secret Manager | Enables live Gemini REST routing; unset activates deterministic offline fallback |

## 2. Database Schema Migrations (`packages/db/migrator.py`)

Migrations live in `db/migrations/` and run inside advisory locks (`pg_advisory_lock`) with transactional DDL and SHA-256 tamper verification in `schema_migrations`:

1. `001_initial_schema.sql`: Core `evidence_records` (`vector(1536)`), `audit_log_entries`, and append-only triggers.
2. `002_hnsw_and_dedupe_indexes.sql`: Adds HNSW cosine vector index (`vector_cosine_ops`) and removes redundant legacy audit indexes.
3. `003_tenant_rls_policies.sql`: Enables PostgreSQL row-level security (`ENABLE ROW LEVEL SECURITY`) on `evidence_records` gated on `current_setting('app.current_tenant', true)`.

> **Important Container Note:** `Dockerfile` packages `apps/`, `packages/`, and `services/` (excluding `db/` via build context copy layout). Execute `SchemaMigrator` from a migration job or admin workstation before shifting staging/production container revisions onto a fresh database.

If an already-applied `.sql` file is modified on disk, `SchemaMigrator.migrate()` raises `MigrationError` ("Checksum drift detected") and aborts cleanly.

## 3. Container Runtime & Connection Budget

- Container entrypoint (`Dockerfile`): `uvicorn apps.staging_app:app --host 0.0.0.0 --port ${PORT} --workers 2 --timeout-graceful-shutdown 30`
- Runs as non-root `appuser:appgroup` (`UID=10001`, `GID=10001`).
- Note on workers vs connection budget: `--workers 2` runs two worker processes inside each Cloud Run container. With `DB_POOL_MAX=5` for both `repo` and `audit_backend`, each container uses at most `2 * 2 * 5 = 20` PostgreSQL connections; `deploy/terraform/staging/variables.tf` sets `max_scale=10` (`200` max connections across fleet against Cloud SQL `db-custom-2-7680` `500` max connections). `MetricsRegistry` counters are per-worker process unless exported externally.

## 4. Backup & Disaster Recovery (`scripts/backup_db.py`, `scripts/restore_db.py`)

Create an atomic `-Fc` custom archive with SHA-256 manifest:

```bash
python scripts/backup_db.py --database terra_ai_test --output-dir backups/
```

Verify archive integrity and TOC without writing to any database (dry-run):

```bash
python scripts/restore_db.py --archive backups/<archive>.dump
```

Restore into an isolated verification database (`--confirm-restore` required; production DB names `terra_ai`, `learnx_ai`, `postgres` are strictly blocked):

```bash
python scripts/restore_db.py --archive backups/<archive>.dump --target-db terra_ai_restore_test --confirm-restore
```

## 5. Health & Incident Triage

- **Degraded startup (`DATABASE_URL` unset):** Application boots and serves `/health/live` (`200`), while `/health/ready` fails closed with HTTP `503` and `/api/v1/verify` returns `503`. Configure `DATABASE_URL` and restart.
- **Audit persistence failure (`/api/v1/verify` HTTP `503`):** Indicates PostgreSQL audit backend write failure. Verify DB connectivity via `/health/ready`, free disk/connection slots, and inspect logs using `X-Correlation-ID`. Never bypass audit persistence.
- **LLM circuit breaker OPEN (`/health/llm` `circuit_breaker: OPEN`):** Upstream Gemini API exceeded error threshold. System continues operating via `HERMETIC_OFFLINE_FALLBACK` or fails closed on policy-required calls until cooldown resets.

## 6. Owner-Gated CI/CD & IaC Validation

No automated deployment triggers exist in `cloudbuild.yaml` or `deploy/terraform/staging/main.tf`. Provisioning requires explicit project owner authorization:

- **GitHub Actions (`.github/workflows/ci.yml`):** Compiles source, verifies `requirements.lock` via `pip_audit`, lints with `ruff`, runs `pytest -v`, and enforces `scripts/release_gate.py`.
- **Cloud Build (`cloudbuild.yaml`):** Validates baseline ancestry (`git merge-base`), runs `terraform fmt -check` / `init -backend=false` / `validate`, builds container, verifies UID/GID `10001`, scans with Trivy (`CRITICAL,HIGH` fail-closed), generates SPDX SBOM, and audits secrets/private IP invariants.
