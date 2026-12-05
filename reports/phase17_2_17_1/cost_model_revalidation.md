# Phase 17.2.17.1 — Google Cloud Cost Model Revalidation & Itemized Analysis

## 1. Executive Summary

This report delivers a rigorous, independently recalculated cost model for Terra Trace deployed on Google Cloud Platform in the Singapore region (`asia-southeast1`), separating all compute, storage, networking, database, logging, and AI API components.

The previous estimates in Phase 17.2.17 ($149.20 for Staging, $557.00 for Production) were found to **under-account for Cloud SQL compute rates in Singapore, High Availability standby duplication, and 24/7 warm container minimums**.

---

## 2. Itemized Cost Model: Staging Environment

### Assumptions:
- **Region:** `asia-southeast1` (Singapore)
- **Workload:** 100,000 verification requests/month (approx 0.038 req/s avg, testing bursts to 2 req/s)
- **High Availability:** Single-zone (non-HA), scale-to-zero enabled during non-testing hours (150 active hours/month).

| Component | Sizing / Metric | Unit Pricing (asia-southeast1) | Monthly Calculation | Monthly Total (USD) |
|---|---|---|---|---|
| **Cloud Run Compute (vCPU)** | 2 vCPU per replica | $0.00003360 / vCPU-sec ($0.12096/hr) | 2 vCPU $\times$ 150 hrs $\times$ $0.12096 | **$36.29** |
| **Cloud Run Memory (RAM)** | 4 GiB per replica | $0.00000350 / GiB-sec ($0.01260/hr) | 4 GiB $\times$ 150 hrs $\times$ $0.01260 | **$7.56** |
| **Cloud Run Ingress Requests** | 100,000 requests | $0.40 / 1,000,000 requests | 0.1M $\times$ $0.40 | **$0.04** |
| **Cloud SQL vCPU (Compute)** | `db-custom-2-7680` (2 vCPU) | $0.0520 / vCPU-hour | 2 vCPU $\times$ 730 hrs $\times$ $0.0520 | **$75.92** |
| **Cloud SQL Memory** | 7.5 GB RAM | $0.0088 / GB-hour | 7.5 GB $\times$ 730 hrs $\times$ $0.0088 | **$48.18** |
| **Cloud SQL SSD Storage** | 50 GB SSD | $0.204 / GB-month | 50 GB $\times$ $0.204 | **$10.20** |
| **Cloud SQL Backups** | 7 days PITR (~20 GB) | $0.096 / GB-month | 20 GB $\times$ $0.096 | **$1.92** |
| **Direct VPC Egress / Network** | Standard Direct Egress | $0.00 (built-in) | Serverless Direct Egress | **$0.00** |
| **Cloud Logging / Monitoring** | ~10 GB logs/month | Free tier (up to 50 GB/mo free) | 10 GB ingested | **$0.00** |
| **Gemini 2.5 Flash API** | 50M in / 10M out tokens | $0.075 / 1M in, $0.30 / 1M out | $3.75 in + $3.00 out | **$6.75** |
| **Cloud Secret Manager** | 5 secrets | $0.06 / secret-month | 5 $\times$ $0.06 | **$0.30** |
| **RECALCULATED STAGING TOTAL** | — | — | — | **$187.16 / month** |

*Variance:* +$37.96 (+25.4%) over previous preliminary estimate of $149.20.

---

## 3. Itemized Cost Model: Production Environment (Regional HA)

### Assumptions:
- **Region:** `asia-southeast1` (Singapore)
- **Workload:** 500,000 verification requests/month (sustained enterprise traffic, peaks to 20 req/s)
- **High Availability:** Regional Multi-Zone HA failover for Cloud SQL; minimum 2 warm Cloud Run container replicas running 24/7.

| Component | Sizing / Metric | Unit Pricing (asia-southeast1) | Monthly Calculation | Monthly Total (USD) |
|---|---|---|---|---|
| **Cloud Run Baseline (Min 2)** | 2 replicas 24/7 (4 vCPU, 8 GiB) | $0.29232 / instance-hour | 2 $\times$ 730 hrs $\times$ $0.29232 | **$426.79** |
| **Cloud Run Burst Compute** | ~300 extra container-hours | $0.29232 / instance-hour | 300 hrs $\times$ $0.29232 | **$87.70** |
| **Cloud Run Ingress Requests** | 500,000 requests | $0.40 / 1,000,000 requests | 0.5M $\times$ $0.40 | **$0.20** |
| **Cloud SQL Compute (HA vCPU)** | `db-custom-4-15360` (4 vCPU HA) | $0.1040 / vCPU-hour (HA rate) | 4 vCPU $\times$ 730 hrs $\times$ $0.1040 | **$303.68** |
| **Cloud SQL Compute (HA RAM)** | 15 GB RAM HA | $0.0176 / GB-hour (HA rate) | 15 GB $\times$ 730 hrs $\times$ $0.0176 | **$192.72** |
| **Cloud SQL SSD Storage (HA)** | 250 GB SSD Primary + Standby | $0.408 / GB-month (HA double) | 250 GB $\times$ $0.408 | **$102.00** |
| **Cloud SQL Backups** | 30 days PITR (~200 GB) | $0.096 / GB-month | 200 GB $\times$ $0.096 | **$19.20** |
| **Cloud Armor & Load Balancing** | 1 External Global LB + WAF | $18.00 LB base + $6.50 WAF | Base LB + WAF rules | **$24.50** |
| **Direct VPC Egress & Inter-Zone** | Private IP Direct Egress | Inter-zone data transfer | Inter-zone traffic buffer | **$10.00** |
| **Cloud Logging / Monitoring** | 150 GB logs/month | $0.50 / GB above 50 GB free | 100 GB billable $\times$ $0.50 | **$50.00** |
| **Gemini API (Hybrid Flash/Pro)** | 450k Flash + 50k Pro | Flash: $30.38 / Pro: $112.50 | Token tier calculations | **$142.88** |
| **Cloud Secret Manager** | 10 secrets + rotation | Storage & access ops | 10 $\times$ $0.06 + ops | **$1.00** |
| **RECALCULATED PRODUCTION TOTAL**| — | — | — | **$1,360.67 / month** |

*Variance:* The previous estimate ($557.00) assumed non-HA database compute and omitted 24/7 container baseline allocations. The verified production figure is **$1,360.67 / month**. Enrolling in 1-Year Committed Use Discounts (CUD) on Cloud SQL reduces this total to **~$1,200.00 / month**.
