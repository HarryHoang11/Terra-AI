# UVICORN WORKER CONFIGURATION & CONNECTION POOL SIZING
**Phase:** 17.2.16  
**Project:** Terra AI / Terra Trace  
**Repository:** `D:\Terra_ai\terra-trace`

---

## 1. Multi-Worker Sizing Formula

When deploying Uvicorn behind a load balancer or in a containerized environment (such as Google Cloud Run or GCE VM), multiple worker processes must be configured to achieve true multi-core throughput and eliminate GIL contention.

### Mathematical Connection Pool Sizing Model:
$$C_{\text{total}} = N_{\text{workers}} \times P_{\text{max\_pool\_size}} + C_{\text{admin}}$$

Where:
- $N_{\text{workers}}$: Number of Uvicorn worker processes (typically $2 \times \text{CPU cores} + 1$).
- $P_{\text{max\_pool\_size}}$: Maximum connections allocated per process pool.
- $C_{\text{admin}}$: Overhead connections reserved for migrations, admin queries, and monitoring.
- $C_{\text{total}}$: Total connections demanded from PostgreSQL.

### Parameter Verification for Terra Trace Staging:
- PostgreSQL `max_connections`: **100** (verified via `SHOW max_connections`).
- Recommended Workers ($N_{\text{workers}}$): **4**
- Recommended Process Pool Size ($P_{\text{max\_pool\_size}}$): **16** (min: 4)
- Total Maximum App Connections: $4 \times 16 = 64$ connections.
- Headroom Remaining: $100 - 64 = 36$ connections (36% buffer for monitoring and failover).

---

## 2. Recommended Production & Staging Uvicorn Command

```bash
uvicorn staging_server_instrumented:app \
    --host 0.0.0.0 \
    --port 8080 \
    --workers 4 \
    --timeout-keep-alive 30 \
    --limit-concurrency 100 \
    --backlog 2048 \
    --log-level info
```

### Configuration Breakdown:
1. `--workers 4`: Spawns 4 independent OS worker processes, providing parallel CPU evaluation across cores.
2. `--limit-concurrency 100`: Prevents memory exhaustion by applying backpressure if in-flight requests exceed capacity.
3. `--timeout-keep-alive 30`: Re-uses TCP connections from Cloud Load Balancer / reverse proxy, reducing TLS handshake latency.
4. `--backlog 2048`: Ensures burst traffic does not encounter TCP connection drops during micro-spikes.
