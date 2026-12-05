# Phase 17.8 — Secret Manager Architecture & Access Control

## 1. Secret Declarations in Terraform
Terraform declares secret pointers without embedding values in code:
- `terra-trace-staging-db-url`
- `terra-trace-gemini-api-key`
- `terra-trace-staging-api-tokens`

Values are populated out-of-band by the project owner via Google Cloud Console or `gcloud secrets versions add`.

---

## 2. IAM Least-Privilege Role Separation
- **Runtime Service Account (`terra-trace-staging-sa`):**
  - Granted `roles/secretmanager.secretAccessor` on required secrets.
  - Granted `roles/cloudsql.client` to connect to Cloud SQL.
  - Granted `roles/logging.logWriter` to emit structured logs.
- **Cloud Build Service Account:**
  - Does NOT receive `roles/secretmanager.secretAccessor` for runtime database credentials.
  - Build pipeline validates secret *references*, not secret *values*.

---

## 3. Secret Rotation Procedure
1. Owner adds new secret version: `gcloud secrets versions add <secret_id> --data-file=...`
2. Cloud Run service references `version = "latest"`, automatically picking up the new secret on the next container instance restart.
3. For immediate rotation, owner triggers a new Cloud Run revision.

**Verdict: VERIFIED — Out-of-band secret management with strict IAM separation.**
