# DATABASE MIGRATION GOVERNANCE & COMPATIBILITY — PHASE 17.2.18

**Project:** Terra AI / Terra Trace  
**Engine:** PostgreSQL 18.6 with pgvector 0.8.6  
**Policy:** Zero-Downtime Expand/Contract Migration Framework  
**Standard Compliance:** *Supports selected data-integrity controls relevant to US FDA 21 CFR Part 11 and EU GMP Annex 11.*  
**Date:** 2026-11-22

---

## 1. PostgreSQL 18 Migration Philosophy

Terra Trace utilizes PostgreSQL 18.6. In mission-critical pharmaceutical supply chain tracking, schema modifications must never lock tables or disrupt continuous audit logging. 

### Mandatory Migration Rules:
1. **Strict Idempotency:** Every migration script must be safe to re-run multiple times (`IF NOT EXISTS`, `IF EXISTS`, advisory lock protection).
2. **Zero-Lock DDL:** 
   - Never add columns with non-constant defaults without `DEFAULT` optimization.
   - Indexes must be created using `CREATE INDEX CONCURRENTLY` in production environments.
   - Constraints must be added as `NOT VALID` and subsequently validated via `VALIDATE CONSTRAINT`.
3. **Audit Immutability Protection:**
   - The audit log ledger (`audit_log_entries`) has an active immutability trigger (`prevent_audit_log_mutation()`).
   - DDL changes to the audit table are strictly restricted to appending new columns (with nullability). Never drop columns or alter audit data types.

---

## 2. Expand / Contract Pattern

Schema evolutions must follow a two-phase rollout:

```
[Phase 1: EXPAND]
  - Add new nullable column or new table.
  - Deploy application version N+1 that writes to both old and new columns, reading from old.
[Phase 2: BACKFILL]
  - Batch backfill historical records in non-locking chunks.
[Phase 3: TRANSITION]
  - Deploy application version N+2 that reads from new column.
[Phase 4: CONTRACT]
  - Drop deprecated column/table after full verification.
```

---

## 3. Migration Rollback Readiness

Each migration must contain an explicit, verified `down` rollback script:
- All rollback operations must be tested on staging prior to production execution.
- Rollback scripts must never drop audit history or truncate operational tables.
- If a migration cannot be safely rolled back online, it requires explicit CAB (Change Advisory Board) approval.
