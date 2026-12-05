# Phase 18.7 / 18.10 — Infrastructure & CI/CD Readiness Report

**Cloud Cost Incurred:** `$0.00 USD` (strict no-apply / no-provision policy observed)  
**Compliance Alignment:** *Supports selected data-integrity controls relevant to US FDA 21 CFR Part 11 and EU GMP Annex 11.*

---

## 1. Infrastructure & CI/CD Hardening Completed

1. **Terraform Staging Graph & Private Networking Fixes (`deploy/terraform/staging/main.tf`):**
   - Declared `data "google_compute_network" "default"`, `google_compute_global_address.private_ip_alloc`, and `google_service_networking_connection.private_vpc_connection`, with `depends_on` on `google_sql_database_instance.staging_db` so Private IP VPC peering succeeds cleanly on fresh GCP projects.
   - Added explicit `depends_on` for IAM roles (`secret_accessor`, `cloudsql_client`, `log_writer`) and `google_sql_database.terra_db` on `google_cloud_run_v2_service.api_service`, eliminating IAM Secret Manager race conditions on first deployment.
   - Verified private SQL enforcement (`ipv4_enabled = false`, `require_ssl = true`, `deletion_protection = true`, PITR `7` days / `14` retained backups) and Secret Manager environment refs (`DATABASE_URL`, `GEMINI_API_KEY`, `STAGING_API_KEYS`).
2. **Cloud Build Pipeline Hardening (`cloudbuild.yaml` at root & `terra-trace/`):**
   - Tightened Trivy image vulnerability gate (Stage C3) from `CRITICAL` to `CRITICAL,HIGH` (`--exit-code 1`).
   - Enforced hash-pinned dependencies (`pip install --require-hashes -r requirements.lock`) and `pip_audit` in Stage A3.
   - Verified zero automated deployment triggers (`images:` omitted, `next_gate: EXPLICIT_PROJECT_OWNER_AUTHORIZATION_REQUIRED`).
3. **GitHub Actions Workflow Alignment (`.github/workflows/ci.yml` at root & `terra-trace/`):**
   - Upgraded matrix to Python `3.14` (matching `Dockerfile` & `pyproject.toml`), replaced partial `pip install` with `--require-hashes -r terra-trace/requirements.lock`, added `pip_audit` + `ruff check`, and synchronized root & subdirectory workflow files.

---

## 2. Verification Status

| Check | Exact Command | Status | Notes / Evidence |
|---|---|---|---|
| Cloud Build YAML & Terraform Static Security/Config Audit | Code & regex secret audit (`evidence/final_git_audit.txt`) | **PASS** | Zero embedded passwords/keys; private IP & Secret Manager wired |
| `terraform fmt -check`, `init -backend=false`, `validate` | `cloudbuild.yaml` Stages B1–B3 | **BLOCKED** | `terraform` binary not installed on Windows host (`evidence/phase18_10_cli_checks.txt`) |
| `gcloud` CLI / Cloud Build Trigger / Live GCP State | Non-destructive cloud commands | **BLOCKED** | `gcloud` absent locally; strict `$0.00` zero-spend boundary active |
| GitHub Actions Workflow Execution (`ubuntu-latest`, `windows-latest`) | `.github/workflows/ci.yml` | **NOT RUN Locally** | Configured cleanly; executes on push/PR to `main`/`master` |

- **Remaining Limitations:**
  - `deploy/terraform/staging/main.tf` specifies `database_version = "POSTGRES_15"` while local validation ran against `PostgreSQL 18.6` (compatibility difference accepted as temporary Cloud SQL managed availability constraint).
  - Pre-provisioned Serverless VPC Access connector (`terra-staging-vpc-conn`) referenced in `vpc_access` must exist or be provisioned in the target project prior to `terraform apply`.
