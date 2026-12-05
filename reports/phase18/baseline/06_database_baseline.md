# Phase 18.0 — Database Baseline Assessment

**Evidence:** `reports/phase18/evidence/baseline_database.json`  
**Database Engine:** `PostgreSQL 18.6` (`x86_64-windows`) on `127.0.0.1:2402`, Database: `terra_ai_test`, Connected Role: `postgres`  
**Extensions Installed:** `plpgsql 1.0`, `vector 0.8.6`

---

## 1. Schema Inventory

- **Tables (`public` schema): 9 tables**
  - Core: `evidence_records` (14 rows), `audit_log_entries` (0 rows at snapshot prior to perf run; 30 rows after perf run)
  - Orphaned temporary test/benchmark tables left behind: `audit_bench_5285c2ae` (10 rows), `audit_bench_a467cb12` (0 rows), `audit_priv_08c9aade` (1 row), `audit_priv_1c9a4dca` (0 rows), `audit_priv_475e7203` (0 rows), `audit_priv_9f4161fc` (0 rows), `audit_priv_b070e3b2` (1 row).
- **Triggers Verified Active:**
  - `evidence_records`: `trg_protect_verified_evidence` (`BEFORE UPDATE OR DELETE`)
  - All 8 audit tables: `trg_prevent_*_modification` (`BEFORE UPDATE OR DELETE`)
- **Roles:** `postgres` (super), `test_app_role` (non-super, `canlogin=true`, `bypassrls=false`), plus Supabase-style default `anon`/`authenticated`/`service_role` (all `canlogin=false`).

## 2. Database Integrity & Performance Deficiencies Found

1. **Duplicate Indexes on `audit_log_entries`:**
   4 redundant index pairs cover the exact same 4 single columns (`component`, `payload_sha256`, `request_id`, `timestamp`):
   - `idx_audit_component` == `idx_audit_log_entries_component`
   - `idx_audit_payload_sha256` == `idx_audit_log_entries_payload_sha256`
   - `idx_audit_request_id` == `idx_audit_log_entries_request_id`
   - `idx_audit_timestamp` == `idx_audit_log_entries_timestamp`
2. **Missing Vector Index on `evidence_records`:** `vector_embedding vector(1536)` has no HNSW or IVFFlat cosine index (`vector_cosine_ops`).
3. **Row-Level Security Inactive on `evidence_records`:** `rls_enabled: false`, `policies: []` despite multi-tenant `tenant_id` column.
4. **No Schema Migration Versioning Table:** No `schema_migrations` table; schema relies on imperative `init_schema()` calls (`CREATE EXTENSION IF NOT EXISTS vector`, which fails if executed by a least-privilege application role!).
5. **Audit ID Replay Collision Risk:** `storage_backend.py:527` derives `audit_id` purely from `hash(request_id:component:sanitized_text)[:16]`, which lacks uniqueness across duplicate retries for the same `request_id` (`UNIQUE(audit_id)` violation risk).
