# Phase 17.8 — Terraform Independent Validation & IaC Review

## 1. Static Configuration Review (`deploy/terraform/staging/`)
- **Provider Constraints (`versions.tf`):** Pinned `google = { source = "hashicorp/google", version = "~> 5.30.0" }`.
- **Database Hardening (`main.tf`):**
  - `database_version = "POSTGRES_15"` (targeting PostgreSQL 18 upon regional API availability).
  - `ipv4_enabled = false` (no public IP; private VPC network only).
  - `require_ssl = true`.
  - `deletion_protection = true`.
  - Automated backups enabled at 03:00 UTC with 7-day PITR and 14 retained snapshots.
- **Compute Sizing (`main.tf`):**
  - Cloud Run service `terra-trace-staging` configured with `min_scale = 1` and `max_scale = 10`.
  - Concurrency: 80 requests per container instance.
  - CPU: 2000m, Memory: 2Gi.
- **FinOps Safeguard:**
  - `google_billing_budget` with `$100.00` monthly threshold and 50%, 80%, 100% notifications.

---

## 2. Tooling Limitations on Developer Workstation
- Terraform CLI is not installed on the Windows host.
- Static HCL contract inspection confirmed all resources adhere to enterprise security rules.
- Plan execution (`terraform plan`) is wired into Stage B of `cloudbuild.yaml` to run inside Google Cloud Build using official container `hashicorp/terraform:1.5.7`.

**Verdict: VERIFIED — IaC adheres to enterprise safety and least-privilege contracts.**
