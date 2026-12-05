# Phase 18.3 — PostgreSQL 18 & pgvector Database Integrity Report

**Database Engine:** PostgreSQL `18.6` (`127.0.0.1:2402`, `terra_ai_test`) with `pgvector 0.8.6` & `plpgsql 1.0`  
**Compliance Alignment:** *Supports selected data-integrity controls relevant to US FDA 21 CFR Part 11 and EU GMP Annex 11.*

---

## 1. Baseline Gaps Remediated

1. **Added Versioned Checksum-Verified Schema Migrator (`packages/db/migrator.py` & `db/migrations/`):**
   - `001_initial_schema.sql`: Core `evidence_records` (`vector(1536)`), `audit_log_entries`, and append-only triggers (`trg_protect_verified_evidence`, `trg_prevent_audit_log_modification`).
   - `002_hnsw_and_dedupe_indexes.sql`: Creates `idx_evidence_vector_hnsw` (`USING hnsw (vector_embedding vector_cosine_ops)`) and composite `idx_evidence_tenant_status (tenant_id, review_status)`; drops 4 duplicate legacy `audit_log_entries` indexes (`idx_audit_component`, `idx_audit_payload_sha256`, `idx_audit_request_id`, `idx_audit_timestamp`).
   - `003_tenant_rls_policies.sql`: Enables PostgreSQL Row-Level Security (`ENABLE ROW LEVEL SECURITY`) with policy `tenant_isolation_evidence` bound to `current_setting('app.current_tenant', true)`.
2. **Audit ID Replay Collision Eliminated (`packages/audit/storage_backend.py`):**
   - Salted deterministic `audit_id` digest with `prev_hash` and `secrets.token_hex(4)`, preventing `UNIQUE(audit_id)` collision when identical text/request retries execute rapidly.
3. **Least-Privilege Extension Compatibility & Identifier Guard (`services/retrieval/repository_contract.py`, `packages/audit/storage_backend.py`):**
   - `init_schema()` checks `pg_extension` before calling `CREATE EXTENSION` (allowing non-superuser roles when `vector` is pre-installed).
   - Validated audit table names via `validate_sql_identifier()` (`^[a-zA-Z_][a-zA-Z0-9_]{0,62}$`) before DDL execution.

---

## 2. Empirical Verification Results

| Check | Command | Status | Exit Code | Evidence |
|---|---|---|---|---|
| Isolated DB Migration, Drift, HNSW, RLS & 18-Thread Concurrency Tests | `python -m pytest tests/test_database_excellence_phase18.py -v` | **PASS** | `0` | `5/5` passed on disposable DB `terra_ai_p18_mig_*` (`final_pytest.log`) |
| Live `terra_ai_test` PostgreSQL Integration Suite | `python -m pytest tests/test_postgres_integration.py -v` | **PASS** | `0` | `8/8` passed (`final_pytest.log`) |
| Live DB Post-Migration Snapshot & SHA-256 Checksum Verify | `python scratch/phase18_10_collect_evidence.py` | **PASS** | `0` | `evidence/final_database_snapshot.json` |
| Enterprise Release Gate Stage 5 (Schema + Rollback) | `python scripts/release_gate.py` | **PASS** | `0` | `evidence/final_release_gate.json` (`461.8–592.4ms`) |

### Verified `terra_ai_test` Post-Migration State
- **`schema_migrations` (`3` rows):** `001` (`a24b5159...`), `002` (`26bd2f00...`), `003` (`e111bb2e...`) — checksum check: `"Verified 3 applied migrations (0 pending)."`
- **`audit_log_entries` indexes (`6` total, `0` duplicates):** `audit_log_entries_audit_id_key`, `audit_log_entries_pkey`, `idx_audit_log_entries_component`, `idx_audit_log_entries_payload_sha256`, `idx_audit_log_entries_request_id`, `idx_audit_log_entries_timestamp`.
- **`evidence_records` indexes (`7` total):** includes `idx_evidence_vector_hnsw` (`HNSW` `vector_cosine_ops`), `idx_evidence_tenant_status`, and RLS `rls_enabled: true`.
- **Remaining Limitations:** 7 legacy benchmark/privilege tables (`audit_bench_*`, `audit_priv_*`) pre-existing from Phase 17 remain untouched on `terra_ai_test` per strict non-deletion rules; staging Terraform uses `POSTGRES_15` until `POSTGRES_18` availability in Cloud SQL regional API.
