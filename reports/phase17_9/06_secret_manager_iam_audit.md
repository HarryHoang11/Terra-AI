# Phase 17.9 — Secret Manager & IAM Configuration Audit

## 1. Secret Declarations in Terraform
- Declared secrets:
  - `terra-trace-staging-db-url`
  - `terra-trace-gemini-api-key`
  - `terra-trace-staging-api-tokens`
- Zero secret values are stored in Git or Terraform state files. Secrets are managed out-of-band by the project owner.

---

## 2. IAM Least-Privilege Boundaries
- **Runtime Account (`terra-trace-staging-sa`):**
  - `roles/secretmanager.secretAccessor` (access only to declared secrets).
  - `roles/cloudsql.client` (proxy / private connection to Cloud SQL).
  - `roles/logging.logWriter` (write application logs).
- **Cloud Build Account:**
  - Segregated from runtime secrets; does not receive `secretAccessor` for database credentials.

---

## 3. Deployment Status Assessment
- **Has this IAM configuration been deployed to Google Cloud?** **NO.**
- The IAM roles and Service Accounts are declared in Terraform HCL (`deploy/terraform/staging/main.tf`). They have not been provisioned because `terraform apply` has not been executed.

**Verdict: VERIFIED BY STATIC INSPECTION — IAM boundaries are correctly specified.**
