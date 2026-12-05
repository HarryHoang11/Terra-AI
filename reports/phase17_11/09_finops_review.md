# Phase 17.11 — FinOps & Cost Governance Review

**Generated:** 2026-11-24T13:27:40.016749+00:00  
**Auditor:** FinOps Engineer & Infrastructure SRE  
**Status:** VERIFIED BY FINANCIAL & RESOURCE CAPACITY MODELING

---

## 1. Updated Staging Cost Breakdown

| Infrastructure Component | Sizing & Specifications | Expected Baseline Cost | Peak Sustained Load Cost |
|---|---|---|---|
| Cloud SQL (PostgreSQL 15) | db-custom-2-7680 (2 vCPU, 7.68 GB), Zonal | $68.00 | $82.00 |
| Cloud SQL Storage & Backups | 50 GB SSD, 7-day PITR, 14 backups | $4.50 | $6.50 |
| Cloud Run (terra-trace-staging) | Min 0, Max 10, 2 vCPU, 2Gi RAM | $12.00 | $85.00 |
| Serverless VPC Connector | 2 e2-micro instances | $12.26 | $18.50 |
| Secret Manager | 3 secrets, 50k reads | $0.20 | $0.80 |
| Cloud Logging & Monitoring | 30-day retention | $1.50 | $5.00 |
| Artifact Registry | Ephemeral storage | $0.20 | $0.50 |
| **Total Monthly Staging Cost** | | **$98.66 / mo** | **$198.30 / mo** |

- **Expected Baseline Range:** **$85–$105/month**.
- **Peak Sustained Range:** **$180–$240/month**.

---

## 2. Cost Governance Architecture

1. **Budget Monitoring & Alerts:** Set at $100.00 monthly. Emits Pub/Sub and email notifications at 50%, 90%, and 100%.
2. **Notification vs Hard Stop:** Budget alerts **do not** automatically terminate running workloads. Hard cost capping requires an automated Cloud Function hooked to Pub/Sub to revoke billing or scale Cloud Run to 0.
3. **Resource Quotas:** Cloud Run instance ceiling is hard-bounded to 10 in Terraform (`max_instance_count = 10`).

---

## 3. Compliance Phrasing
*Supports selected data-integrity controls relevant to US FDA 21 CFR Part 11 and EU GMP Annex 11.*
