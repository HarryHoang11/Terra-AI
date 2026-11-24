# Phase 17.2.14 — Risk Register & Contingency Matrix
## Operational Risk Assessment for Cloud Staging & Production Deployment

**Audit Date:** 2026-11-21  
**Auditor:** Principal Production Reliability Engineer  

---

### 1. Staging & Production Risk Assessment Matrix

| Risk ID | Risk Description | Severity | Likelihood | Mitigation Strategy | Contingency Trigger |
| :---: | :--- | :---: | :---: | :--- | :--- |
| **RSK-01** | Missing `GEMINI_API_KEY` in deployment environment | HIGH | MEDIUM | Deploy hermetic fallback provider; alert on key absence during startup health check (`/health/llm`). | Startup probe fails; deployment rolled back. |
| **RSK-02** | Cloud infrastructure cost overrun without authorization | MEDIUM | LOW | Enforce minimal Cloud Run architecture ($60.50–$83.00/mo) with budget caps and billing alerts. | Monthly spend reaches 80% of budget cap. |
| **RSK-03** | Immutable record accumulation in shared staging database | MEDIUM | MEDIUM | Mandate ephemeral test databases or unique tenant prefixes (`tenant_test_<uuid>`). | Test suite attempts illegal `DELETE` on verified record. |
| **RSK-04** | Downstream Gemini API latency spikes (>5000ms) | MEDIUM | MEDIUM | Circuit breaker sheds load after 5 consecutive timeouts; serves cached or fallback responses. | P99 API response time exceeds 2500ms over 5-minute rolling window. |
| **RSK-05** | Over-claiming 21 CFR Part 11 compliance in customer contracts | HIGH | LOW | Enforce approved standard phrasing in all marketing, API docs, and legal agreements. | Legal / compliance review flags unqualified compliance claims. |
| **RSK-06** | Cold connection pool burst latency on autoscaling | LOW | LOW | Pre-warm 8 connections on startup using `pool.wait()`; configure `min_instances=1` on Cloud Run. | Database query P95 latency exceeds 50ms. |

---

### 2. Contingency Protocols

1. **Protocol CP-01 (API Credential Invalidation):**
   - If `GEMINI_API_KEY` is revoked or rate-limited by Google Cloud, the system automatically logs a diagnostic event, flips `/health/llm` status, and seamlessly routes requests through `DeterministicMockLLMProvider` and deterministic code policy gates without crashing active client sessions.
2. **Protocol CP-02 (Database Connection Squelch):**
   - In the event of a managed database failover, `psycopg-pool` detects broken connections and discards them. Active transactions roll back cleanly, and subsequent queries reconnect automatically once the replica promotes.
3. **Protocol CP-03 (Security Incident / IDOR Detection):**
   - Any attempt to query or synthesize evidence across tenant boundaries triggers an immediate `PublicationVerdict.AUTHORIZATION_FAILED`, logs a structured security event in `audit_log_entries`, and returns HTTP 200 with publication withheld.
