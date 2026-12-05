# Phase 18.0 — Infrastructure & CI/CD Baseline Assessment

**Evidence:** Static inspection of `Dockerfile`, `cloudbuild.yaml`, `.github/workflows/ci.yml`, `deploy/staging_service.yaml`, `deploy/terraform/staging/*`

---

## 1. Local Toolchain Blockers (Honest Status)

- `docker`: **BLOCKED** (not installed on Windows host)
- `trivy`: **BLOCKED** (not installed on Windows host)
- `terraform`: **BLOCKED** (not installed on Windows host)
- `gcloud`: **BLOCKED** (not installed on Windows host)
- Cloud Spend Incurred: **$0.00 USD** (strict zero-spend boundary maintained).

## 2. Static Infrastructure & CI/CD Findings

1. **[HIGH] Broken GitHub Actions Workflow (`.github/workflows/ci.yml`):**
   Uses Python `3.11`/`3.12` (code targets `3.14` in `Dockerfile`/`cloudbuild.yaml`) and runs `pip install pydantic pytest pytest-asyncio` instead of installing hash-locked `requirements.lock` — missing `psycopg-binary`, `pgvector`, `cryptography`, `starlette`, `httpx`, `Pillow`, `requests`. Also duplicated in both `D:\Terra_ai\.github\workflows\ci.yml` and `D:\Terra_ai\terra-trace\.github\workflows\ci.yml`.
2. **[MEDIUM] Terraform Private Service Access & IAM Race (`deploy/terraform/staging/main.tf`):**
   - `google_sql_database_instance.staging_db` specifies private IP (`private_network`) without declaring `google_compute_global_address` + `google_service_networking_connection`, which `terraform apply` requires on a fresh project unless manually pre-provisioned.
   - `google_cloud_run_v2_service.api_service` mounts Secret Manager env vars without `depends_on = [google_project_iam_member.secret_accessor]`, creating an IAM propagation race on initial creation.
   - `database_version = "POSTGRES_15"` in Terraform vs local `PostgreSQL 18.6` (documented limitation pending Cloud SQL version availability).
3. **[MEDIUM] False Circuit-Breaker Health Telemetry & Hardcoded DB Version (`apps/staging_app.py`):**
   `/health/ready` hardcodes `"database": "postgresql-18.6"` and `/health/llm` hardcodes `"circuit_breaker": "CLOSED"`.
4. **[LOW] Cloud Build Trivy Severity Threshold (`cloudbuild.yaml`):**
   Stage C3 fails only on `--severity CRITICAL`, allowing `HIGH` vulnerabilities in container images unless tightened to `CRITICAL,HIGH`.
