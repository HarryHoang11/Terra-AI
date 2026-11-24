# CLOUD COST ASSUMPTION & FINANCIAL AUDIT
**Phase:** 17.2.15  
**Project:** Terra AI / Terra Trace  
**Repository:** `D:\Terra_ai\terra-trace`

---

## 1. Audit Scope & Context

In Phase 17.2.14, an estimated monthly staging infrastructure cost of **$60.50 – $83.00/month** was proposed. This independent audit examines the validity of these assumptions, identifies hidden egress and API costs, conducts sensitivity analysis, and reaffirms compliance with non-negotiable financial governance rules.

---

## 2. Itemized Cost Breakdown (US-Central1)

| Service Component | Sizing / Configuration | Baseline Cost (USD/mo) | Peak / High-Usage Cost (USD/mo) |
| :--- | :--- | :---: | :---: |
| **Cloud Run** | 1 vCPU, 1 GB RAM, min 0, max 2 instances (~150,000 requests/mo, ~100 ms execution time) | $4.50 | $12.00 |
| **Cloud SQL (PostgreSQL 17)** | `db-f1-micro` (shared core, 0.6 GB RAM) to `db-g1-small` (1 vCPU, 1.7 GB RAM), 20 GB SSD storage, automated daily backups | $35.20 | $48.50 |
| **VPC Serverless Connector** | 2 x `f1-micro` instances for Cloud Run to Cloud SQL private networking | $8.50 | $9.20 |
| **Secret Manager & Artifact Registry** | 5 secrets, ~10k secret access operations; 5 GB container image storage | $1.20 | $2.50 |
| **Cloud Storage (GCS)** | Cold/nearline bucket for evidence payloads & OCR blobs (10 GB) | $0.20 | $0.80 |
| **Network Egress** | Standard internet egress (~5 GB/mo) | $0.60 | $2.00 |
| **Google Gemini API** | Staging evaluation: ~500 calls/day (gemini-2.5-flash for OCR/routing, gemini-2.5-pro for synthesis) | $10.00 | $25.00 |
| **Total Monthly Staging Estimate** | | **$60.20** | **$100.00** |

---

## 3. Financial Risk Analysis & Sensitivity Factors

1. **Database Sizing Risk:**  
   `db-f1-micro` ($12/mo) has only 0.6 GB RAM, which is insufficient for running `pgvector` index builds on 1536-dimensional embeddings. Therefore, the minimum viable staging instance is `db-custom-1-3840` or `db-g1-small` ($35–$45/mo).
2. **LLM Loop Runaway Risk:**  
   If an agent enters an unbounded re-planning or multi-turn reflection loop against the live Gemini API, API costs can scale unpredictably.
   - *Mitigation:* The orchestrator enforces a hard cap (`max_retries=3`, `budget_limit=4 domains`).
3. **Continuous DB Run Time:**  
   Unlike Cloud Run which scales to zero, Cloud SQL instances run 24/7 once provisioned, incurring flat base charges regardless of traffic.
   - *Mitigation:* Automate Cloud SQL stop/start schedule during off-hours (saving up to 60% of DB compute cost for staging).

---

## 4. Governance & Authorization Status

> [!CAUTION]
> **STRICT GOVERNANCE RULE ENFORCED**  
> Under Phase 17.2.15 non-negotiable rules, **no cloud resources have been or will be provisioned without explicit written financial authorization from the system owner**.
> Current Cloud Provisioning Status: **HELD / ZERO EXPENDITURE INCURRED**.
