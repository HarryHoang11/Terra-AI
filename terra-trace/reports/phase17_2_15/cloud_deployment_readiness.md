# CLOUD DEPLOYMENT READINESS AUDIT
**Phase:** 17.2.15  
**Project:** Terra AI / Terra Trace  
**Repository:** `D:\Terra_ai\terra-trace`  
**Target Environment:** Google Cloud Platform (GCP) Staging

---

## 1. Executive Summary

This audit assesses the deployment readiness of Terra Trace for Google Cloud Platform staging. While the core application code, Docker containerization, health endpoints, and database triggers are functionally sound, a critical infrastructure incompatibility exists: **Google Cloud SQL does not currently support PostgreSQL 18.6 GA, and its managed pgvector extension version lags behind local staging (pgvector 0.8.6)**.

---

## 2. Infrastructure Incompatibility Analysis

### 2.1 PostgreSQL 18.6 vs Google Cloud SQL
- **Local Staging Environment:** PostgreSQL 18.6 on port 2402 with `pgvector 0.8.6`.
- **GCP Cloud SQL GA Support:**
  - PostgreSQL 16 (GA)
  - PostgreSQL 17 (Preview / Initial GA depending on region)
  - PostgreSQL 18: **Not available** on managed Cloud SQL.
- **pgvector Version Lag:** Managed Cloud SQL typically packages `pgvector 0.5.1` or `0.7.x`. Features and index structures from pgvector 0.8.6 (e.g., iterative HNSW scan optimizations, vector indexing flags) must be verified for backward compatibility.

### 2.2 Technical Options for Staging

| Option | Architecture | Pros | Cons / Risks |
| :--- | :--- | :--- | :--- |
| **Option A (Recommended)** | **Cloud SQL PostgreSQL 17** | Fully managed, automated backups, High Availability (HA), native Secret Manager & IAM integration. | Requires executing migration regression tests on PG 17 with pgvector 0.7.x before provisioning. |
| **Option B** | **Containerized PostgreSQL 18.6 on Compute Engine VM** | Exact match with local PG 18.6 + pgvector 0.8.6. | Unmanaged: manual backup automation, manual disk scaling, higher operational overhead. |
| **Option C** | **Cloud Run + Cloud SQL PG 17** | Serverless compute scaling to zero, low idle cost. | Cold starts, VPC Serverless Connector required. |

---

## 3. Container & Service Readiness

### 3.1 Docker Packaging
- **Entrypoint:** `staging_server.py` via Uvicorn.
- **Port:** Configured via `PORT` environment variable (default 8001 / Cloud Run default 8080).
- **Probes:**
  - Liveness: `GET /health/live` (lightweight process heartbeat).
  - Readiness: `GET /health/ready` (validates active DB connection, executes `SELECT 1` and queries `pg_extension` for `vector`).
  - LLM Status: `GET /health/llm` (reports provider circuit state and fallback readiness).

### 3.2 Cloud Run Readiness Checklist
- [x] Stateless application container.
- [x] Environment variable configuration supported (`DATABASE_URL`, `STAGING_BEARER_TOKEN`, `TENANT_ID`).
- [x] Graceful shutdown handling on SIGTERM.
- [!] Rate-limiting middleware required before public exposure.
- [!] Cloud Run payload limit: default 32 MB (needs enforcement at application layer to 10 MB).

---

## 4. Networking & VPC Architecture

```mermaid
flowchart TD
    User([Client / QA Auditor]) -->|HTTPS / Bearer Auth| LB[Cloud Load Balancer / Cloud Armor]
    LB -->|Internal Route| CR[Cloud Run: Terra Trace API]
    CR -->|Serverless VPC Access Connector| VPC[VPC Private Subnet]
    VPC -->|Private IP (Port 5432)| CSQL[(Cloud SQL PostgreSQL 17)]
    CR -.->|External TLS| Gemini[Google AI Gemini Live API]
    CR -.->|IAM Auth| SM[Secret Manager]
```

- **Private Service Access:** Database must have NO public IP; access must route strictly via Serverless VPC Access connector.
- **Database SSL:** `sslmode=verify-full` mandatory for staging.

---

## 5. Deployment Readiness Gate Verdict

| Gate Dimension | Status | Notes |
| :--- | :--- | :--- |
| **Containerization** | READY | Dockerfile & entrypoint validated. |
| **Health Endpoints** | READY | `/health/live`, `/health/ready`, `/health/llm` operational. |
| **Cloud SQL Compatibility** | BLOCKED | Requires migration test suite run against PG 17. |
| **Cloud Billing Authorization** | BLOCKED | Awaiting explicit owner financial approval. |
| **Staging Secrets** | BLOCKED | `GEMINI_API_KEY` pending provisioning in Secret Manager. |

**Final Recommendation:** Maintain staging code freeze; execute automated PG 17 compatibility validation script prior to any cloud provisioning request.
