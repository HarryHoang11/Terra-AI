# PHASE 17.3 — 11. FINOPS & CLOUD COST VALIDATION

**Project:** Terra AI / Terra Trace  
**Auditor:** Principal FinOps Architect  
**Pricing Reference:** Google Cloud Platform Official List Pricing (asia-southeast1 / us-central1, Nov 2026)  
**Date:** 2026-11-23  
**Classification:** INFERRED & RECALCULATED

---

## 1. Three Staging Deployment Cost Scenarios

| Cost Element | 1. Minimal Development | 2. Standard Staging (Recommended) | 3. Production-Like Staging |
|---|---|---|---|
| **Cloud SQL Tier** | `db-custom-1-3840` (Zonal) | `db-custom-2-7680` (Regional HA) | `db-custom-4-15360` (Regional HA + DR) |
| **Database Cost** | ~$52.20 / mo | ~$144.40 / mo | ~$582.40 / mo |
| **Cloud Run Instances** | Min 0, Max 2 (~$8.50) | Min 1, Max 10 (~$36.00) | Min 2, Max 25 (~$114.00) |
| **VPC Access Connector** | None (Public IP + Proxy: $0) | f1-micro x 2 (~$5.26) | e2-micro x 2 (~$12.82) |
| **Secret Manager** | 3 secrets (~$0.18) | 5 secrets (~$1.50) | 10 secrets (~$3.00) |
| **Logging & Monitoring** | Free tier (< 50 GB: $0) | Standard tier (~$15.00) | Full retention (~$45.00) |
| **Gemini AI Token Budget** | Hermetic Fallback ($0) | Flash test quota (~$10.00) | Pro & Flash blend (~$120.00) |
| **TOTAL ESTIMATED MONTHLY** | **$60.88 / month** | **$212.16 / month** | **$877.22 / month** |

> [!NOTE]
> The **Standard Staging** tier ($212.16/mo) provides high availability, private IP networking, and continuous 7-day PITR, exactly matching production architectural guarantees without unnecessary compute overprovisioning.

---

## 2. Cost Governance & Alerting Rules

### Budget Alert Notifications (Not Hard Spending Caps)
Google Cloud budget alerts emit email/Slack webhook notifications but **do not automatically shut down production services**:
- **Alert Threshold 1 (50% - $106.08):** Informational notice to Engineering team.
- **Alert Threshold 2 (80% - $169.73):** Operational warning; review query volumes and token consumption.
- **Alert Threshold 3 (100% - $212.16):** Urgent escalation to Lead Architect.

### Hard Spending Controls
To prevent runaway billing from DDoS or infinite retry loops:
- `autoscaling.knative.dev/maxScale: 10` bounds maximum concurrent Cloud Run container instances.
- Cloud Run request timeout capped at 60 seconds.
- Database maximum storage auto-increase capped at 100 GB.
