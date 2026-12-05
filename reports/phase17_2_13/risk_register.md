# Phase 17.2.13 — Risk Register & Contingency Matrix
## Operational Risk Assessment for Terra Trace Staging & Production

**Audit Date:** 2026-11-21  
**Auditor:** Principal Production Reliability Engineer  

---

### 1. Risk Assessment Matrix

| Risk ID | Description | Severity | Likelihood | Mitigation Strategy | Contingency Trigger |
| :---: | :--- | :---: | :---: | :--- | :--- |
| **RSK-01** | Missing `GEMINI_API_KEY` in production environment | HIGH | MEDIUM | Deploy hermetic fallback provider; alert on key absence during startup health check (`/health/llm`). | Startup check fails; automated deployment rollback triggered. |
| **RSK-02** | Accumulation of immutable test records in shared database | MEDIUM | MEDIUM | Mandate ephemeral test databases or random tenant namespaces (`tenant_test_<uuid>`). | Test suite attempts illegal `DELETE` on verified record. |
| **RSK-03** | Upstream Gemini API latency spikes (>5000ms) | MEDIUM | MEDIUM | Circuit breaker sheds load after 5 consecutive timeouts; serves cached or fallback responses. | P99 API response time exceeds 2500ms over 5-minute rolling window. |
| **RSK-04** | Over-claiming 21 CFR Part 11 compliance in customer agreements | HIGH | LOW | Enforce approved standard phrasing in all marketing, API docs, and legal terms. | Legal / compliance review flags unqualified compliance claims. |
| **RSK-05** | Database connection pool exhaustion under sudden traffic burst | MEDIUM | LOW | Configure `DB_POOL_MIN_SIZE=8`, `DB_POOL_MAX_SIZE=16`, and invoke `pool.wait()` at process initialization. | Connection acquisition latency exceeds 50ms. |
| **RSK-06** | HNSW vector index drift after bulk ingestion | LOW | LOW | Schedule periodic `REINDEX INDEX idx_evidence_embedding_hnsw` during low-traffic maintenance windows. | Vector query recall drops below 95% on golden benchmark. |

---

### 2. Contingency Protocols

1. **Protocol CP-01 (API Credential Failure):**
   - If `GEMINI_API_KEY` is invalid or revoked, system automatically logs an alert, flips `/health/llm` to 503, and falls back to deterministic heuristic validation without crashing active user sessions.
2. **Protocol CP-02 (Database Pool Exhaustion):**
   - If pool queue length exceeds 10 requests, `AnswerPublisherService` sheds non-critical retrieval tasks, queues background indexing, and prioritizes live verification queries.
3. **Protocol CP-03 (Security Violation / IDOR Detection):**
   - If an unauthorized cross-tenant query is detected, `PrivacyAuditLogger` writes an immediate security incident record and terminates the session with HTTP 403.
