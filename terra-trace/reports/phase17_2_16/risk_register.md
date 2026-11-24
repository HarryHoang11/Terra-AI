# RISK REGISTER & MITIGATION CONTROLS
**Phase:** 17.2.16  
**Project:** Terra AI / Terra Trace  
**Repository:** `D:\Terra_ai\terra-trace`

---

## 1. Updated Risk Evaluation Matrix

| ID | Category | Risk Description | Severity | Probability | Status | Mitigation / Contingency Control |
| :--- | :--- | :--- | :---: | :---: | :---: | :--- |
| **R-01** | Cloud Database | **Cloud SQL PostgreSQL 18 Availability**<br>Earlier reports assumed Cloud SQL only supported PG16/17. | High | Low | **RESOLVED** | Verified official GCP documentation: Cloud SQL natively supports PostgreSQL 18 with pgvector 0.8.5. Architecture Decision A confirmed. |
| **R-02** | Security / Tenancy | **Unsafe Exception Fallback in Retrieval**<br>`try...except TypeError` could bypass tenant boundaries. | Critical | Low | **RESOLVED** | Removed all unsafe fallbacks. Enforced `inspect.signature` interface checking and immediate fail-closed. 10 adversarial tests passing. |
| **R-03** | Performance | **Event Loop Queuing under Concurrency**<br>Single-worker ASGI event loop causes latency queuing under burst load. | Medium | High | **MITIGATED** | Offloaded synchronous reasoning to threadpool (`anyio.to_thread`). Documented 4-worker Uvicorn configuration. |
| **R-04** | Security | **Unbounded Request Payload DoS**<br>Large payloads could exhaust worker memory. | Medium | Low | **RESOLVED** | Enforced 10 MB maximum request payload limit in `SecurityMiddleware` (HTTP 413). |
| **R-05** | External AI | **Missing Live GEMINI_API_KEY**<br>Live Gemini calls cannot execute without key. | High | High | **MANAGED** | Hermetic fallback validated with zero errors. Inject key into GCP Secret Manager prior to live tests. |
| **R-06** | Database | **Connection Pool Sizing with Multi-Worker**<br>Multiple worker processes could exhaust DB connections. | Medium | Low | **RESOLVED** | Verified connection formula: 4 workers $\times$ 16 max pool = 64 connections, safely below PostgreSQL's `max_connections = 100`. |
| **R-07** | Data Integrity | **Accidental Deletion of Verified Evidence**<br>Rogue script attempting to delete audit records. | Critical | Low | **RESOLVED** | PL/pgSQL trigger `trg_protect_verified_evidence` cryptographically blocks SQL DELETE and status downgrade. |
