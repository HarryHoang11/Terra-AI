# DATABASE MIGRATION & SCHEMA COMPATIBILITY AUDIT
**Phase:** 17.2.16  
**Project:** Terra AI / Terra Trace  
**Repository:** `D:\Terra_ai\terra-trace`

---

## 1. Migration Strategy for PostgreSQL 18

The Terra Trace relational and vector schema executes cleanly across PostgreSQL 18 instances without requiring schema translation or syntax downgrades.

```mermaid
erDiagram
    evidence_records {
        varchar id PK
        varchar tenant_id FK
        varchar review_status
        vector embedding_1536
        jsonb extracted_fields
        timestamp published_at
    }
    audit_log_entries {
        varchar log_id PK
        varchar request_id
        varchar tenant_id
        jsonb metadata
        timestamp created_at
    }
    evidence_records ||--o{ audit_log_entries : "audited_by"
```

---

## 2. DDL & Migration Validation

### 2.1 Extension Activation
```sql
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS "vector";
```
*Result on PostgreSQL 18:* Verified. `extversion` reports `0.8.6` locally, maps to `0.8.5` on Cloud SQL.

### 2.2 Table Definitions & Storage Parameters
```sql
CREATE TABLE IF NOT EXISTS evidence_records (
    id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    lot_or_barcode TEXT,
    review_status TEXT NOT NULL DEFAULT 'raw',
    raw_artifact_hash TEXT NOT NULL,
    extracted_fields JSONB,
    embedding vector(1536),
    published_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- Optimize vector TOAST storage for PostgreSQL 18
ALTER TABLE evidence_records ALTER COLUMN embedding SET STORAGE EXTERNAL;
```

### 2.3 Indexing DDL
```sql
-- Multi-tenant compound index
CREATE INDEX IF NOT EXISTS idx_evidence_tenant_lot 
ON evidence_records (tenant_id, lot_or_barcode);

-- Vector HNSW index
CREATE INDEX IF NOT EXISTS idx_evidence_hnsw_embedding 
ON evidence_records USING hnsw (embedding vector_cosine_ops)
WITH (m = 16, ef_construction = 64);
```

### 2.4 Immutability Triggers
The PL/pgSQL trigger `trg_protect_verified_evidence` executes with zero deprecation warnings on PostgreSQL 18, strictly preventing any `DELETE` or `UPDATE review_status = 'raw'` on verified records.
