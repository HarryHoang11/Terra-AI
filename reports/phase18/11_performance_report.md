# Phase 18.8 — Performance, Scalability & Load Verification Report

**Compliance Alignment:** *Supports selected data-integrity controls relevant to US FDA 21 CFR Part 11 and EU GMP Annex 11.*

---

## 1. Benchmark Comparison: Phase 18.0 Baseline vs Phase 18.8 Post-Hardening Concurrent Load

### Baseline (`reports/phase18/evidence/baseline_performance.json`)
- **Methodology:** Single-threaded sequential `TestClient(app)` (`n=30`) against local PostgreSQL `18.6` (`127.0.0.1:2402`).
- **Cold Application Import (`apps.staging_app`):** `88.96 ms`.
- **Sequential Latency:** `min 8.39 ms`, `p50 9.40 ms`, `p95 18.39 ms`, `max 137.03 ms`, `mean 15.12 ms`, `30/30` HTTP `200`.

### Post-Hardening Concurrent Load (`reports/phase18/evidence/performance_load_p18.json`)
- **Command:** `python scratch/phase18_8_load_and_dr_benchmark.py` (executed cleanly after final code edits, Exit `0`).
- **Profile:** `8` concurrent worker threads, `120` measured `POST /api/v1/verify` requests after `5` warmup requests, full `SecurityMiddleware` constant-time auth + streaming size check + correlation ID + synchronous hash-chained PostgreSQL audit commit per request.
- **Results:**
  - **Success / Error Rate:** `120 / 120` HTTP `200`, **`0.0%` error rate**.
  - **Sustained Throughput:** **`109.81 req/s`** (`1.093 s` total elapsed).
  - **End-to-End Client Roundtrip Latency:** `min 58.06 ms`, **`p50 71.72 ms`**, **`p95 86.97 ms`**, **`p99 90.07 ms`**, `max 95.76 ms`, `mean 72.39 ms`.
  - **Internal Server Histogram (`metrics_registry` across 125 requests):**
    - Reasoning execution (`verify_reasoning_ms`): `p50 44.36 ms`, `p95 55.709 ms`, `max 138.782 ms`.
    - Durable PostgreSQL audit commit (`verify_audit_ms`): `p50 1.166 ms`, `p95 5.351 ms`, `max 10.51 ms`.
    - Handler total (`verify_total_ms`): `p50 47.847 ms`, `p95 60.844 ms`.

### Pytest In-Process Performance Regression Gate (`tests/phase17_3/test_staging_app_integration.py::test_http_performance_benchmark`)
- **Status:** **PASS** (Exit `0`, SLA `p95 < 100.0 ms` satisfied inside full pytest run in `1.07 s` total test duration, `evidence/final_pytest.log`).

---

## 2. Database & Scalability Optimizations

- Added `idx_evidence_vector_hnsw` (`HNSW` cosine distance index) and composite `idx_evidence_tenant_status` (`db/migrations/002_hnsw_and_dedupe_indexes.sql`), eliminating full table vector scans at scale.
- Dropped 4 duplicate single-column indexes on `audit_log_entries` (reducing B-tree index maintenance overhead on every append-only audit write from `10` indexes down to `6`).
- Connection budget math verified against `Dockerfile` (`--workers 2`) + `deploy/terraform/staging/main.tf` (`DB_POOL_MAX=5`, `max_scale=10`): `2 workers * 2 pools * 5 max = 20 conns/instance`, max fleet `200` connections vs Cloud SQL `500` limit.

## 3. Remaining Limitations

- Load tests measured ASGI in-process (`TestClient` -> local localhost PostgreSQL) using offline fallback reasoning (`GEMINI_API_KEY` unset); network WAN jitter and live Gemini REST latency (`~300–1500 ms` typical) are not reflected in local `86.97 ms` `p95`.
- Because `pg_advisory_xact_lock` serializes sequential hash-chain appends globally inside `audit_log_entries` (`~1.17 ms` `p50` write), single-DB audit throughput ceiling is governed by PostgreSQL transaction commit latency (`~500–850 commits/s` per DB).
