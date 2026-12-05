# CLOUD COST GOVERNANCE & RESOURCE BUDGETING — PHASE 17.2.18

**Project:** Terra AI / Terra Trace  
**Auditor:** Principal Cloud FinOps Architect  
**Pricing Reference:** Google Cloud Platform (us-central1, official list pricing, Nov 2026)  
**Date:** 2026-11-22

---

## 1. Executive Cost Summary

| Environment | Architecture Tier | Baseline Monthly Spend | Low Traffic Scenario | Expected Traffic Scenario | High Surge Scenario |
|---|---|---|---|---|---|
| **Staging** | Single-region HA, Cloud Run (min 1), Cloud SQL (db-custom-2-7680) | **$187.16** | **$142.50** | **$187.16** | **$264.80** |
| **Production** | Regional HA + Cross-Region DR, Cloud Run (min 2), Cloud SQL (db-custom-4-15360) | **$1,360.67** | **$1,085.20** | **$1,360.67** | **$1,945.30** |

---

## 2. Staging Infrastructure Cost Breakdown (Expected: $187.16 / month)

1. **Cloud SQL for PostgreSQL 18 (Staging):**
   - Tier: `db-custom-2-7680` (2 vCPU, 7.5 GB RAM)
   - Configuration: High Availability (Regional HA with synchronous standby in secondary zone)
   - Compute & Memory HA cost: ~$122.40 / month
   - Storage: 50 GB Regional SSD Persistent Disk: ~$17.00 / month
   - Automated Backups & 7-day WAL PITR: ~$5.00 / month
   - *Subtotal Cloud SQL:* **$144.40 / month**

2. **Cloud Run (Staging):**
   - Minimum Instances: 1 idle instance (2 vCPU, 2 GiB): ~$32.40 / month (CPU allocated during requests + min instance discount)
   - Ingress & Request processing (1,000,000 requests/month): ~$3.60 / month
   - *Subtotal Cloud Run:* **$36.00 / month**

3. **Networking & Secret Manager:**
   - Serverless VPC Access Connector (f1-micro x 2 instances): ~$5.26 / month
   - Secret Manager (API calls + active versions): ~$1.50 / month
   - *Subtotal Networking & Secrets:* **$6.76 / month**

**Total Staging Baseline:** **$187.16 / month**

---

## 3. Production Infrastructure Cost Breakdown (Expected: $1,360.67 / month)

1. **Cloud SQL for PostgreSQL 18 (Production):**
   - Primary Instance: `db-custom-4-15360` (4 vCPU, 15 GB RAM, Regional HA): ~$288.80 / month
   - Storage: 250 GB SSD Persistent Disk: ~$85.00 / month
   - Cross-Region Read Replica / DR (us-east1): ~$288.80 / month
   - Automated Backups + 30-day WAL retention: ~$35.00 / month
   - *Subtotal Cloud SQL:* **$697.60 / month**

2. **Cloud Run (Production):**
   - Minimum Instances: 2 always-on instances across dual zones: ~$72.00 / month
   - Expected monthly request volume (10,000,000 requests): ~$42.00 / month
   - *Subtotal Cloud Run:* **$114.00 / month**

3. **Gemini 2.5 Pro & Flash Inference Costs (Expected Tier):**
   - Gemini 2.5 Flash (90% queries, ~1,500 tokens/req): ~$180.00 / month
   - Gemini 2.5 Pro (10% complex queries, ~4,000 tokens/req): ~$280.00 / month
   - Text Embeddings (768-dim, 5M tokens/month): ~$1.25 / month
   - *Subtotal AI Inference:* **$461.25 / month**

4. **Monitoring, Logging, VPC & Cloud Armor:**
   - Cloud Monitoring & Structured Logging: ~$45.00 / month
   - Serverless VPC Access Connector: ~$12.82 / month
   - Cloud Armor WAF & egress: ~$30.00 / month
   - *Subtotal Platform Services:* **$87.82 / month**

**Total Production Expected Spend:** **$1,360.67 / month**

---

## 4. Cost Governance & Budget Alerting Thresholds

- **Budget Alert 1 (50% of monthly budget - $93.58 Staging / $680.34 Prod):** Informational Slack/email notification to SRE team.
- **Budget Alert 2 (80% of monthly budget - $149.73 Staging / $1,088.54 Prod):** Warning notification; triggers auto-audit of query volumes and token consumption.
- **Budget Alert 3 (100% of monthly budget - $187.16 Staging / $1,360.67 Prod):** Critical escalation to Engineering Lead; inspects for runaway retry loops or abnormal traffic spikes.
- **Auto-Capping Protection:** Cloud Run maximum container instances capped at 10 (staging) and 25 (production) to prevent unbounded autoscaling costs.
