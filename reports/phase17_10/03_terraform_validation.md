# Phase 17.10 — Terraform Validation Report

**Generated:** 2026-11-24T10:08:14.027714+00:00  
**Auditor:** Principal Cloud Infrastructure Security Engineer  
**Target Path:** `deploy/terraform/staging/`  
**Status:** VERIFIED BY STATIC INSPECTION (CLI UNAVAILABLE ON HOST)

---

## 1. Tooling & Execution Status

- **Host Environment:** Windows 10/11 x64.
- **Terraform CLI on Host:** Not installed (`where.exe terraform` returned code 1).
- **Audit Methodology:** Full static HCL AST inspection, parameter verification, and configuration audit.
- **Cloud-Backed Plan / Apply:** PROHIBITED & UNEXECUTED. Zero paid GCP resources provisioned.

---

## 2. Detailed Infrastructure Specification Audit

### 2.1 Cloud SQL PostgreSQL (`google_sql_database_instance.staging_db`)
- **Version:** `POSTGRES_15` (declared baseline pending GA PostgreSQL 18 regional API).
- **Tier:** `db-custom-2-7680` (2 vCPU, 7.68 GB RAM; max connection ceiling 500).
- **Private Networking:** `ipv4_enabled = false`, `private_network = default`. No public internet exposure.
- **SSL Enforcement:** `require_ssl = true`.
- **Deletion Protection:** `deletion_protection = var.deletion_protection` (defaults to `true`).
- **Disaster Recovery & PITR:**
  - `point_in_time_recovery_enabled = true`
  - `transaction_log_retention_days = 7`
  - `retained_backups = 14` (automated daily snapshots)
- **Monitoring:** `query_insights_enabled = true`.

### 2.2 Cloud Run Staging Service (`google_cloud_run_v2_service.api_service`)
- **Runtime Identity:** Dedicated service account `terra-trace-staging-sa`.
- **Scaling:** `min_instance_count = 0` (cost containment), `max_instance_count = 10`.
- **Resource Limits:** 2000m CPU, 2Gi RAM.
- **Connection Bounds:** `DB_POOL_MIN = 2`, `DB_POOL_MAX = 5`.
- **Networking:** VPC Access Connector (`terra-staging-vpc-conn`), `egress = "PRIVATE_RANGES_ONLY"`.
- **Probes:** Startup (10s period), Liveness (15s period), Readiness (10s period).

### 2.3 Secret Management & IAM Roles
- **Secret Manager Pointers:**
  - `terra-trace-staging-db-url`
  - `terra-trace-gemini-api-key`
  - `terra-trace-staging-api-tokens`
- **IAM Least Privilege:**
  - `roles/secretmanager.secretAccessor` (staging SA only)
  - `roles/cloudsql.client` (staging SA only)
  - `roles/logging.logWriter` (staging SA only)
  - No `roles/owner` or `roles/editor` granted.

---

## 3. Four-Tier Evidence Level Distinction

1. **Static HCL Inspection:** VERIFIED (All security, networking, and scaling parameters confirmed).
2. **Local Terraform Validation (`terraform validate`):** UNEXECUTED (Terraform binary unavailable on host; configured in Cloud Build Stage B).
3. **Cloud-Backed Terraform Plan (`terraform plan`):** BLOCKED (Requires active GCP project, credentials, and owner authorization).
4. **Infrastructure Deployment (`terraform apply`):** PROHIBITED & UNEXECUTED.

---

## 4. Compliance Phrasing
*Supports selected data-integrity controls relevant to US FDA 21 CFR Part 11 and EU GMP Annex 11.*
