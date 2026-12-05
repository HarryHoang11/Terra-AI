# Phase 17.2.11 Database Production Readiness & PostgreSQL Audit

**Audit Target:** Terra AI / Terra Trace  
**Auditor:** Database Reliability Engineer  
**Date:** November 21, 2026  
**Status:** **PASSED / PRODUCTION READY**

---

## 1. Live PostgreSQL & pgvector Environment

The audit independently verified real PostgreSQL behavior against an active instance on local infrastructure:

```
Connection URL: postgresql://postgres:***@127.0.0.1:2402/terra_ai_test
Engine Version: PostgreSQL 18.6 on x86_64-windows, compiled by msvc-19.44.35229, 64-bit
Vector Extension: pgvector 0.8.6
Ping Status: (True, 'PostgreSQL 18.6 on x86_64-windows, compiled by msvc-19.44.35229, 64-bit', '0.8.6')
```

---

## 2. Connection Pooling Architecture & Performance

### 2.1 PostgresConnectionPool Implementation
Implemented in `services/retrieval/repository_contract.py` using a thread-safe `queue.Queue`:
- Configured defaults: `pool_min_size = 2`, `pool_max_size = 10`, `pool_timeout = 5.0s`.
- Pre-warms live database sockets at initialization.
- Sockets are validated prior to checkout (`conn.closed == 0`); dead connections are evicted and dynamically replenished.
- All connections are systematically closed on repository shutdown via `close()`.

### 2.2 Empirical Pooling Latency Measurements
- **Single-row lookup (`get_by_id`):** P50 = 0.88 ms, P95 = 1.37 ms, P99 = 11.84 ms, Mean = 1.06 ms.
- **pgvector Cosine Search (Top-5):** P50 = 3.21 ms, P95 = 4.17 ms, P99 = 4.64 ms, Mean = 3.28 ms.
- **Concurrent 8-worker throughput:** 200 queries executed across 8 threads with P50 = 4.06 ms, Mean = 16.04 ms.

---

## 3. Transaction Boundaries & Concurrency Controls

### 3.1 Row-Level Advisory Locking
To prevent race conditions during concurrent evidence ingestion and status updates:
```sql
SELECT pg_advisory_xact_lock(hashtext('evidence:' || %s));
SELECT review_status, tenant_id FROM evidence_records WHERE evidence_id = %s FOR UPDATE;
```
Advisory transaction locks serialize modifications on a per-`evidence_id` basis and release automatically upon transaction commit or rollback.

### 3.2 Verified Evidence Immutability
Records with `review_status` in `('verified', 'published')` cannot be mutated or deleted. Attempting to delete a verified record raises `EvidenceOverwriteError`. Unverified records (`RAW`) can be deleted only by their owning tenant.

### 3.3 Multi-Tenant SQL Isolation
All queries in `PostgresEvidenceRepository` enforce parameterized tenant scoping:
```sql
WHERE evidence_id = %s AND (tenant_id = %s OR tenant_id = 'public' OR tenant_id IS NULL);
```

---

## 4. Live Backup & Restore Verification

In strict adherence to the mandate that backup recovery must be proven with an actual restore test:
- **Test Suite:** `tests/test_backup_restore.py` was executed against the live PostgreSQL database.
- **Results:** All 11 tests passed in 3.73 seconds, including:
  - `test_live_backup_creates_valid_archive_and_manifest`: Generates compressed archive and SHA-256 manifest.
  - `test_live_restore_dry_run_inspects_toc`: Validates archive table of contents.
  - `test_live_end_to_end_restore_into_isolated_database`: Executes full live `pg_dump` and `pg_restore` into an isolated test database, confirming schema, tables, and records are restored with 100% data fidelity.
  - `test_restore_prohibited_databases_strictly_blocked`: Confirms safety guardrails absolutely refuse to restore into protected production databases (`terra_ai`, `learnx_ai`, `postgres`).
