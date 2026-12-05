# Phase 17.2.9 — Database Integrity & PostgreSQL Reliability Report

**Auditor:** PostgreSQL Reliability Engineer & Database Architect  
**Components:** Schema DDL, Triggers, Concurrency Locks, Tenant Scoping, Connection Pooling

---

## 1. Schema and DDL Conformance

The schema defined in `POSTGRES_PGVECTOR_DDL` specifies 19 columns:

```sql
CREATE TABLE IF NOT EXISTS evidence_records (
    evidence_id VARCHAR(128) PRIMARY KEY,
    source_id VARCHAR(128) NOT NULL,
    source_url TEXT,
    publisher VARCHAR(256) NOT NULL,
    entity_type VARCHAR(64) NOT NULL,
    entity_id VARCHAR(128),
    tenant_id VARCHAR(64) DEFAULT 'default',
    published_at TIMESTAMPTZ,
    fetched_at TIMESTAMPTZ NOT NULL,
    valid_from TIMESTAMPTZ,
    valid_to TIMESTAMPTZ,
    lot_or_barcode VARCHAR(128),
    geo_point JSONB,
    raw_artifact_hash VARCHAR(64) NOT NULL,
    extracted_fields JSONB DEFAULT '{}'::jsonb,
    confidence_components JSONB DEFAULT '{}'::jsonb,
    review_status VARCHAR(32) NOT NULL,
    vector_embedding vector(1536),
    created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);
```

### 1.1 Column Index Mapping Audit
Every query in `PostgresEvidenceRepository` selects columns in the exact order parsed by `_row_to_record`:
- Index 0: `evidence_id`
- Index 1: `source_id`
- Index 2: `source_url`
- Index 3: `publisher`
- Index 4: `entity_type`
- Index 5: `entity_id`
- Index 6: `published_at`
- Index 7: `fetched_at`
- Index 8: `valid_from`
- Index 9: `valid_to`
- Index 10: `lot_or_barcode`
- Index 11: `geo_point`
- Index 12: `raw_artifact_hash`
- Index 13: `extracted_fields`
- Index 14: `confidence_components`
- Index 15: `review_status`
- Index 16: `vector_embedding`
- Index 17: `created_at`
- Index 18: `tenant_id`

In vector similarity search, `cosine_dist` is appended as index 19 and unpacked with `rec = self._row_to_record(r[:-1])` and `dist = float(r[-1])`. Zero index offset bugs detected.

---

## 2. Multi-Tenant Query Scoping

Multi-tenant isolation is enforced at every SQL query boundary:

1. **Read Scoping**:
   ```sql
   AND (tenant_id = %s OR tenant_id = 'public' OR tenant_id IS NULL)
   ```
   Enforced across `get_by_id`, `get_records_by_ids`, `list_all`, `find_by_lot_or_barcode`, `find_by_entity_id`, and `search_by_vector`.
2. **Delete Scoping**:
   Queries inspect the record's owning tenant:
   ```python
   if tenant_id and rec_tenant and rec_tenant not in (tenant_id, "default", "public"):
       raise EvidenceRepositoryError(
           f"Cross-tenant deletion prohibited: cannot delete record '{evidence_id}' "
           f"belonging to tenant '{rec_tenant}' from tenant context '{tenant_id}'."
       )
   ```

---

## 3. Transaction Boundaries and Concurrency Safety

1. **Advisory Transaction Locks**:
   `cur.execute("SELECT pg_advisory_xact_lock(hashtext('evidence:' || %s));", (evidence_id,))`
   Serializes concurrent operations on the same evidence ID before obtaining row-level locks, preventing deadlocks during high-throughput writes.
2. **Row-Level Locks**:
   `SELECT review_status, tenant_id FROM evidence_records WHERE evidence_id = %s FOR UPDATE;`
   Prevents concurrent status mutation race conditions.
3. **Database-Level SQL Trigger**:
   `protect_verified_evidence()` trigger permanently aborts raw SQL DELETE or UPDATE attempts against verified records (`review_status IN ('verified', 'published')`).

---

## 4. Connection Pooling Resilience

- **Shared Connection Pools**: Managed thread-safely by `PostgresConnectionPoolManager`.
- **Credential Leak Prevention**: All connection string formatting and database exception handling pass through `sanitize_db_url()` and `sanitize_error_message()`. Passwords and embedded credentials are encrypted or masked (`***`) before being passed to logger sinks.
- **Connection Return**: Handled via Python context managers (`__enter__` / `__exit__`), ensuring connections are returned to the pool even during unhandled exceptions.
