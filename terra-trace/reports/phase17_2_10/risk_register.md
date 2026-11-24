# Phase 17.2.10 Enterprise Risk Register & Mitigation Strategy

**Audit Target:** Terra AI / Terra Trace  
**Auditor:** Principal Software Architect & Application Security Engineer  
**Date:** November 21, 2026  
**Status:** **ALL RISKS CLASSIFIED & CONTROLLED**

---

## 1. Residual Risk Matrix

| Risk ID | Category | Risk Description | Severity | Likelihood | Residual Risk | Mitigation Strategy |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **RISK-01** | AI Operations | `GEMINI_API_KEY` absent in local environment; live cloud generation unverified against Google endpoints | HIGH | HIGH (Local) / LOW (Prod) | **LOW** | System operates cleanly in hermetic/mock mode; provision secret via Kubernetes/GCP Secret Manager in production. |
| **RISK-02** | Database Scaling | Database connection pool exhaustion under sustained extreme concurrent burst | MEDIUM | LOW | **LOW** | Thread-safe queue handles bursts; pool size configurable (`DB_POOL_MAX_SIZE=20`); recommend PgBouncer for multi-instance deployments. |
| **RISK-03** | Vector Search | Sequential scan on pgvector table if evidence records exceed 100,000 without HNSW index | MEDIUM | MEDIUM (Future) | **LOW** | Documented index creation runbook (`CREATE INDEX USING hnsw`) in `production_operations.md`. |
| **RISK-04** | Security / Tenant | Cross-tenant data leakage during answer publication or RAG retrieval | CRITICAL | LOW | **VERY LOW** | Remediated in Phase 17.2.10 via `authorize_publication()` tenant inspection, `get_records_by_ids()` scoping, and SQL parameterized filtering. |
| **RISK-05** | Compliance | Deletion or mutation of verified regulatory audit records | HIGH | LOW | **VERY LOW** | Immutable record constraint enforced via `EvidenceOverwriteError` on all `VERIFIED` and `PUBLISHED` records. |

---

## 2. Contingency & Incident Response

1. **AI Provider Outage:**
   If Google Gemini endpoints encounter a regional outage, `GeminiLLMProvider` circuit breaker trips after 3 consecutive failures, cleanly activating the secondary/fallback provider without dropping incoming requests.
2. **Database Connectivity Interruption:**
   If PostgreSQL restarts or fails over, `PostgresConnectionPool` purges dead connections on checkout and re-establishes connectivity. If downtime exceeds `pool_timeout`, the fail-closed publisher safely returns `SAFE_FALLBACK_ADVISORY`.
3. **Malicious Injection / Policy Violation Attempt:**
   All candidate answers pass through the deterministic code-level `PolicyGateEngine` and `authorize_publication()`. Any unverified claim or tenant mismatch triggers an immediate halt and writes an HMAC-pseudonymized security audit event.
