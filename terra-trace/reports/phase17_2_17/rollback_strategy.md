# Phase 17.2.17 — Rollback & Fast-Reversion Strategy

## 1. Overview

This document defines automated and manual rollback protocols for application code, container revisions, and database migrations in Terra Trace.

---

## 2. Cloud Run Instant Revision Rollback

Cloud Run retains past immutable container revisions indefinitely. If a new deployment introduces a regression or critical bug:

### 2.1 Instant Traffic Rollback Command
To immediately revert 100% of user traffic to the previous known good revision:
```bash
# List recent revisions
gcloud run revisions list --service=terra-trace-staging --region=asia-southeast1

# Route 100% traffic back to known healthy revision
gcloud run services update-traffic terra-trace-staging \
    --region=asia-southeast1 \
    --to-revisions=terra-trace-staging-00042-xyz=100
```
- **Execution Time:** $< 3$ seconds.
- **Downtime:** 0 seconds (zero dropped active TCP connections).

---

## 3. Database Migration Rollback Strategy

Database rollbacks require backward-compatible schema design. Destructive changes (`DROP COLUMN`, `RENAME TABLE`) are strictly prohibited in single-phase deployments.

### 3.1 Expand/Contract Pattern (Two-Phase Migration)
1. **Expand Phase (Release N):** Add new columns as `NULLABLE`. Deploy application code that writes to both old and new columns, reading from old.
2. **Backfill Phase:** Backfill existing rows via batch update script.
3. **Contract Phase (Release N+1):** Deploy application reading from new columns. Drop old columns only after Release N+1 is validated.

### 3.2 Downward Migration Rollback Script
For schema changes in `scripts/migrations/`:
Every migration script must have an idempotent companion rollback script:
- `V17_2_17__add_indexes.sql`
- `V17_2_17__rollback_add_indexes.sql`

Example safe index rollback:
```sql
DROP INDEX CONCURRENTLY IF EXISTS idx_evidence_records_tenant_lot;
```
Using `CONCURRENTLY` ensures dropping or adding indexes never locks the table against active writes during rollbacks.
