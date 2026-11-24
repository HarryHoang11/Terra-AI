# DATABASE MIGRATION & RECOVERY VALIDATION
**Phase:** 17.2.17  
**Project:** Terra AI / Terra Trace  
**Repository:** `D:\Terra_ai\terra-trace`

---

## 1. Schema Migration Invariants

The database schema supports idempotency, repeatable execution, and rollback protection:

1. **Extension Invariance:**
   ```sql
   CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
   CREATE EXTENSION IF NOT EXISTS "vector";
   ```
2. **Table Schema Invariance:**
   All tables utilize `IF NOT EXISTS` constructs with typed primary keys (`evidence_id TEXT PRIMARY KEY`, `log_id TEXT PRIMARY KEY`).
3. **Trigger Invariance:**
   Trigger functions utilize `CREATE OR REPLACE FUNCTION` and triggers check for existence before drop/create.

---

## 2. Empirical Rollback & Transaction Consistency Test

Executed as part of `tests/phase17_2_17/test_failure_recovery.py::test_partial_transaction_rollback_guarantee`:
- A transaction opened, inserted an unverified record `EVID-ROLLBACK-TEMP`, and simulated a fatal mid-transaction application error.
- **Result:** PostgreSQL automatically aborted the transaction. Row counts before and after the failure were identical. Zero partial or orphan records remained.
