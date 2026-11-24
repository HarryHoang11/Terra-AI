# Phase 17.2.15 — Database Integrity Audit
## PostgreSQL 18.6 Catalog Inspection & Engine Immutability Forensics

**Target Database:** `terra_ai_test` (`postgresql://postgres:Hoang@127.0.0.1:2402/terra_ai_test`)  
**Engine:** PostgreSQL 18.6 (Compiled Visual C++ 2022, 64-bit Windows)  
**Vector Extension:** `pgvector 0.8.6`  
**Audit Role:** Database Reliability Engineer & Security Auditor  
**Audit Date:** 2026-11-21  

---

### 1. Database Engine & Schema Verification

Catalog queries verified active database objects in schema `public`:
- **`evidence_records`:** Primary evidence store with `vector_embedding` typed as `USER-DEFINED (vector(1536))` and indexes:
  - `evidence_records_pkey` (btree unique on `evidence_id`)
  - `idx_evidence_entity` (btree on `entity_type, entity_id`)
  - `idx_evidence_lot_barcode` (btree on `lot_or_barcode`)
  - `idx_evidence_review_status` (btree on `review_status`)
  - `idx_evidence_tenant` (btree on `tenant_id`)
- **`audit_log_entries`:** Hash-chained audit trail with `sequence_number`, `prev_hash`, `payload_sha256`, and HMAC pseudonymized fields.

---

### 2. Empirical Verification of PL/pgSQL Immutability Trigger

The trigger `trg_protect_verified_evidence` attached to table `evidence_records` executes function `protect_verified_evidence()`.

An adversarial Python test suite executed direct SQL operations to confirm enforcement:

#### Test 1: Direct SQL `DELETE` on Verified Record (`EVID-E2E-01`)
```sql
DELETE FROM evidence_records WHERE evidence_id = 'EVID-E2E-01';
```
- **Engine Response:** `RaiseException`
- **Output:**
  ```
  Verified evidence records (review_status=verified) are immutable and cannot be deleted.
  CONTEXT: Hàm PL/pgSQL protect_verified_evidence() dòng 5 tại RAISE
  ```
- **Verdict:** **PASS**. Direct deletion physically blocked at engine level.

#### Test 2: Status Downgrade from `verified` to `raw`
```sql
UPDATE evidence_records SET review_status = 'raw' WHERE evidence_id = 'EVID-E2E-01';
```
- **Engine Response:** `RaiseException`
- **Output:**
  ```
  Cannot downgrade review_status of verified evidence record (id=EVID-E2E-01) from verified to raw.
  CONTEXT: Hàm PL/pgSQL protect_verified_evidence() dòng 12 tại RAISE
  ```
- **Verdict:** **PASS**. Status downgrade prohibited fail-closed.

#### Test 3: Lifecycle of `raw` Evidence Records
```sql
INSERT INTO evidence_records (evidence_id, review_status, ...) VALUES ('EVID-RAW-TEST-TEMP', 'raw', ...);
DELETE FROM evidence_records WHERE evidence_id = 'EVID-RAW-TEST-TEMP';
```
- **Engine Response:** `DELETE 1` (Committed successfully).
- **Verdict:** **PASS**. Unverified/raw test records can be cleaned up without trigger interference.

---

### 3. Safe Test Isolation Runbook for Staging

Because verified records are permanently immutable, test suites must adhere to the following isolation rules:
1. **Never issue unconditioned `DELETE FROM evidence_records`.**
2. **Use unique tenant namespaces per test run** (e.g. `tenant_run_<uuid>`). RLS and query contracts filter by tenant, preventing test data collisions.
3. **Use ephemeral test databases** for backup/restore tests (create DB $\to$ migrate $\to$ test $\to$ drop DB).
