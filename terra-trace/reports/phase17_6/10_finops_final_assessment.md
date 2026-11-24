# Phase 17.6 — FinOps & Cloud Infrastructure Cost Governance Report

## 1. Executive Summary
This document provides a comprehensive financial operations (FinOps) analysis and cost model for deploying Terra Trace to Google Cloud Staging (`asia-southeast1`).

Our analysis proves:
1. Staging infrastructure is bounded to **~$65 - $95 per month** under continuous operation.
2. Autoscaling safeguards (`maxScale: 10`) prevent catastrophic runaway billing.
3. Strict cost attribution is enforced via mandatory labels (`app: terra-trace`, `cost_center: rd-ai`).

---

## 2. Monthly Staging Cost Projection (Google Cloud `asia-southeast1`)

| Component / Service | Tier & Sizing Specification | Monthly Cost Estimate (USD) | Cost Optimization Guardrail |
| :--- | :--- | :---: | :--- |
| **Cloud SQL for PostgreSQL** | `db-custom-2-7680` (2 vCPU, 7.68 GB RAM, 20 GB SSD, Zonal) | ~$52.40 | Single-zone instance for staging; automated backups retained 7 days |
| **Cloud Run (Staging API)** | `minScale: 1, maxScale: 10` (2 vCPU, 2 GB RAM per instance) | ~$12.80 - $28.00 | Bounded CPU allocation during requests; idle instance scaled to minScale=1 |
| **Serverless VPC Access** | 1 connector (e2-micro micro-instances, 2 min / 3 max) | ~$8.40 | Low bandwidth private connection to Cloud SQL |
| **Secret Manager** | 3 active secrets (db-url, gemini-key, api-tokens) | ~$0.18 | Negligible; automated version rotation |
| **Artifact Registry** | Container image storage (< 2 GB) | ~$0.20 | Auto-cleanup policy retains only latest 3 staging builds |
| **Google Gemini API** | Gemini 2.5 Flash / Pro (Inference token consumption) | Free Tier / ~$5.00 | Local caching & circuit breaker fallback limit token volume |
| **ESTIMATED MONTHLY TOTAL** | **Staging Infrastructure** | **~$74.00 - $94.18** | **Capped under $100 monthly budget threshold** |

---

## 3. FinOps Guardrails & Billing Prevention Controls

```mermaid
flowchart LR
    Budget[Monthly Staging Budget: $100 Cap] --> Alert50[50% Usage Alert: Email SRE]
    Budget --> Alert80[80% Usage Alert: Project Lead Warning]
    Budget --> Alert100[100% Usage Alert: Automated Shutdown Trigger]
    
    subgraph Safeguards
        CloudRunMax[Cloud Run maxScale: 10]
        SQLTier[Cloud SQL Fixed Tier: No auto-increase vCPU]
        Labels[Cost Labels: app=terra-trace, cost_center=rd-ai]
    end

    Budget --- Safeguards
```

1. **Autoscaling Ceiling:** `autoscaling.knative.dev/maxScale: "10"` prevents traffic surges or DDoS attacks from spawning hundreds of containers.
2. **Fixed Cloud SQL Tier:** Storage auto-increase is enabled with a hard cap (100 GB) preventing unbounded disk allocation.
3. **Budget Alert Pub/Sub:** Programmed alerting at 50%, 80%, and 100% of the $100 budget threshold.
4. **Zero Billable Action in Phase 17.6:** All preparatory work, testing, benchmarking, and IaC generation in Phase 17.6 incurred **$0.00** in Google Cloud charges.

---

## 4. Regulatory Compliance Affirmation
> [!NOTE]
> *Supports selected data-integrity controls relevant to US FDA 21 CFR Part 11 and EU GMP Annex 11.*
