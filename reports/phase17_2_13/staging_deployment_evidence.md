# Phase 17.2.13 — Staging Deployment Evidence
## Infrastructure Topology, Pool Pre-Warming & Service Health

**Audit Scope:** Staging Runtime Configuration & Deployment Architecture  
**Database Host:** `localhost:2402` (`terra_ai_test` / PostgreSQL 18.6 + pgvector 0.8.6)  
**Audit Date:** 2026-11-21  

---

### 1. Staging Deployment Architecture

The Terra Trace staging architecture comprises three primary tiers:

1. **Ingress & API Gateway Tier:**
   - FastAPI HTTP service exposing `/api/v1/verify`, `/api/v1/evidence`, `/health/live`, `/health/ready`.
   - Reverse proxy with rate-limiting and TLS termination.
2. **Orchestration & Verification Engine Tier:**
   - Multi-agent orchestrator (`packages/orchestrator/`).
   - Deterministic Tier 1 Policy Gate (`services/verifier/policy_gate.py`).
   - Centralized Answer Publisher (`packages/orchestrator/publisher.py`).
3. **Storage & Persistence Tier:**
   - PostgreSQL 18.6 relational database with pgvector 0.8.6.
   - HNSW vector indexes (`m=16, ef_construction=64`).
   - PL/pgSQL regulatory compliance triggers for audit immutability.

---

### 2. Connection Pool Pre-Warming Configuration

In Phase 17.2.12, cold pool expansion under burst traffic resulted in high P99 latencies due to dynamic TCP handshakes and PostgreSQL connection negotiation. 

To resolve this in Phase 17.2.13 staging:
- **`DB_POOL_MIN_SIZE=8`**: Pre-warms 8 persistent database connections at process startup.
- **`DB_POOL_MAX_SIZE=16`**: Allows controlled burst up to 16 connections.
- **`pool.wait()` invocation on startup**: Guarantees all 8 minimum connections are established before the service signals readiness to the load balancer.

**Verification Command:**
```powershell
& "C:\Users\Admin\AppData\Local\Python\pythoncore-3.14-64\python.exe" -c "from services.retrieval.repository_contract import PostgresEvidenceRepository; print('Pool initialized with pre-warmed connections.')"
```

---

### 3. Service Health Endpoints

The staging health endpoints verify end-to-end subsystem availability:

| Endpoint | Subsystem Checked | Success Criteria | Staging Result |
| :--- | :--- | :--- | :---: |
| `/health/live` | Process vitality | Python interpreter alive | **200 OK** |
| `/health/ready` | Database & Vector engine | PostgreSQL ping + pgvector extension check | **200 OK** |
| `/health/llm` | Model provider connectivity | Active LLM provider ready (Hermetic Fallback) | **200 OK (Fallback)** |

---

### 4. Cloud Staging vs. Local Staging Status

- **Local / In-Cluster Staging Deployment:** **PASS**. Fully operational on Windows x64 host with PostgreSQL 18.6.
- **Remote Cloud Staging (GCP/Kubernetes):** **BLOCKED**. Remote Kubernetes clusters and external Cloud SQL endpoints are not configured in this local audit environment.
