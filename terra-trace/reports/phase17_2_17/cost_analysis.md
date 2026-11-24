# Phase 17.2.17 — Cloud Infrastructure Cost Analysis & Budget Estimation

## 1. Executive Summary

This report delivers a realistic monthly cost model for deploying Terra Trace to Google Cloud Platform across **Staging** (asia-southeast1, single region) and **Production** (high-availability multi-zone).

All cost estimates reflect official Google Cloud Pricing (Q4 2026) for Singapore (`asia-southeast1`).

---

## 2. Monthly Cost Breakdown: Staging Environment

In Staging, cost efficiency is prioritized by utilizing scale-to-zero when idle, single-zone database instances, and standard storage tiers.

| Service Component | Sizing / Tier | Units / Month | Estimated Monthly Cost (USD) |
|---|---|---|---|
| **Cloud Run (Staging)** | 2 vCPU, 4 GiB RAM, min=0, max=5 (avg 1 active replica) | 730 hours (vCPU + RAM compute) | **$38.40** |
| **Cloud SQL for PostgreSQL 18** | `db-custom-2-7680` (2 vCPU, 7.5 GB RAM, Single Zone, Preview) | 730 hours compute + 50 GB SSD storage | **$85.50** |
| **Gemini 2.5 Flash API** | Flash routing for extraction & normalization (100k queries/mo) | 50M input tokens + 10M output tokens | **$12.50** |
| **Cloud Storage (Backups/Artifacts)** | Multi-regional Standard Storage | 100 GB storage + egress | **$2.50** |
| **Cloud Monitoring & Logging** | Structured JSON logs + basic metrics | Up to 50 GB log ingestion | **$10.00** |
| **Cloud Secret Manager** | 5 secret versions, 10,000 access operations | Operations & secret storage | **$0.30** |
| **TOTAL ESTIMATED STAGING COST** | — | — | **$149.20 / month** |

---

## 3. Monthly Cost Breakdown: Production Environment (HA)

Production incorporates Regional High Availability (HA) failover for Cloud SQL, multi-instance Cloud Run minimums, and Gemini Pro for complex verification tasks.

| Service Component | Sizing / Tier | Units / Month | Estimated Monthly Cost (USD) |
|---|---|---|---|
| **Cloud Run (Production)** | 2 vCPU, 4 GiB RAM, min=2, max=20 (avg 3 active replicas) | 2,190 container-hours | **$115.20** |
| **Cloud SQL for PostgreSQL 18** | `db-custom-4-15360` (4 vCPU, 15 GB RAM, Regional HA) | Compute + 250 GB SSD storage + automated backups | **$310.80** |
| **Gemini 2.5 Pro / Flash Routing** | Hybrid: 90% Flash, 10% Pro for deep reasoning (500k queries/mo) | 250M input tokens + 50M output tokens | **$68.00** |
| **Cloud Armor & Load Balancing** | WAF security rules against DDoS & SQLi | 1 Global HTTPS LB + rules | **$28.00** |
| **Cloud Storage & Logging** | Production archival + audit ledger replication | 500 GB storage + log ingestion | **$35.00** |
| **TOTAL ESTIMATED PRODUCTION COST** | — | — | **$557.00 / month** |

---

## 4. Cost Optimization Recommendations

1. **Staging Scale-to-Zero:** Configure `--min-instances=0` between 20:00 and 08:00 UTC+7 on staging to reduce Cloud Run compute by 50%.
2. **Committed Use Discounts (CUD):** Enrolling Cloud SQL in a 1-year CUD yields a 25% discount, saving ~$78/month in production.
3. **Gemini Task Routing Optimization:** Ensuring simple lot number lookups remain strictly with `gemini-2.5-flash` avoids unnecessary Pro token consumption.
