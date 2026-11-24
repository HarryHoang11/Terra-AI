# Phase 17.7 — Terraform Independent Validation & IaC Review

## 1. File Inspection
Files inspected under `deploy/terraform/staging/`:
- `versions.tf`: Pinned Terraform `~> 1.5.0` and Google provider `~> 5.30.0`.
- `variables.tf`: Defines region `asia-southeast1`, environment `staging`, database tier `db-custom-2-7680`, autoscaling bounds (min 1, max 10).
- `main.tf`: Defines Service Account, Secret Manager secrets, Cloud SQL instance, Cloud Run service, and FinOps budget alert.
- `outputs.tf`: Exports service URL, database connection name, and service account email.

---

## 2. Infrastructure Security & Safety Check
| Control | Implementation Detail | Status |
| :--- | :--- | :--- |
| **Provider Pinning** | `google = { source = "hashicorp/google", version = "~> 5.30.0" }` | **PASS** |
| **No Hardcoded Secrets** | All secrets sourced from `google_secret_manager_secret` | **PASS** |
| **Database Network Security** | Private IP enabled; `ipv4_enabled = false` (No public IP) | **PASS** |
| **Deletion Protection** | `deletion_protection = true` on Cloud SQL instance | **PASS** |
| **Automated Backups** | Enabled (03:00 UTC) with 7-day PITR and 14 retained backups | **PASS** |
| **IAM Least Privilege** | Service account granted only `secretAccessor` and `sql.client` | **PASS** |
| **Autoscaling Bounds** | Cloud Run min 1, max 10 instances; 80 container concurrency | **PASS** |
| **Cost Tracking Labels** | `app = "terra-trace"`, `env = "staging"`, `cost_center = "rd-compliance"` | **PASS** |

---

## 3. Workstation Tooling Limitation Report
- **Limitation:** `terraform` executable is not installed on the Windows developer workstation (`terraform : The term 'terraform' is not recognized`).
- **Assessment:** Static syntax and HCL contract review was completed successfully. However, `terraform init` and `terraform plan` could not be executed locally.
- **Classification:** **NOT VERIFIED / TOOL_UNAVAILABLE**. Static inspection is not equivalent to a dry-run plan execution against the Google Cloud API.

**Verdict: PASS (STATIC HCL CONTRACT) / TOOL_UNAVAILABLE (TERRAFORM CLI).**
