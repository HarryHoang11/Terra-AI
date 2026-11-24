# Phase 17.2.15 — Performance Benchmark Independent Review
## Concurrency Methodology Audit, Latency Characterization, and Queue Scaling

**Audit Scope:** Independent Evaluation of Phase 17.2.14 Performance Claims & Live Concurrent Benchmarking  
**Harness Script:** `scratch/benchmark_concurrent_http.py`  
**Target:** Live Staging HTTP Daemon (`http://127.0.0.1:8001/api/v1/verify`)  
**Audit Date:** 2026-11-21  

---

### 1. Forensic Audit of Phase 17.2.14 Methodology

In Phase 17.2.14, a throughput of "11.2 req/sec" with P50 of 73.74 ms was reported from `scratch/benchmark_perf_http.py`.

#### Critical Auditor Disclosure:
- An inspection of `scratch/benchmark_perf_http.py` reveals:
  ```python
  for _ in range(50):
      r = client.post("/api/v1/verify", json=payload, headers=HEADERS)
  ```
- **The Phase 17.2.14 benchmark was executed SEQUENTIALLY from a single-threaded client.**
- It did **not** test concurrent multi-worker load!
- Using sequential throughput to represent concurrent staging capacity was methodologically incomplete.

---

### 2. Independent Concurrent HTTP Benchmark Execution

To establish true multi-worker performance, `scratch/benchmark_concurrent_http.py` executed 24 end-to-end verification requests across 1, 2, 4, and 8 concurrent worker threads:

| Concurrency Level | P50 (Median) | P90 | P95 | P99 | Throughput | Error Rate | Total Time |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **1 Worker (Sequential)** | **70.17 ms** | 111.59 ms | 174.19 ms | 183.47 ms | **12.20 req/s** | 0.0% | 1.97 s |
| **2 Workers** | **139.54 ms** | 252.18 ms | 258.27 ms | 258.34 ms | **11.35 req/s** | 0.0% | 2.12 s |
| **4 Workers** | **284.10 ms** | 584.77 ms | 585.01 ms | 585.94 ms | **11.28 req/s** | 0.0% | 2.13 s |
| **8 Workers** | **667.33 ms** | 841.43 ms | 844.21 ms | 909.19 ms | **11.93 req/s** | 0.0% | 2.01 s |

---

### 3. Queue Scaling & Architectural Analysis

```mermaid
xychart-beta
    title "Latency Scaling vs. Concurrency Level (Single Uvicorn Process)"
    x-axis ["1 Worker", "2 Workers", "4 Workers", "8 Workers"]
    y-axis "Latency (ms)" 0 --> 1000
    bar [70.17, 139.54, 284.10, 667.33]
    line [183.47, 258.34, 585.94, 909.19]
```

#### Why Throughput Remains Flat (~11.5–12.2 req/s) While Latency Scales Linearly:
1. **Single-Worker ASGI Process:** The local staging server runs as a single Uvicorn Python process on one CPU core.
2. **CPU-Bound Multi-Agent Pipeline:** The pipeline executes regex normalizers, critic heuristics, policy rule evaluation, and synchronous SQLite/PostgreSQL connection pool queries.
3. **Event Loop Queuing:** When 8 requests arrive simultaneously, they are queued on the single ASGI event loop. Request 1 executes in ~70ms; Request 8 waits in the queue for the preceding 7 requests to finish (~$70\text{ms} \times 8 \approx 560\text{ms}$ + execution time = ~667ms).
4. **Zero Error Rate:** Across all 96 total requests (1, 2, 4, 8 workers), **0.0% errors** occurred. The server queued and processed every request with 100% reliability.

#### Production Remediation:
In cloud staging/production:
- Run Uvicorn with multiple worker processes: `uvicorn --workers 4`.
- Cloud Run automatically distributes concurrent HTTP requests across container instances when concurrency exceeds thresholds.
