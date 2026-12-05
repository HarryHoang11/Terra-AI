# Phase 17.5 — Cloud SQL Resilience, Connection Pooling & High Availability Report

## 1. Executive Summary
This report analyzes Google Cloud SQL PostgreSQL deployment readiness, focusing on connection pool budgeting, multi-worker scaling limits, failover mechanics, and high availability (HA).

Our architecture budget proves that Terra Trace's bounded connection pooling scales cleanly to 10 Cloud Run container instances without exceeding Cloud SQL's connection thresholds.

---

## 2. Multi-Worker Connection Budget & Capacity Model

In staging and production, Terra Trace runs inside containerized environments via Uvicorn:
- **Container Entrypoint:** `uvicorn apps.staging_app:app --host 0.0.0.0 --port 8080 --workers 2`
- **Subsystem Connection Pools Per Worker Process:**
  - `evidence_records` Repository: `pool_min = 2, pool_max = 5`
  - `audit_log_entries` Logger: `pool_min = 2, pool_max = 5`
- **Total Connections Per Worker:** 10 connections.
- **Total Connections Per Container Instance (2 workers):** 20 connections.

### Cloud SQL Connection Allocation Table

| Scale Tier | Cloud Run Instances | Total Uvicorn Workers | Total DB Connections (Pool Max) | Cloud SQL Instance Size | Max Connections Limit | Cloud SQL Headroom (%) |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Baseline** | 1 instance | 2 workers | 20 | `db-custom-2-7680` | 500 | **96.0% Headroom** |
| **Moderate** | 3 instances | 6 workers | 60 | `db-custom-2-7680` | 500 | **88.0% Headroom** |
| **Peak Staging** | 5 instances | 10 workers | 100 | `db-custom-2-7680` | 500 | **80.0% Headroom** |
| **Maximum Autoscale** | 10 instances | 20 workers | 200 | `db-custom-4-15360` | 1,000 | **80.0% Headroom** |

> [!TIP]
> Under maximum autoscaling of 10 Cloud Run containers, total application connections peak at 200, consuming only 40% of a 2-vCPU Cloud SQL instance (500 connections) and 20% of a 4-vCPU instance (1,000 connections). No external connection pooler (such as PgBouncer) is required for staging.

---

## 3. High Availability (HA) & Failover Mechanics

```mermaid
flowchart LR
    App[Cloud Run App Instances] -->|Cloud SQL Auth Proxy / Private IP| LB[Google Cloud SQL Virtual IP]
    
    subgraph Regional High Availability
        LB --> Primary[(Primary Instance: Zone A)]
        Primary -.->|Synchronous WAL Replication| Standby[(Standby Instance: Zone B)]
    end

    Primary -->|Automated Failover on Outage| Standby
```

1. **Regional Availability:** Multi-zone Cloud SQL instances automatically replicate WAL logs synchronously to a standby instance in another zone.
2. **Failover Duration:** Automated failovers typically complete in 30–60 seconds.
3. **Application Reconnection:** Terra Trace's `psycopg_pool` handles transient connection drops gracefully:
   - When connections drop during failover, workers encounter `OperationalError` / `PoolTimeout`.
   - The `/health/ready` probe fails closed (returning 503) during the outage.
   - Once the standby promotes, the connection pool automatically reconnects without requiring container restarts.

---

## 4. Regulatory Compliance Affirmation
> [!NOTE]
> *Supports selected data-integrity controls relevant to US FDA 21 CFR Part 11 and EU GMP Annex 11.*
