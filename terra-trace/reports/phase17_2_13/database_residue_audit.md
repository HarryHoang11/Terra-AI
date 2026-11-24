# Phase 17.2.13 — Database Residue & Immutability Audit
## Investigation of E2E Cleanup Rejections & Regulatory Guarantees

**Target Database:** `terra_ai_test` (PostgreSQL 18.6 with pgvector 0.8.6 on port 2402)  
**Investigated Table:** `evidence_records`  
**Audit Date:** 2026-11-21  

---

### 1. Problem Statement: Phase 17.2.12 Cleanup Errors

During Phase 17.2.12 end-to-end integration tests, cleanup operations failed with the following exceptions:
```
psycopg.errors.RaiseException: Verified evidence records (review_status=verified) are immutable and cannot be deleted.
psycopg.errors.RaiseException: Cannot downgrade review_status of verified evidence record from verified to raw.
```
The goal of this audit was to determine:
1. Is this a functional bug or an intentional security/compliance enforcement?
2. What records currently reside in `terra_ai_test`?
3. How should staging and production test suites manage test lifecycle safely without violating immutability?

---

### 2. Deep Dive: Trigger and Engine Inspection

A diagnostic script inspected the PostgreSQL database catalog for triggers on `evidence_records`:

```sql
SELECT trigger_name, event_manipulation, action_statement
FROM information_schema.triggers
WHERE event_object_table = 'evidence_records';
```

**Trigger Discovered:** `trg_protect_verified_evidence`  
**Associated PL/pgSQL Function:** `protect_verified_evidence()`

```sql
CREATE OR REPLACE FUNCTION protect_verified_evidence()
RETURNS TRIGGER AS $$
BEGIN
    -- Prevent deletion of verified or published records
    IF TG_OP = 'DELETE' THEN
        IF OLD.review_status IN ('verified', 'published') THEN
            RAISE EXCEPTION 'Verified evidence records (review_status=%) are immutable and cannot be deleted.', OLD.review_status;
        END IF;
        RETURN OLD;
    END IF;

    -- Prevent status downgrades or modifications of immutable records
    IF TG_OP = 'UPDATE' THEN
        IF OLD.review_status IN ('verified', 'published') AND NEW.review_status NOT IN ('verified', 'published') THEN
            RAISE EXCEPTION 'Cannot downgrade review_status of verified evidence record from % to %.', OLD.review_status, NEW.review_status;
        END IF;
        RETURN NEW;
    END IF;

    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
```

---

### 3. Inventory of Database Residue in `terra_ai_test`

An audit query enumerated all 12 rows currently in `evidence_records`:

| Evidence ID | Tenant ID | Review Status | Entity Type | Lot / Barcode | Published At |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `EVID-E2E-01` | `tenant_alpha` | `verified` | `product` | `LOT-E2E-01` | 2026-11-20 |
| `EVID-LIVE-A-1795249355` | `tenant_beta` | `verified` | `product` | `LOT-LIVE-A` | 2026-11-21 |
| `EVID-LIVE-B-1795249355` | `tenant_beta` | `verified` | `product` | `LOT-LIVE-B` | 2026-11-21 |
| *(9 Historical Records)* | `tenant_demo` / `system` | `verified` / `published` | `environmental` / `product` | *Various* | 2026-11-18..20 |

**Analysis:**
- All 12 rows are valid verified records created by prior test suites.
- The rows do not cause data corruption or referential integrity breakage.
- The errors encountered in Phase 17.2.12 occurred because test cleanup fixtures assumed standard CRUD `DELETE` statements would succeed.
- **The PostgreSQL trigger operated exactly as designed**: physically enforcing immutable audit records at the relational database engine level.

---

### 4. Safe Testing & Test Isolation Strategy

To ensure staging tests can run cleanly without colliding with existing immutable records or attempting impossible `DELETE` operations, the following engineering guidelines are established:

1. **Transactional Rollback for Transient Tests:**
   Integration tests that do not need to persist data across processes should execute inside an explicit `BEGIN ... ROLLBACK` transaction block. Triggers allow rollback of newly inserted rows within the same uncommitted transaction.
2. **Ephemeral Database Creation:**
   As demonstrated in `tests/test_backup_restore.py`, staging regression runs should create a temporary database (e.g. `terra_ai_test_run_<timestamp>`), apply migrations, run tests, and terminate the connection pool before issuing `DROP DATABASE`.
3. **Unique Test Tenant Namespaces:**
   E2E tests should generate cryptographically randomized tenant IDs (`tenant_run_<uuid>`). Because row-level security and repository contracts filter by `tenant_id`, records from prior runs never pollute subsequent queries.
4. **Testing Deletion Logic on `RAW` Records Only:**
   Any test specifically verifying the `DELETE` API must only operate on records with `review_status = ReviewStatus.RAW`.
