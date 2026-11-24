# REMEDIATION & ACTION LOG — PHASE 17.2.18

**Project:** Terra AI / Terra Trace  
**Auditor:** Principal Software & Security Engineer  
**Date:** 2026-11-22

---

## 1. Identified Gaps & Implemented Remediations

### Remediation 1: Connection Pooling in Audit Logger (`packages/audit/storage_backend.py`)
- **Defect:** `PostgresAuditBackend` established a new TCP connection on every audit write, causing ~82 ms latency and risking connection exhaustion under load.
- **Fix:** Integrated `psycopg_pool.ConnectionPool` (`min_size=2`, `max_size=10`, `timeout=5.0s`), reducing audit write latency to 1.21 ms (98.5% improvement) while preserving ACID transaction serialization and advisory locks.
- **Verification:** 5 dedicated resilience tests passed (`test_audit_pooling_resilience.py`).

### Remediation 2: Dynamic Schema Generation & Trigger Name Compatibility
- **Defect:** Dynamic table creation previously prefixed trigger names in a way that collided with legacy test assertions expecting `trg_prevent_audit_log_modification`.
- **Fix:** Added conditional trigger and function naming logic in `get_audit_ledger_ddl()` preserving canonical names for `audit_log_entries` while supporting isolated dynamic test tables.
- **Verification:** All 13 tests in `tests/test_persistent_audit_ledger.py` passed cleanly.

### Remediation 3: Latency Discrepancy Reconciliation
- **Defect:** Apparent contradiction between reported vector search (3.79 ms) and total reasoning (1.77 ms).
- **Fix:** Performed empirical 100-iteration benchmark demonstrating that structured lot queries take the Exact Match B-Tree path (0.74 ms, bypassing vector search), while unstructured queries take the Vector Search HNSW path (2.91 ms). Fully documented in `latency_reconciliation.md`.

### Remediation 4: Adversarial Multi-Tenant Security Verification
- **Defect:** Potential vulnerability to Unicode homoglyphs, cross-tenant vector leakage, or unauthorized mutation.
- **Fix:** Developed and executed `tests/phase17_2_18/test_adversarial_tenant_security.py` covering homoglyphs, cross-tenant vector distance queries, unauthorized row deletion, and SQL injection payloads.
- **Verification:** 4 tests passed in 1.39s.
