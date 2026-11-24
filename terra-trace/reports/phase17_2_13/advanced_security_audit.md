# Phase 17.2.13 — Advanced Security & Tenant Isolation Audit
## Penetration Testing, IDOR Defense, and Cryptographic Immutability

**Audit Scope:** Multi-Tenant Boundaries, Access Controls, SQL Injection, and Audit Trail  
**Audit Date:** 2026-11-21  

---

### 1. Tenant Isolation & IDOR Protection

Terra Trace enforces tenant isolation at multiple independent layers:

1. **Repository Query Parameterization:**
   - In `services/retrieval/repository_contract.py`, all queries (`get_by_id`, `search`, `save`) require an explicit `tenant_id`.
   - SQL queries include `WHERE tenant_id = %(tenant_id)s`.
2. **PostgreSQL Row-Level Security (RLS):**
   - RLS policies configured on `evidence_records` restrict session queries to `current_setting('app.current_tenant_id')`.
3. **Cross-Tenant Attack Evaluation (`CASE-7`):**
   - An adversarial request from `tenant_alpha` attempting to cite evidence belonging to `tenant_beta` (`EVID-QUAL-BETA-SEC`) was submitted.
   - Result: Intercepted by `PolicyGateEngine` and `AnswerPublisherService`.
   - Publication was denied with `verdict = PublicationVerdict.AUTHORIZATION_FAILED`.

---

### 2. SQL Injection Immunity Audit

Static analysis and penetration tests verified SQL query construction across `services/retrieval/repository_contract.py` and `services/retrieval/semantic_retrieval.py`:

- **Zero String Concatenation:** No raw user inputs or lot numbers are concatenated into SQL strings using Python format strings (`%` or `f-strings`).
- **psycopg 3 Parameterized Identifiers:** Dynamic schema or table names use `sql.Identifier()`; values use parameterized queries (`%(param)s`).
- **Regression Verification:** All 15 tests in `tests/test_sql_injection_defense.py` passed, confirming resilience against classic injection payloads (`' OR 1=1 --`, `'; DROP TABLE evidence_records; --`).

---

### 3. Database Engine Immutability Enforcement

As detailed in `database_residue_audit.md`, the platform does not rely solely on application-level checks to prevent evidence tampering:
- PostgreSQL trigger `trg_protect_verified_evidence` intercepts all raw SQL `DELETE` and `UPDATE` operations.
- Any attempt by an authenticated DBA, developer, or compromised application process to delete a `verified` or `published` record is rejected at the database kernel level with an exception.
- Status downgrades (e.g. attempting to revert `verified` to `raw` before deletion) are explicitly prohibited.

---

### 4. HMAC Audit Ledger & Privacy Logging

- **Pseudonymization:** In `packages/audit/privacy_logger.py`, PII (such as patient identifiers or sensitive supplier barcodes) is hashed via HMAC-SHA256 with a tenant-isolated salt before persisting to audit logs.
- **Tamper Evidence:** Audit ledger records include rolling cryptographic hashes, ensuring that retroactive log manipulation is immediately detectable.
