# CLOUD STAGING INFRASTRUCTURE READINESS AUDIT — PHASE 17.2.18

**Project:** Terra AI / Terra Trace  
**Auditor:** Principal Cloud Architect & SRE Lead  
**Target Environment:** Google Cloud Platform (GCP) — Cloud Run + Cloud SQL PG 18  
**Date:** 2026-11-22

---

## 1. Cloud Architecture Overview

Terra Trace is architected as a serverless containerized FastAPI backend deployed on **Cloud Run (fully managed)** connected to **Cloud SQL for PostgreSQL 18 (Enterprise Edition)** via **Serverless VPC Access connector**.

```
[ Internet / API Gateway ]
          │  (TLS 1.3 Termination, Cloud Armor WAF)
          ▼
[ Google Cloud Run ] (Min instances: 1, Max: 10, Concurrency: 80)
   ├── FastAPI Application Container
   ├── Secret Manager Volume Mounts (/secrets/app_env)
   └── Internal Ingestion / Verification Pipeline
          │
          │  (Private IP via Serverless VPC Access Connector)
          ▼
[ Cloud SQL PostgreSQL 18.6 + pgvector 0.8.6 ]
   ├── Primary Instance (Zone A, SSD, PITR 7-day WAL retention)
   ├── Regional Standby Instance (Zone B, Synchronous HA)
   └── Automated Daily Backup Window (02:00 - 06:00 UTC)
```

---

## 2. Infrastructure Component Evaluation

### A. Compute: Cloud Run
- **Container Image:** Distroless / slim Python 3.14 container running Uvicorn with single or multi-worker configuration.
- **Resource Limits:**
  - Memory: 2 GiB per container instance (sufficient for lightweight inference, AST parsing, and connection pools).
  - CPU: 2 vCPU.
  - Concurrency: 80 simultaneous requests per container.
  - Scaling: Min 1 instance (eliminates cold starts for compliance-critical APIs), Max 10 instances (bounds monthly compute spend).

### B. Database: Cloud SQL for PostgreSQL 18
- **PostgreSQL 18 Status:** Officially General Availability (GA) on Google Cloud SQL as verified in Phase 17.2.17.1.
- **Extensions:** `pgvector` v0.8.6 confirmed compatible for dense 768-dim embeddings with HNSW indexing.
- **Network Isolation:** Private Service Access (PSA) only. Public IPv4 disabled. Authorized networks locked down.
- **Connection Governance:**
  - Application-level pooling: `psycopg_pool` (min 2, max 10 per container instance).
  - Across 10 max containers: $10 \times 10 = 100$ connections maximum, well within Cloud SQL `db-custom-2-7680` default max connections (500).

### C. Security & Secret Governance
- **Google Cloud Secret Manager:**
  - `GEMINI_API_KEY`: Injected into Cloud Run environment via Secret Manager secret reference; never baked into image.
  - `DATABASE_URL`: Injected via Secret Manager secret reference.
  - Encryption: Customer-Managed Encryption Keys (CMEK) optional; Google-default AES-256 enabled at rest.
- **IAM Principle of Least Privilege:**
  - Cloud Run Service Account: `roles/secretmanager.secretAccessor`, `roles/cloudsql.client`.
  - Zero broad project-level permissions granted.

---

## 3. Prerequisite Checklist for Physical Provisioning

Prior to running Terraform / gcloud provisioning scripts in production, the following prerequisites are required:
1. Written owner authorization to initiate paid GCP infrastructure.
2. Verified billing account linked to Google Cloud project.
3. Designated Google Cloud project ID (e.g., `terra-trace-staging`).
4. Provisioning of Cloud KMS keys (if CMEK is mandated by enterprise policy).
