# Phase 17.2.17 — Operational Runbook & Incident Management Guide

## 1. Overview

This runbook establishes standard operating procedures (SOPs) for site reliability engineers (SREs), system operators, and on-call engineers responsible for Terra Trace staging and production environments.

---

## 2. Standard Service Lifecycle Operations

### 2.1 Starting / Restarting Service
- **Cloud Run (Rolling Restart):**
  ```bash
  gcloud run services update terra-trace-staging --region=asia-southeast1 --update-env-vars="RESTART_TRIGGER=$(date +%s)"
  ```
- **Local / Bare-Metal Staging:**
  ```powershell
  python scratch/staging_server_instrumented.py --port 8001
  ```

### 2.2 Health Check Diagnostic
Execute the 3-tier health check:
1. **Liveness Probe:**
   `curl -f http://127.0.0.1:8001/health/live` $\rightarrow$ Expect `{"status": "UP"}`
2. **Readiness Probe:**
   `curl -f http://127.0.0.1:8001/health/ready` $\rightarrow$ Expect `{"status": "READY", "database": "postgresql-18.6", "pgvector": "0.8.6"}`
3. **LLM Connectivity Probe:**
   `curl -f http://127.0.0.1:8001/health/llm` $\rightarrow$ Expect `{"circuit_breaker": "CLOSED"}`

---

## 3. Incident Triage & Troubleshooting Procedures

### Incident 1: Database Connection Pool Exhaustion (`PoolTimeout` / `Too Many Connections`)
- **Symptoms:** High HTTP 503 response rate, log entries containing `psycopg_pool.PoolTimeout`.
- **Diagnosis:** Run `SELECT count(*), state FROM pg_stat_activity GROUP BY state;`.
- **Immediate Mitigation:**
  1. Terminate idle in-transaction connections:
     ```sql
     SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE state = 'idle in transaction' AND state_change < now() - INTERVAL '5 minutes';
     ```
  2. Increase `pool_max_size` if overall database connection budget permits.

### Incident 2: Tenant Cross-Contamination Alert
- **Symptoms:** Any security finding or audit mismatch indicating a query without explicit tenant context.
- **Immediate Mitigation:**
  1. Isolate the affected tenant key immediately in ingress API gateway.
  2. Inspect audit ledger: `SELECT * FROM audit_ledger WHERE metadata->>'tenant_id' = 'compromised_tenant';`.
  3. Verify that the fail-closed code path in `repository_contract.py` is actively rejecting empty or whitespace tenant contexts.

### Incident 3: Gemini API Quota Exhaustion (`RESOURCE_EXHAUSTED` / HTTP 429)
- **Symptoms:** External API latency spikes, circuit breaker transition to `OPEN`.
- **Immediate Mitigation:**
  1. Circuit breaker automatically falls back to `HermeticOfflineProvider`.
  2. Verify offline fallback reasoning via `/health/llm`.
  3. Request quota elevation in Google Cloud Console if traffic increase is legitimate.
