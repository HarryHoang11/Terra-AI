# Phase 19.7 — Recommended Next Steps & Authorization Workflow

**Current State:** Phase 19.0–19.5 pre-flight checks are complete (`$0.00 USD` spent; zero cloud changes made; `1,126/1,126` local tests & database DR verified). Work is **STOPPED** at the Phase 19 external gate awaiting project-owner decisions.

---

## Exact Sequence Upon Project-Owner Authorization

1. **Owner Git Review & Commit Authorization (Step 1 — Free):**
   - Review `git status` and Phase 18/19 diffs (including hardened root & subdir `.github/workflows/ci.yml`).
   - Authorize committing and pushing `main` to `origin` (`https://github.com/HarryHoang11/Terra-AI.git`).

2. **External GitHub Actions Verification (Step 2 — Free / Runner Quota):**
   - Observe `.github/workflows/ci.yml` execute on `ubuntu-latest` (with live `pgvector/pgvector:pg18`, `SchemaMigrator`, `ruff`, advisory `mypy`/`bandit`, `pip_audit`, `1,126` pytest cases, and `release_gate.py`) and `windows-latest` offline smoke tests.
   - Address any advisory `mypy`/`bandit` findings surfaced from the live runner log before tightening them to blocking.

3. **Non-Destructive Cloud Build Verification (`cloudbuild.yaml` — Step 3):**
   - With owner GCP project selection, execute `cloudbuild.yaml` (no deploy trigger active) to produce real execution proof for:
     - `terraform fmt -check`, `terraform init -backend=false`, `terraform validate` (`Stage B`).
     - `docker build`, non-root `UID 10001` verify, optional `--read-only --tmpfs /tmp` boot probe, `trivy --severity CRITICAL,HIGH`, and SPDX SBOM (`Stage C`).

4. **Owner Staging Infrastructure & Database Bootstrap (Step 4 — Requires Billing & `apply` Approval):**
   - Complete `05_gcp_staging_preflight.md` checklist: enable APIs, configure GCS Terraform state bucket, provision/declare `terra-staging-vpc-conn`, set billing budget alerts.
   - Review explicit `terraform plan`, authorize `terraform apply`, populate Secret Manager versions (`terra-trace-staging-db-url`, `terra-trace-gemini-api-key`, `terra-trace-staging-api-tokens`), enable `pgvector` and run `SchemaMigrator` against Cloud SQL `terra_trace_staging`.

5. **Staging End-to-End Smoke & OCR Promotion (Step 5):**
   - Verify live Cloud Run `/health/live`, `/health/ready`, `/health/llm`, authenticated `/metrics`, and `/api/v1/verify`.
   - Execute controlled authorized Gemini smoke validation and capture/evaluate the `20` physical packaging images (`scripts/evaluate_ocr.py`) to close Stage 6 (`[NO_IMAGES]` -> `BENCHMARK_PASSED`).

---

**Exact Immediate Next Action for the Owner:**  
Authorize committing the Phase 18–19 changes cleanly on `main` and running `.github/workflows/ci.yml` + `cloudbuild.yaml` (non-deploy verification stages A–E), **OR** advise which GCP target `PROJECT_ID` / Docker/Terraform environment you want validated next.
