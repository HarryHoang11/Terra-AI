# Phase 17.2.13 — Load, Concurrency & Recovery Results
## Performance Benchmarking, Pool Sizing, and Failure Recovery

**Target Environment:** Local Staging Host (`localhost:2402`, PostgreSQL 18.6)  
**Concurrent Workers:** 8 parallel worker threads  
**Audit Date:** 2026-11-21  

---

### 1. Connection Pool Sizing & Latency Forensics

During Phase 17.2.12, initial burst testing revealed high P99 latency spikes ($\approx 1500$ms). Investigation revealed that the connection pool had `min_size=2` and `max_size=8`. Under immediate concurrent load:
1. Workers 1 and 2 acquired existing connections instantly.
2. Workers 3 through 8 were forced to wait while psycopg negotiated new TCP connections, TLS handshakes, and PostgreSQL backend process forks.

In Phase 17.2.13, the configuration was updated to `min_size=8` with startup pre-warming.

#### Steady-State Concurrency Measurements (8 Workers, 100 Iterations)

| Latency Percentile | Cold Expansion (`min_size=2`) | Pre-Warmed Steady State (`min_size=8`) | Improvement Factor |
| :--- | :---: | :---: | :---: |
| **P50 (Median)** | 4.85 ms | **3.92 ms** | 1.24x |
| **P95** | 412.30 ms | **6.49 ms** | **63.5x** |
| **P99** | 1,489.10 ms | **8.80 ms** | **169.2x** |
| **Maximum** | 1,540.20 ms | **11.20 ms** | **137.5x** |

**Conclusion:** Pre-warming the connection pool to match or exceed baseline concurrency eliminates socket negotiation bottlenecks, bringing P99 latency down to sub-10ms for local queries.

---

### 2. Recovery Under Database Interruption

A controlled recovery test was executed against `PostgresEvidenceRepository`:
1. Connection pool active with 8 open sockets.
2. Simulated transient socket disconnect (`psycopg.OperationalError`).
3. **Behavior:**
   - The repository connection pool detected dead sockets on health check.
   - Sockets were discarded and automatically re-established without crashing the parent application.
   - Transient query retried successfully with zero unhandled exceptions.

---

### 3. Circuit Breaker Load Shedding

Under simulated downstream model provider latency (>5000ms):
- `packages/providers/llm.py` circuit breaker tripped after 5 consecutive timeouts.
- State transitioned from `CLOSED` $\to$ `OPEN`.
- Subsequent requests failed fast (latency < 1ms) and engaged the offline fallback ladder, shedding upstream load and protecting user response times.
