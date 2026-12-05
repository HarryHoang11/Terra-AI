# TERRA TRACE — PHASE 17.2.1: TASK 5 REPORT
## DATABASE BENCHMARK FORENSICS & REVALIDATION

**Auditor:** Database Reliability Engineer & Principal Systems Auditor  
**Date:** 2026-11-20  
**Target Artifact:** `reports/phase17_2/database_performance_data.json`  
**Database:** PostgreSQL 18.6 on `127.0.0.1:2402/terra_ai_test`  
**Extension:** pgvector (1536 dimensions)

---

### 1. Verification of the 10 Benchmark Integrity Questions

We audited the benchmark implementation and raw data against the 10 verification criteria:

| # | Benchmark Integrity Question | Forensic Verification Finding | Status |
| :- | :--- | :--- | :--- |
| **1** | Did 50 iterations actually run? | Confirmed: `sample_size = 50` across all 5 benchmarked stages. | **VERIFIED** |
| **2** | Was there warm-up? | **NO.** Iterations executed sequentially from cold start; first raw SQL execution took 14.45 ms before stabilizing at ~0.47 ms. | **NOT APPLIED** |
| **3** | Were outliers removed? | **NO.** Full distribution retained: Min, Max, P95, P99, StDev reflect raw measurements including the 14.45 ms spike. | **RETAINED** |
| **4** | Was connection reused? | Reused for Stages 2 (Raw SQL), 3 (Vector), and 4 (Mapping). New connection acquired on each call for Stages 1 and 5. | **VERIFIED** |
| **5** | Did `register_vector` run each time? | **YES.** Confirmed in `PostgresEvidenceRepository._get_connection()`: `psycopg.connect()` followed immediately by `register_vector(conn)`. | **VERIFIED** |
| **6** | Was connection acquisition measured separately? | **YES.** Stage 1 isolated TCP connect + `register_vector(conn)`: Mean 86.30 ms, P95 178.61 ms. | **VERIFIED** |
| **7** | Was SQL execution measured separately? | **YES.** Stage 2 executed `SELECT ... WHERE lot_or_barcode = %s` on pre-established connection: Mean 0.80 ms, Median 0.48 ms. | **VERIFIED** |
| **8** | Was result mapping measured separately? | **YES.** Stage 4 mapped SQL tuples to Pydantic `EvidenceRecord`: Mean 0.029 ms. | **VERIFIED** |
| **9** | Was end-to-end retrieval measured? | **YES.** Stage 5 invoked `repo.find_by_lot_or_barcode()` with fresh connection: Mean 89.10 ms, P95 181.96 ms. | **VERIFIED** |
| **10**| Was the correct database `terra_ai_test` used? | **YES.** Target port 2402, database `terra_ai_test`, table `evidence_records` verified via `EXPLAIN ANALYZE`. | **VERIFIED** |

---

### 2. Recalculated Empirical Performance Metrics ($N = 50$)

$$\text{Latency Breakdown: } \text{Total E2E (89.10 ms)} \approx T_{\text{Connect+VectorReg (86.30 ms)}} + T_{\text{SQL (0.80 ms)}} + T_{\text{Mapping (0.03 ms)}}$$

```
+---------------------------------------------------------------------------------------------------+
| Metric Stage                  | Mean (ms) | Median (ms)| P95 (ms)  | Min (ms)  | Max (ms) | StDev |
+-------------------------------+-----------+------------+-----------+-----------+----------+-------+
| 1. Connection Acquisition     | 86.30 ms  | 70.48 ms   | 178.61 ms | 64.64 ms  | 194.77 ms| 36.04 |
| 2. Raw SQL Execution (Pooled) | 0.80 ms   | 0.48 ms    | 0.82 ms   | 0.39 ms   | 14.45 ms | 1.97  |
| 3. Vector Search (1536-dim)   | 2.86 ms   | 2.59 ms    | 4.14 ms   | 2.44 ms   | 7.30 ms  | 0.78  |
| 4. Result Mapping to Pydantic | 0.03 ms   | 0.03 ms    | 0.04 ms   | 0.02 ms   | 0.13 ms  | 0.02  |
| 5. E2E Repo Call (Unpooled)   | 89.10 ms  | 72.38 ms   | 181.96 ms | 69.21 ms  | 334.75 ms| 48.25 |
+-------------------------------+-----------+------------+-----------+-----------+----------+-------+
```

#### Raw PostgreSQL `EXPLAIN ANALYZE` Evidence:
- **Index Scan on Primary Key / Lot:**
  - Planning Time: `2.653 ms`
  - Execution Time: `0.031 ms`
- **pgvector 1536-dim Cosine Distance (`<=>`):**
  - Planning Time: `0.123 ms`
  - Execution Time: `0.262 ms`

---

### 3. Formal Declaration on PgBouncer

In `reports/phase17_2/05_DATABASE_PERFORMANCE.md`, the authors recommended deploying PgBouncer to drop retrieval latency to $< 5\text{ ms}$.

As required by audit rules:
> **`PGBOUNCER PERFORMANCE IMPROVEMENT = NOT VERIFIED`**

Neither PgBouncer nor client-side connection pooling (`psycopg_pool`) has been benchmarked in this environment. While connection pooling will eliminate the 86.3 ms TCP handshake overhead, the claim of $< 5\text{ ms}$ remains an unverified projection until tested in production staging.
