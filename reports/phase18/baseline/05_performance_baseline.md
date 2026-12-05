# Phase 18.0 — Performance Baseline Assessment

**Evidence:** `reports/phase18/evidence/baseline_performance.json`

---

## 1. Local Staging ASGI Measurements

- **Test Script:** `scratch/phase18_0_live_probes.py` (Starlette `TestClient(app)` + live PostgreSQL 18.6 audit persistence on `127.0.0.1:2402`).
- **Cold Application Module Import (`apps.staging_app`):** `88.96 ms`
- **Health Probes:**
  - `GET /health/live`: HTTP `200` (`status: UP`)
  - `GET /health/ready`: HTTP `200` (`status: READY`, `pool: 3/10`, `pgvector: 0.8.6`)
  - `GET /health/llm`: HTTP `200` (`active_mode: HERMETIC_OFFLINE_FALLBACK`)
- **`POST /api/v1/verify` (n=30 sequential requests, local offline reasoning + live DB audit commit):**
  - Success Rate: `30/30` (`HTTP 200`)
  - `min`: `8.39 ms`
  - `p50`: `9.40 ms`
  - `p95`: `18.39 ms`
  - `max`: `137.03 ms` (cold pool connection & schema path warmup)
  - `mean`: `15.12 ms`

## 2. Baseline Performance Risks

1. Every empty-evidence query runs `AdaptiveReasoning` up to `max_replan_attempts=2` loops synchronously in threadpool before returning.
2. `evidence_records.vector_embedding` has **no HNSW or IVFFlat pgvector index**, causing sequential scans as evidence volume scales.
3. `audit_log_entries` maintains **8 indexes** (4 duplicate pairs), doubling write-amplification on audit inserts.
4. No concurrency/load stress test baseline or Prometheus/structured latency histogram export is integrated yet.
