# Phase 17.2.17.1 — Database Pool Benchmark Validation & Forensics

## 1. Executive Summary

This report inspects and audits the methodology, authenticity, and data integrity of the database connection pool benchmark (`benchmark_database_pool.py`) used in Phase 17.2.17.

A validated companion benchmark ([benchmark_database_pool_validated.py](file:///D:/Terra_ai/terra-trace/benchmarks/phase17_2_17/benchmark_database_pool_validated.py)) was constructed and executed to separate synthetic assertions from genuine database metrics.

---

## 2. Forensic Inspection of `benchmark_database_pool.py`

### 2.1 Discrepancies Uncovered in Original Benchmark
1. **Query Simplicity (Synthetic vs Real):** The original script executed `SELECT 1;`. It did not execute parameterized SQL, table scans, or vector queries against `evidence_records`.
2. **Report Text vs Code Discrepancy:**
   - Report text in `connection_pool_analysis.md` claimed: *"across 1,000 queries per pool configuration under 8 concurrent client threads."*
   - Actual code in `benchmark_database_pool.py`: `total_ops = 100` and `concurrent_workers = 16`.
   - **Correction:** The original claim of 1,000 queries was inaccurate.
3. **Absence of Pool Exhaustion Testing:** The original script never tested pool timeout limits or failure under saturation.
4. **Absence of Independent Leak Detection:** The original script did not query PostgreSQL system catalogs (`pg_stat_activity`) to verify that connections returned to zero after execution.

---

## 3. Validated Benchmark Execution & Empirical Evidence

Executed via `benchmark_database_pool_validated.py` against active PostgreSQL 18.6:
- **Baseline active connections in `pg_stat_activity`:** 0
- **Operation:** Real parameterized queries (`find_by_lot_or_barcode("LOT-E2E-1", tenant_id="tenant_e2e")`) against `evidence_records` table.
- **Concurrent workers:** 16 client threads.
- **Operations:** 200 real operations per pool size.

### Validated Empirical Results

| Pool Max Size | Successful / Total | P50 Query Latency (ms) | P95 Query Latency (ms) | Real Throughput (ops/s) | Active PG Connections | Pool Stats |
|---|---|---|---|---|---|---|
| **Pool = 4** | 200 / 200 (100%) | 8.15 ms | 176.06 ms | **724.98 ops/s** | 4 | `requests_wait_ms: 3125` |
| **Pool = 8** | 200 / 200 (100%) | 9.20 ms | 115.06 ms | **845.81 ops/s** | 5 | `requests_wait_ms: 3000` |
| **Pool = 16** | 200 / 200 (100%) | 9.70 ms | 116.03 ms | **821.14 ops/s** | 3 | `requests_wait_ms: 3195` |

---

## 4. Pool Exhaustion & Connection Leakage Verification

### 4.1 Aggressive Saturation / Pool Exhaustion Test
- Configuration: `pool_max_size = 2`, `pool_timeout = 0.05s`, 8 concurrent workers executing `SELECT pg_sleep(0.1);`.
- **Result:**
  - Successful: 0
  - Timed-out / Rejected: 8
  - All 8 contending workers properly raised `psycopg_pool.PoolTimeout` exceptions. The pool cleanly prevented thread deadlock.

### 4.2 Independent Connection Leak Audit via `pg_stat_activity`
- Query: `SELECT count(*) FROM pg_stat_activity WHERE datname = 'terra_ai_test' AND pid <> pg_backend_pid();`
- Connection count before run: **0**
- Connection count during run: **3–5**
- Connection count after run + close: **0**
- **Connection Leak Delta: 0 (Zero leaks independently verified).**
