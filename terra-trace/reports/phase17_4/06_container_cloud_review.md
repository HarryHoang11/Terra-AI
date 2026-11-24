# PHASE 17.4 — 06. CONTAINER & CLOUD RUN ARCHITECTURAL REVIEW

**Project:** Terra AI / Terra Trace  
**Auditor:** Cloud Security Architect & SRE  
**Date:** 2026-11-23  
**Artifacts Audited:** `Dockerfile`, `deploy/staging_service.yaml`  
**Classification:** AUDITED & INFERRED

---

## 1. Container Security Review (`Dockerfile`)

- **Base Image:** `python:3.14-slim` (Minimal Debian base image with reduced attack surface).
- **Non-Root Execution:** Dedicated user `appuser` (UID 10001, GID 10001) with no login shell (`/bin/false`).
- **Secret Scrubbing:** No environment files, secrets, or certificates are copied into image layers.
- **Health Check Probe:** Configured with `curl -f http://127.0.0.1:8080/health/live`.
- **Signal Handling:** Uses `exec uvicorn ... --timeout-graceful-shutdown 30` to ensure SIGTERM cleanly notifies Uvicorn to drain connections.

---

## 2. Cloud Run Manifest Review (`deploy/staging_service.yaml`)

- **Autoscaling Bounds:**
  - `autoscaling.knative.dev/minScale: 1`: Keeps one warm standby instance to eliminate cold-start latency for regulatory health probes.
  - `autoscaling.knative.dev/maxScale: 10`: Enforces hard spending ceiling against rogue burst traffic.
- **Connection Capacity Calculation with Multi-Workers:**
  - In `Dockerfile`, `uvicorn` runs with `--workers 2`.
  - Each worker process initializes an independent `psycopg_pool` (`DB_POOL_MAX=10`).
  - Max connection utilization per container instance: $2 \times 10 = 20\text{ connections}$.
  - Peak connection count across 10 maximum container instances: $10 \times 20 = 200\text{ connections}$.
  - Cloud SQL `db-custom-2-7680` default connection limit: **500 connections**.
  - Total allocated connection utilization: $\frac{200}{500} = 40.0\%$ (safe 60.0% headroom remaining).

---

## 3. FinOps & Compute Configuration Finding

- In `staging_service.yaml`: `run.googleapis.com/cpu-throttling: "false"` is configured.
- When `minScale: 1` and `cpu-throttling: false` are combined, Google Cloud bills 2 vCPU and 2 GiB RAM 24/7 constantly.
- This configuration guarantees consistent low latency for regulatory probes, but increases baseline staging compute cost to ~$186.62/month.
- Recommendation: Present this tradeoff to the owner. If cost minimization is prioritized over instant cold-start elimination, `minScale: 0` or `cpu-throttling: true` can reduce compute to <$36/month.
