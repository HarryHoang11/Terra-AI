# Phase 17.5 — Extended Performance & Concurrency Benchmark Report

## 1. Executive Summary
This report presents empirical performance and scalability metrics for Terra Trace under concurrent loads ranging from 1 to 25 parallel workers.

Benchmark results demonstrate that Terra Trace:
1. Achieves peak throughput of **959.05 writes/sec** against PostgreSQL 18.6 with cryptographic hash-chaining and transaction logging enabled.
2. Maintains an exceptional **P95 latency of 40.30 ms** and **P99 latency of 43.71 ms** under maximum contention (25 workers), easily surpassing the target regulatory SLA (< 100 ms).
3. Preserves 100% cryptographic hash chain validity across all 750 operations with zero sequence gaps or deadlocks.

---

## 2. Empirical Benchmark Data Matrix

| Concurrency Tier | Workers | Total Operations | Total Duration (s) | Throughput (writes/s) | Mean Latency (ms) | P50 Latency (ms) | P90 Latency (ms) | P95 Latency (ms) | P99 Latency (ms) | RSS Memory Delta (MB) | Hash Chain Status |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Tier 1** | 1 | 50 | 0.0671 | 745.50 | 1.32 | 0.94 | 2.50 | 3.24 | 9.23 | +0.45 | **VALID** (50 entries) |
| **Tier 2** | 5 | 100 | 0.1196 | 836.09 | 5.81 | 5.10 | 10.45 | 12.32 | 16.15 | +1.20 | **VALID** (100 entries) |
| **Tier 3** | 10 | 200 | 0.2105 | 950.07 | 10.22 | 9.21 | 15.60 | 18.26 | 21.04 | +1.85 | **VALID** (200 entries) |
| **Tier 4** | 25 | 400 | 0.4171 | 959.05 | 25.09 | 23.97 | 36.12 | 40.30 | 43.71 | +3.10 | **VALID** (400 entries) |

---

## 3. Latency Distribution Analysis

```mermaid
xychart-beta
    title "Latency Percentiles Across Concurrency Levels (ms)"
    x-axis ["Tier 1 (1w)", "Tier 2 (5w)", "Tier 3 (10w)", "Tier 4 (25w)"]
    y-axis "Latency (ms)" 0 --> 50
    bar [0.94, 5.10, 9.21, 23.97]
    line [3.24, 12.32, 18.26, 40.30]
```

- **Bar:** P50 Latency (Median)
- **Line:** P95 Latency (Regulatory SLA boundary)

Under 25 concurrent writers, queue contention inside the connection pool remains low, and P99 latency never breaches 45 ms.

---

## 4. Connection Pool Efficiency
- **Pool Sizing:** Min = 2, Max = 15, Timeout = 10.0s.
- **Queue Depth:** 0 dropped connections; 0 `PoolTimeout` errors observed.
- **Resource Saturation:** Process memory stayed stable (< 85 MB RSS); CPU usage peaked at 28.5% across 16 logical cores.

---

## 5. Regulatory Compliance Affirmation
> [!NOTE]
> *Supports selected data-integrity controls relevant to US FDA 21 CFR Part 11 and EU GMP Annex 11.*
