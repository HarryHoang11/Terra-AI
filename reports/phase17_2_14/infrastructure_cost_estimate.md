# Phase 17.2.14 — Infrastructure Cost & Resource Estimate
## Staging Environment Sizing & Monthly Expense Forecast

**Prepared For:** Project Owner / Engineering Lead  
**Audit Rule:** "Before provisioning infrastructure, inspect existing deployment configuration and prepare a cost/resource estimate for approval. Do not provision paid infrastructure without explicit owner authorization."  
**Forecast Date:** 2026-11-21  

---

### 1. Cost Comparison: Minimal Managed (Cloud Run) vs. Kubernetes (GKE)

| Infrastructure Component | Minimal Cloud Run Architecture | Traditional Kubernetes (GKE) |
| :--- | :---: | :---: |
| **Cluster Management / Control Plane** | **$0.00** (Serverless) | $73.00 / month ($0.10/hr) |
| **Compute Nodes / Containers** | $14.50 / month (1 min instance) | $84.20 / month (2x e2-standard-2) |
| **Managed PostgreSQL (Cloud SQL 18)** | $38.75 / month (`db-custom-1-3840`) | $68.50 / month (`db-custom-2-7680`) |
| **Ingress, Load Balancer & TLS** | **$0.00** (Included with Cloud Run) | $18.25 / month (Cloud Load Balancer) |
| **Secret Management (Secret Manager)** | $0.80 / month (< 10 secrets) | $0.80 / month |
| **Storage & Backup (GCS 50GB)** | $1.00 / month | $1.00 / month |
| **Observability (Logging & Metrics)** | **$0.00** (Within 50GB Free Tier) | **$0.00** (Within Free Tier) |
| **Estimated Monthly Total** | **~$55.05 / month** | **~$245.75 / month** |

**Cost Saving:** The recommended Cloud Run architecture delivers **~77.6% monthly cost reduction** ($190.70/month savings) compared to Kubernetes while offering identical security, automated TLS, and pgvector compatibility.

---

### 2. Itemized Minimal Staging Resource Sizing

#### Component 1: Cloud Run Service (`terra-trace-staging`)
- **Min instances:** 1 (pre-warmed connection pool)
- **Max instances:** 5 (burst limit)
- **Instance configuration:** 2 vCPU, 4 GiB memory
- **Expected traffic:** ~25,000 staging requests/month
- **Compute cost:** $14.50 / month

#### Component 2: Cloud SQL PostgreSQL 18 (`terra-ai-staging`)
- **Tier:** `db-custom-1-3840` (1 vCPU, 3.75 GiB RAM)
- **Storage:** 20 GiB SSD
- **Backups:** Automated daily snapshots (7-day retention)
- **Database cost:** $38.75 / month

#### Component 3: Google Secret Manager & Cloud Storage
- **Secrets:** 5 active secrets (API keys, salts, database credentials)
- **Storage Bucket:** 50 GiB regional standard storage for offsite backups
- **Cost:** ~$1.80 / month

---

### 3. Gemini API Operational Cost Estimate (Staging Workloads)

Based on Google Gemini Developer pricing for staging validation:
- **gemini-2.5-flash:** ~$0.075 / 1M input tokens, ~$0.30 / 1M output tokens
- **gemini-2.5-pro:** ~$1.25 / 1M input tokens, ~$5.00 / 1M output tokens
- **Text Embeddings (004):** ~$0.025 / 1M tokens
- **Estimated Staging Usage:** ~20,000 verification queries/month (average 800 input tokens, 200 output tokens)
- **Estimated Gemini Monthly Usage:** **~$8.50 – $15.00 / month**

---

### 4. Financial Approval Request Summary

| Cost Category | Low Estimate | High Estimate |
| :--- | :---: | :---: |
| Cloud Infrastructure (GCP) | $52.00 | $68.00 |
| Gemini API Usage (Live Calls) | $8.50 | $15.00 |
| **Total Staging Operational Budget** | **$60.50 / month** | **$83.00 / month** |

**Owner Action Required:** Explicit authorization to provision GCP resources under project `terra-trace-staging` within this approved monthly ceiling ($83.00/mo). Until authorization is received, external cloud provisioning remains **HELD / BLOCKED**.
