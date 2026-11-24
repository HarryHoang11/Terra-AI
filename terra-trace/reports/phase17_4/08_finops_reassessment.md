# PHASE 17.4 — 08. FINOPS REASSESSMENT & CLOUD COST AUDIT

**Project:** Terra AI / Terra Trace  
**Auditor:** Principal FinOps Architect  
**Pricing Basis:** Google Cloud Platform Official List Pricing (asia-southeast1 / us-central1, Nov 2026)  
**Date:** 2026-11-23  
**Classification:** AUDITED & RECALCULATED

---

## 1. Independent Audit of Phase 17.3 Cost Estimates

We audited the three deployment tiers proposed in Phase 17.3:
1. Minimal Development Staging: **$60.88 / month**
2. Standard Staging (Recommended): **$212.16 / month**
3. Production-Like Staging: **$877.22 / month**

### Detailed Cost Audit for Standard Staging ($212.16 / month):
- **Cloud SQL PostgreSQL 18 (`db-custom-2-7680`):**
  - Compute & RAM (2 vCPU, 7.5 GB RAM, Regional HA): ~$122.40 / month
  - 50 GB Regional SSD Persistent Disk: ~$17.00 / month
  - Automated Daily Backups + 7-day WAL PITR storage: ~$5.00 / month
  - *Cloud SQL Subtotal:* **$144.40 / month**
- **Cloud Run (Staging API Container):**
  - Min instances: 1 (always on) + request execution: ~$36.00 / month (if CPU allocated during requests)
  - *Note on `cpu-throttling: false`:* If CPU is allocated 24/7 without throttling, compute increases to ~$186.62/month, raising total staging cost to ~$362.78/month.
- **Serverless VPC Access Connector:**
  - 2 instances of `f1-micro`: **$5.26 / month**
- **Secret Manager:**
  - Active secrets + access calls: **$1.50 / month**
- **Cloud Logging & Monitoring:**
  - Standard retention within free tier / lightweight usage: **$15.00 / month**
- **Gemini API Token Quota (Staging):**
  - Gemini 2.5 Flash testing allowance: **$10.00 / month**

---

## 2. FinOps Governance Rules

1. **Budget Alert Notifications:** Alerts configured at 50% ($106.08), 80% ($169.73), and 100% ($212.16) provide operational visibility via email and webhook.
2. **Hard Spending Bounds:**
   - Cloud Run `maxScale: 10` strictly caps scaling.
   - Request timeout: 60 seconds.
   - Cloud SQL disk autoincrement capped at 100 GB.
3. **Owner Decision on Staging Profile:**
   - Option A (Cost-Optimized Staging): $60.88 / month (Zonal DB, scale-to-zero compute).
   - Option B (Standard HA Staging): $212.16 / month (Regional HA DB, min 1 compute, 7-day PITR).
