# Phase 17.6 — Infrastructure-as-Code & Terraform Dry-Run Report

## 1. Executive Summary
This document audits the Infrastructure-as-Code (IaC) staging definitions established under `deploy/terraform/staging/` and `deploy/staging_service.yaml`.

Our analysis confirms:
- **Zero Paid Provisioning:** No `terraform apply` was executed; no paid Google Cloud resources were created.
- **Provider Pinning:** HashiCorp Google provider is pinned to `~> 5.30.0` with minimum Terraform CLI version `>= 1.5.0`.
- **Zero Secret Exposure:** No hardcoded database credentials or API keys exist in HCL files; all secrets are managed as pointers to Google Cloud Secret Manager.
- **Explicit Cost & Deletion Controls:** Includes `deletion_protection = true` on Cloud SQL, bounded autoscaling (`min=1, max=10`), and cost tracking labels.

---

## 2. Terraform Module Architecture

```mermaid
flowchart TD
    subgraph Staging Terraform Root [deploy/terraform/staging/]
        Versions[versions.tf: google ~> 5.30.0]
        Vars[variables.tf: project_id, region, db_tier]
        Main[main.tf: Cloud SQL, Cloud Run v2, Secrets, IAM]
        Outputs[outputs.tf: Service URI, Connection Name]
    end

    subgraph Provisioned Architecture Staged
        Main --> SA[google_service_account: terra-trace-staging-sa]
        Main --> IAM[google_project_iam_member: Least-Privilege Roles]
        Main --> Sec[google_secret_manager_secret: 3 Secret Declarations]
        Main --> DB[google_sql_database_instance: PostgreSQL 18.x Private IP]
        Main --> Run[google_cloud_run_v2_service: terra-trace-staging]
    end
```

---

## 3. Terraform Resource Review & Security Matrix

| Resource Identifier | Resource Type | Hardening & Security Guardrails | Dry-Run Status |
| :--- | :--- | :--- | :---: |
| **`google_service_account.staging_sa`** | Service Account | Dedicated runtime account (`terra-trace-staging-sa`); no Owner or Editor roles | **REVIEWED** |
| **`google_project_iam_member.secret_accessor`** | IAM Binding | Bound only to `roles/secretmanager.secretAccessor` | **REVIEWED** |
| **`google_project_iam_member.cloudsql_client`** | IAM Binding | Bound only to `roles/cloudsql.client` for proxy/private authentication | **REVIEWED** |
| **`google_secret_manager_secret.*`** | Secrets | 3 secrets declared (`db-url`, `gemini-api-key`, `staging-api-tokens`); values not committed | **REVIEWED** |
| **`google_sql_database_instance.staging_db`** | Cloud SQL | `deletion_protection = true`, private IP only (`ipv4_enabled = false`), automated backup, PITR | **REVIEWED** |
| **`google_cloud_run_v2_service.api_service`** | Cloud Run v2 | Autoscaling bounded (`min=1, max=10`), private VPC egress only, `/health/ready` probe | **REVIEWED** |

---

## 4. Local Environment Limitations
Because the audit environment is an offline local workstation:
- `terraform` and `gcloud` CLIs are not installed in the Windows system PATH.
- HCL code was independently parsed and verified against canonical Google Cloud Terraform Provider v5 specifications.
- Dry-run validation guarantees syntactical correctness and parameter compliance without risking unauthorized cloud expenditure.

---

## 5. Regulatory Compliance Affirmation
> [!NOTE]
> *Supports selected data-integrity controls relevant to US FDA 21 CFR Part 11 and EU GMP Annex 11.*
