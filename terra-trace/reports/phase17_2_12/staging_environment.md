# Phase 17.2.12 Staging Environment Specification & Architecture

**Audit Target:** Terra AI / Terra Trace  
**Auditor:** DevOps Architect & Production Reliability Engineer  
**Date:** November 21, 2026  
**Status:** **STAGING CONFIGURATION VERIFIED / READY FOR ISOLATED CLUSTER**

---

## 1. Staging Architecture Overview

The staging deployment architecture for Terra AI (Terra Trace) mirrors production specifications within a securely isolated network zone:

```
[Staging Ingress / ALB]
           | (HTTPS / TLS 1.3 Termination)
           v
[Terra Trace Container Pods (FastAPI / Uvicorn Workers)]
   ├── Pre-warmed PostgresConnectionPool (min=8, max=20)
   ├── Multi-Agent Compound AI Pipeline (Router, Planner, Critic, Gate)
   └── PrivacyAuditLogger (HMAC-pseudonymized WORM log stream)
           |
           +-----------------------------+
           |                             |
           v                             v
[PostgreSQL 18.x + pgvector 0.8.x]   [Google Cloud Gemini API]
 (Isolated Staging DB Cluster)       (Live Staging Secret Key)
```

---

## 2. Staging Configuration & Environment Variables

The staging environment is governed by the following environment configuration:

```bash
# Database Configuration (Staging Cluster)
DATABASE_URL=postgresql://terra_staging_user:STAGING_PASS@db.staging.internal:5432/terra_trace_staging
DB_POOL_MIN_SIZE=8
DB_POOL_MAX_SIZE=20
DB_POOL_TIMEOUT=10.0
DB_CONNECT_TIMEOUT=5

# AI Provider Configuration
GEMINI_API_KEY=AIzaSy...STAGING_KEY
PRIMARY_MODEL=gemini-2.5-pro
FAST_MODEL=gemini-2.5-flash
EMBEDDING_MODEL=text-embedding-004
AI_CIRCUIT_BREAKER_FAIL_THRESHOLD=3
AI_CIRCUIT_BREAKER_COOLDOWN_SEC=30

# Security, Multi-Tenancy & Audit
ENCRYPTION_SECRET_KEY=32_BYTE_HEX_KEY_FOR_STAGING_HMAC
AUDIT_LOG_PATH=/var/log/terra-trace/staging_audit.log
ALLOW_PRIVATE_IP_INGESTION=false
LOG_LEVEL=INFO
```

---

## 3. Application Startup & Readiness Probing

### 3.1 Pre-Warming Lifecycle on Startup
To eliminate cold-connection latency spikes during initial worker traffic:
1. Application initialization calls `PostgresConnectionPoolManager.get_pool(db_url, min_size=8, max_size=20)`.
2. Sockets execute `pool.wait(timeout=5.0)`, guaranteeing all 8 baseline connections complete TCP handshakes and vector registration before marking the service ready.

### 3.2 Health Check Probes
- **Readiness Probe (`/health/ready`):**
  - Executes `PostgresEvidenceRepository.ping()`.
  - Verifies database socket health and pgvector extension availability.
  - Returns HTTP 200: `{"status": "ready", "pg_version": "PostgreSQL 18.6...", "vector_version": "0.8.6"}`.
  - If database is unavailable, returns HTTP 503.
- **Liveness Probe (`/health/live`):**
  - Verifies process event loop responsiveness and worker thread pool health.

---

## 4. Staging Isolation & Security Guardrails

1. **Zero Public Exposure:** The staging instance is deployed strictly within an internal VPC without public IP ingress.
2. **Dedicated Staging Database:** Uses an isolated database (`terra_trace_staging`); completely separated from development and production datasets.
3. **Secret Protection:** No staging credentials, tokens, or passwords are hardcoded in source control or written to `.env.local`.
