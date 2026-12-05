# Phase 19.4 — GCP Staging Deployment Preflight Checklist

**Status:** **NOT VERIFIED** (`gcloud` binary & GCP credentials unavailable locally; zero paid resources provisioned).  
**Cost Protection:** Strictly `$0.00 USD` spent; explicit project-owner approval mandatory prior to enabling billing/APIs or applying Terraform.

---

## Owner & SRE Execution Checklist (In Order)

### 1. Target Project, Remote State & APIs
- [ ] Assign staging `PROJECT_ID` (pass via `-var="project_id=..."`, never hardcode in VCS).
- [ ] Create dedicated versioned, encrypted GCS bucket (`<PROJECT_ID>-tfstate-staging`) for Terraform remote state and enable `backend "gcs"` in `deploy/terraform/staging/versions.tf`.
- [ ] Verify required GCP APIs are enabled:
  - `run.googleapis.com` (Cloud Run)
  - `sqladmin.googleapis.com` (Cloud SQL PostgreSQL)
  - `secretmanager.googleapis.com` (Secret Manager)
  - `vpcaccess.googleapis.com` (Serverless VPC Access)
  - `servicenetworking.googleapis.com` (Private Service Access peering)
  - `artifactregistry.googleapis.com` (Container Registry)
  - `cloudbuild.googleapis.com` (Cloud Build CI/CD)
  - `logging.googleapis.com` & `monitoring.googleapis.com`

### 2. Artifact Registry, Image Verification & Vulnerability Gate
- [ ] Create Docker Artifact Registry repo `terra-trace-repo` in `asia-southeast1`.
- [ ] Authorize and run `cloudbuild.yaml` (Stages A–E) or equivalent non-destructive build to compile image `asia-southeast1-docker.pkg.dev/<PROJECT_ID>/terra-trace-repo/terra-trace:<TAG>`.
- [ ] Verify Trivy scan exit `0` for `CRITICAL,HIGH`, confirm UID/GID `10001`, and retain `trivy-staging-report.json` + `sbom.spdx.json`.

### 3. VPC Networking, IAM & Least Privilege
- [ ] Confirm Private VPC Peering range & create Serverless VPC Access connector `terra-staging-vpc-conn` in `asia-southeast1` (or declare `google_vpc_access_connector` in Terraform before `apply`).
- [ ] Verify Cloud Run SA `terra-trace-staging-sa` holds ONLY `roles/secretmanager.secretAccessor`, `roles/cloudsql.client`, and `roles/logging.logWriter` (consider narrowing `secretAccessor` to individual secrets).
- [ ] Decide staging Cloud Run ingress/invoker posture (keep IAM-authenticated developer testers via `roles/run.invoker`, avoiding unauthenticated public `allUsers` during staging validation).

### 4. Secret Manager Population (Zero-Exposure Out-of-Band)
- [ ] After creating secret shells (`terra-trace-staging-db-url`, `terra-trace-gemini-api-key`, `terra-trace-staging-api-tokens`), add Version 1 payloads **before** Cloud Run deploys a revision:
  - `terra-trace-staging-db-url`: PostgreSQL private-IP DSN (`sslmode=require`, least-privilege app user after schema init).
  - `terra-trace-staging-api-tokens`: Comma-separated strong random Bearer/API keys (`STAGING_API_KEYS`); optionally configure `TENANT_KEY_BINDINGS` and `TERRA_STRUCTURED_LOGS=1`.
  - `terra-trace-gemini-api-key`: Authorized staging Gemini API key (`GEMINI_API_KEY`).
- [ ] Never echo, print, commit, or store secret payloads in terminal logs or Terraform `.tfvars`.

### 5. Cloud SQL Provisioning & Database Migration Procedure
- [ ] Confirm Cloud SQL Private IP (`ipv4_enabled=false`, `require_ssl=true`, `deletion_protection=true`, PITR enabled) and database `terra_trace_staging` creation.
- [ ] Using Cloud SQL Auth Proxy over authorized owner session (as `postgres` superuser on first bootstrap):
  1. Enable extension `CREATE EXTENSION IF NOT EXISTS vector;` in `terra_trace_staging`.
  2. Provision a non-superuser application DB role (`BYPASSRLS = false`) for runtime `DATABASE_URL` so PostgreSQL RLS policy `tenant_isolation_evidence` (`003_tenant_rls_policies.sql`) actively enforces tenant isolation at DB level.
  3. Apply ordered migrations via `SchemaMigrator(admin_dsn).migrate()` (`001_initial_schema.sql`, `002_hnsw_and_dedupe_indexes.sql`, `003_tenant_rls_policies.sql`) and confirm `verify_checksums() == (True, ...)`.

### 6. Billing Budget, Alert Thresholds & FinOps Guardrails
- [ ] Attach Cloud Billing Budget alert to `<PROJECT_ID>` (e.g., staging monthly cap USD threshold with 50% / 80% / 100% email/PubSub alerts).
- [ ] Verify Gemini API daily quota/RPM caps in Google AI / Cloud console to prevent runaway LLM spend.
- [ ] Confirm Cloud Run `max_instance_count = 10`, `min_instance_count = 1` (or `0` for non-demo night hours if cold start acceptable).

### 7. Rollback Procedure
- [ ] **Application Rollback (Zero-Downtime):** Route 100% Cloud Run traffic back to prior known-good revision (`gcloud run services update-traffic terra-trace-staging --region=asia-southeast1 --to-revisions=<PREVIOUS_REV>=100`).
- [ ] **Database Rollback:** Forward-only schema discipline recommended due to append-only audit ledger triggers (`trg_prevent_audit_log_modification`); for catastrophic data/schema recovery use Cloud SQL automated backup / PITR clone (`transaction_log_retention_days = 7`) or verified `restore_db.py` workflow into an isolated instance before DNS/secret cutover.
