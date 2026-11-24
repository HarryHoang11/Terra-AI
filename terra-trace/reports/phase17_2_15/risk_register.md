# RISK REGISTER & MITIGATION CONTROLS
**Phase:** 17.2.15  
**Project:** Terra AI / Terra Trace  
**Repository:** `D:\Terra_ai\terra-trace`

---

## 1. Risk Evaluation Matrix

Risks are categorized by Severity (Critical, High, Medium, Low) and Probability (High, Medium, Low), with clear ownership and contingency procedures.

| ID | Category | Risk Description | Severity | Probability | Status | Mitigation / Contingency Control |
| :--- | :--- | :--- | :---: | :---: | :---: | :--- |
| **R-01** | Infrastructure | **Cloud SQL PostgreSQL 18.6 Incompatibility**<br>Managed Cloud SQL supports PG 16 and 17, but PG 18 is not GA. `pgvector` version is older (0.7.x vs 0.8.6). | High | High | OPEN | Test schema compatibility against PG 17 prior to provisioning, or use containerized PG 18 on GCE VM. |
| **R-02** | AI / External | **Missing Live GEMINI_API_KEY in Staging Environment**<br>Live Gemini calls cannot be executed without key. | High | High | MANAGED | System successfully falls back to hermetic deterministic mode; inject key into GCP Secret Manager prior to live tests. |
| **R-03** | Performance | **Single-Worker Event Loop Concurrency Bottleneck**<br>Under 8 concurrent requests, latency increases from 70 ms to 667 ms due to sequential CPU tasks in single ASGI worker. | Medium | High | OPEN | Deploy Uvicorn with `--workers 4` or configure Cloud Run autoscaling with concurrency limit of 10. |
| **R-04** | Security | **Absence of Staging Rate Limiter & Body Limit**<br>FastAPI staging server lacks built-in request rate limiting and max body size filter. | Medium | Medium | OPEN | Add `slowapi` middleware (60 req/min) and 10 MB payload limit in `staging_server.py`. |
| **R-05** | Database | **Connection Pool Exhaustion under Burst**<br>AsyncPG connection pool could exhaust under high burst concurrent queries. | Medium | Low | MITIGATED | Connection pool max size bounded to 20; idle connection timeout set to 60s; fail-closed handling verified. |
| **R-06** | Data Integrity | **Accidental Deletion of Verified Evidence**<br>Test cleanup or rogue scripts attempting to delete verified records. | Critical | Low | RESOLVED | PL/pgSQL trigger `trg_protect_verified_evidence` cryptographically blocks SQL DELETE and status downgrade. |
| **R-07** | Tenancy | **Cross-Tenant Fallback Retrieval Leakage**<br>Query expansion during adaptive replanning omitted `tenant_id`. | High | Low | RESOLVED | Remediated in `packages/orchestrator/adaptive_reasoning.py` and regression tested in `test_production_security_independent.py`. |
