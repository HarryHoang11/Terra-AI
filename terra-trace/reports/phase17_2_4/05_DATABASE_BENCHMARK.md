# Phase 17.2.4 — Report 05: PostgreSQL Database Micro-Benchmark Results

## Executive Summary

- **Subject:** 100-Iteration Comparative Database Micro-Benchmark
- **Target:** PostgreSQL 18.6 / pgvector 0.8.6 on port 2402 (`127.0.0.1:2402/terra_ai_test`)
- **Direct vs Pooled Mode Speedup:** **Up to 348.3x on SQL Execution, 117.8x on End-to-End Retrieval**
- **Raw Benchmark Artifact:** `terra-trace/reports/phase17_2_4/benchmark_pooling_results.json`

---

## 1. Benchmark Methodology

We executed an independent 100-iteration micro-benchmark comparing:
1. **Direct Connection Mode:** `psycopg.connect` established per operation and closed immediately.
2. **Pooled Connection Mode:** `PostgresConnectionPoolManager` with `min_size=2`, `max_size=10`.

Five operational dimensions were timed using high-resolution monotonic clocks (`time.perf_counter`):
1. Connection Acquisition
2. Raw SQL Execution (`SELECT 1;`)
3. Vector Similarity Search (`<=>` 1536-dimensional cosine distance)
4. Result Mapping & Deserialization
5. End-to-End Repository Retrieval (`get_by_id` / `find_by_id`)

---

## 2. Quantitative Results & Comparison Matrix

All timings reported in milliseconds (ms) over 100 iterations (1,000 iterations for result mapping):

| Metric | Direct Mean | Direct P50 | Direct P95 | Pooled Mean | Pooled P50 | Pooled P95 | P95 Speedup |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Connection Acquisition** | 95.87 ms | 72.34 ms | 185.81 ms | 0.86 ms | **0.01 ms** | **0.01 ms** | **20,645.0x** |
| **Raw SQL (SELECT 1)** | 85.34 ms | 67.74 ms | 176.95 ms | 0.34 ms | **0.30 ms** | **0.51 ms** | **348.3x** |
| **Vector Search (1536-dim)** | 100.70 ms | 83.22 ms | 195.40 ms | 5.38 ms | **5.02 ms** | **9.47 ms** | **20.6x** |
| **End-to-End find_by_id** | 103.34 ms | 80.62 ms | 193.54 ms | 1.04 ms | **0.96 ms** | **1.64 ms** | **117.8x** |

### Additional Serialization Metrics
- **Result Mapping Deserialization (1,000 iterations):**
  - Mean: 0.010 ms
  - P50: 0.009 ms
  - P95: 0.013 ms
  - P99: 0.022 ms

---

## 3. PostgreSQL Backend Connection Accounting

Active backend connections were monitored directly via `pg_stat_activity`:
- **Initial Baseline Backend Connections:** 1
- **Peak During Pooled Execution:** 4 (within configured pool bounds `min_size=2`, `max_size=10`)
- **After Clean Pool Shutdown:** 1
- **Error Count Across 100 Iterations:** **0 errors (100% success rate)**

---

## 4. Key Performance Insights

1. **Elimination of Connection Overhead:** In direct mode, TCP connection establishment dominated total latency (~72–85ms per query). In pooled mode, connection acquisition dropped to 0.01ms (cache-line hit).
2. **Sub-Millisecond Query Latency:** With pooling active, simple queries complete in ~0.30ms, and complete end-to-end entity retrieval and Pydantic validation finish in ~0.96ms.
3. **Vector Distance Math Efficiency:** Live pgvector cosine similarity search across 1536 dimensions takes ~5.0ms (P50), showing that vector compute remains fast once connection overhead is decoupled.
