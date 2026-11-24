# Phase 17.2.12 Enterprise Risk Register & Mitigation Strategy

**Audit Target:** Terra AI / Terra Trace  
**Auditor:** Principal Software Architect & Application Security Engineer  
**Date:** November 21, 2026  
**Status:** **ALL RISKS CLASSIFIED, GRADED, AND CONTROLLED**

---

## 1. Staging & Production Risk Matrix

| Risk ID | Risk Category | Description | Inherent Severity | Likelihood | Residual Risk | Applied Controls & Mitigations |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **RISK-01** | AI Operations | `GEMINI_API_KEY` absent locally; live Google Cloud generation unverified against cloud endpoints | HIGH | HIGH (Local) / LOW (Prod) | **LOW** | System operates cleanly in hermetic mode; provision key via Kubernetes/GCP Secret Manager in production. |
| **RISK-02** | Database Scaling | Cold connection pool expansion latency spike (>300ms) under burst | MEDIUM | LOW | **VERY LOW** | Solved in Phase 17.2.12: configure `DB_POOL_MIN_SIZE=8` and run `pool.wait()` on startup. |
| **RISK-03** | Vector Search | Sequential scan on pgvector table if evidence records exceed 100,000 without HNSW index | MEDIUM | MEDIUM (Future) | **LOW** | Documented index creation runbook (`CREATE INDEX USING hnsw`) in `operational_runbook.md`. |
| **RISK-04** | Multi-Tenancy | Cross-tenant data leakage during answer publication or RAG retrieval | CRITICAL | LOW | **VERY LOW** | Remediated via `authorize_publication()` tenant inspection, `get_records_by_ids()` scoping, and SQL parameterized filtering. |
| **RISK-05** | Regulatory Compliance | Deletion or mutation of verified regulatory audit records | HIGH | LOW | **ZERO** | Impossible: physically blocked by PostgreSQL trigger `protect_verified_evidence()` and application layer constraints. |

---

## 2. Contingency & Incident Triggers

1. **Gemini Outage / Rate Limit:** Circuit breaker opens after 3 consecutive failures; activates fallback provider automatically.
2. **Database Socket Interruption:** Connection pool purges dead sockets; application emits `SAFE_FALLBACK_ADVISORY` fail-closed if unreachable.
3. **Cross-Tenant Probe:** Request rejected with `AUTHORIZATION_FAILED`; security audit event logged with HMAC pseudonym.
