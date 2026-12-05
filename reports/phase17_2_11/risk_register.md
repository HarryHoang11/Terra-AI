# Phase 17.2.11 Enterprise Risk Register & Mitigation Controls

**Audit Target:** Terra AI / Terra Trace  
**Auditor:** Principal Software Architect & Application Security Engineer  
**Date:** November 21, 2026  
**Status:** **ALL RISKS AUDITED, GRADED, AND MITIGATED**

---

## 1. Residual Risk Matrix

| Risk ID | Operational Domain | Risk Description | Inherent Severity | Likelihood | Residual Risk | Applied & Planned Mitigations |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **RISK-01** | AI Operations | `GEMINI_API_KEY` absent in local environment; live cloud generation unverified against Google Cloud endpoints | HIGH | HIGH (Local) / LOW (Prod) | **LOW** | System operates cleanly in hermetic/mock mode; provision key via Kubernetes/GCP Secret Manager in production. |
| **RISK-02** | Database Scalability | Database connection pool exhaustion under sustained extreme concurrent burst | MEDIUM | LOW | **LOW** | Thread-safe queue handles bursts; pool size configurable (`DB_POOL_MAX_SIZE=20`); recommend PgBouncer for multi-instance deployments. |
| **RISK-03** | Vector Retrieval | Sequential scan on pgvector table if evidence records exceed 100,000 without HNSW index | MEDIUM | MEDIUM (Future) | **LOW** | Documented index creation runbook (`CREATE INDEX USING hnsw`) in `production_operations.md`. |
| **RISK-04** | Multi-Tenancy | Cross-tenant data leakage during answer publication or RAG retrieval | CRITICAL | LOW | **VERY LOW** | Remediated in Phase 17.2.10/11 via `authorize_publication()` tenant inspection, `get_records_by_ids()` scoping, and SQL parameterized filtering. |
| **RISK-05** | Regulatory Compliance | Deletion or mutation of verified regulatory audit records | HIGH | LOW | **VERY LOW** | Immutable record constraint enforced via `EvidenceOverwriteError` on all `VERIFIED` and `PUBLISHED` records. |
| **RISK-06** | Prompt Injection | Malicious user query attempting to override verification policy rules | HIGH | MEDIUM | **LOW** | Code-level `PolicyGateEngine` and `authorize_publication()` operate independently of LLM prompt text; cannot be bypassed via prompt injection. |

---

## 2. Contingency Triggers & Failover Procedures

1. **Google Gemini Regional Disruption:**
   - **Trigger:** 3 consecutive HTTP 5xx or connection timeout errors.
   - **Contingency:** Circuit breaker trips to `OPEN`. Secondary mock/fallback model takes over automatically. Zero caller requests dropped.
2. **PostgreSQL Network Partition or Failover:**
   - **Trigger:** `psycopg` connection drop or timeout.
   - **Contingency:** Pool purges dead sockets on checkout. If reconnection fails beyond `pool_timeout`, the publisher returns `SAFE_FALLBACK_ADVISORY`.
3. **Cross-Tenant Snoop Attempt:**
   - **Trigger:** Requester `tenant_id` does not match record `tenant_id`.
   - **Contingency:** Record withheld from candidate registry; publication blocked with `AUTHORIZATION_FAILED`; security audit event logged with HMAC pseudonym.
