# Phase 17.5 — Observability, Health Telemetry & Incident Response Runbook

## 1. Executive Summary
This document establishes the observability architecture and incident response runbooks for Terra Trace staging and production operations.

The system exposes three distinct health and readiness probes (`/health/live`, `/health/ready`, `/health/llm`) designed for Kubernetes and Cloud Run orchestration, paired with actionable remediation procedures for 6 critical failure scenarios.

---

## 2. Health & Readiness Probes Specification

```mermaid
flowchart TD
    Orchestrator[Container Orchestrator / Cloud Run]
    
    subgraph Probe Endpoints
        Liveness["/health/live (Process Heartbeat)"]
        Readiness["/health/ready (DB & Extension Check)"]
        LLMProbe["/health/llm (AI Provider & Circuit Breaker)"]
    end

    Orchestrator -->|Every 10s| Liveness
    Orchestrator -->|Every 5s| Readiness
    Orchestrator -->|On-Demand| LLMProbe

    Readiness --> CheckDB[(PostgreSQL Connection)]
    Readiness --> CheckVec[pgvector Extension]
    Readiness --> CheckPool[Pool Saturation]
```

| Probe Endpoint | Purpose | Pass Criteria | HTTP Code on Failure | Fail-Closed Impact |
| :--- | :--- | :--- | :---: | :--- |
| **`/health/live`** | Detects process lockup / deadlocks | Process responsive | `503` | Container restarted by Cloud Run |
| **`/health/ready`** | Validates database & pool checkout | DB reachable & `pgvector` active | `503` | Ingress traffic paused; no requests routed |
| **`/health/llm`** | Checks Gemini API & circuit breaker | Provider routed or offline fallback ready | `200` (Degraded) | Requests routed to hermetic offline mode |

---

## 3. Incident Response Runbooks (6 Scenarios)

### Scenario 1: Database Outage / Failover
- **Trigger:** Cloud Run `/health/ready` returns 503; logs show `OperationalError: could not connect to server`.
- **Automated Response:** Traffic automatically withheld from unavailable instances; pool attempts reconnect with exponential backoff.
- **SRE Remediation:**
  1. Inspect Cloud SQL instance status in GCP Console: `gcloud sql instances describe terra-trace-staging-db`.
  2. If failover is underway, monitor standby promotion (typical duration 30–60s).
  3. Verify connection pool recovery once instance returns to `RUNNABLE`.

### Scenario 2: Gemini API Outage / Rate Limit Breach (429)
- **Trigger:** Cloud logs alert `google.genai.errors.ClientError: 429 RESOURCE_EXHAUSTED`.
- **Automated Response:** Internal circuit breaker opens; system transitions seamlessly to hermetic offline fallback mode with deterministic reasoning.
- **SRE Remediation:**
  1. Check GCP Quotas for Gemini 2.5 Flash / Pro token consumption.
  2. Increase quota or cycle fallback API key secret.
  3. Reset circuit breaker via telemetry signal.

### Scenario 3: Audit Ledger Hash-Chain Verification Failure (Tamper Alert)
- **Trigger:** Periodic cron or auditor call to `verify_integrity()` returns `valid = False`.
- **Automated Response:** High-priority P0 security alert dispatched to Security Operations Center (SOC).
- **SRE Remediation:**
  1. Isolate the affected database instance immediately.
  2. Query `SELECT * FROM audit_log_entries ORDER BY sequence_number ASC` to identify sequence gap or digest mismatch.
  3. Cross-reference against external GCS Object Lock WORM checkpoints to determine if unauthorized DBA modification occurred.
  4. Initiate forensic root-cause analysis.

### Scenario 4: Connection Pool Exhaustion (`PoolTimeout`)
- **Trigger:** Application logs record `AuditPersistenceError: Database connection pool error (PoolTimeout)`.
- **Automated Response:** Request fails closed with HTTP 503, preserving data integrity.
- **SRE Remediation:**
  1. Check Cloud Run active container count: `gcloud run services describe terra-trace-staging`.
  2. If traffic surged, increase Cloud SQL `max_connections` or reduce `DB_POOL_MAX` per worker.

### Scenario 5: Unauthorized Cross-Tenant Access Attempt
- **Trigger:** Application logs record `Cross-tenant deletion prohibited` or security filter block.
- **Automated Response:** Immediate HTTP 401 / 403 response; request details logged to audit trail.
- **SRE Remediation:**
  1. Review client API key and tenant identifier in security logs.
  2. Revoke compromised API key immediately via `STAGING_API_KEYS` secret rotation.

### Scenario 6: Disaster Recovery Failover
- **Trigger:** Primary regional failure or catastrophic database corruption.
- **Automated Response:** DR invocation.
- **SRE Remediation:**
  1. Execute automated DR script: `python benchmarks/phase17_5/test_backup_restore_drill.py`.
  2. Verify restored database canary records and run `verify_integrity()`.
  3. Update `DATABASE_URL` environment secret on Cloud Run and re-deploy.

---

## 4. Regulatory Compliance Affirmation
> [!NOTE]
> *Supports selected data-integrity controls relevant to US FDA 21 CFR Part 11 and EU GMP Annex 11.*
