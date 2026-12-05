# DISASTER RECOVERY & CONTINUITY VALIDATION — PHASE 17.2.18

**Project:** Terra AI / Terra Trace  
**Focus:** Local Simulation vs. Managed Cloud SQL High Availability & Point-In-Time Recovery (PITR)  
**Standard Compliance:** *Supports selected data-integrity controls relevant to US FDA 21 CFR Part 11 and EU GMP Annex 11.*  
**Date:** 2026-11-22

---

## 1. Executive Summary

Previous audit cycles identified ambiguities between local database crash simulation tests and managed Google Cloud SQL enterprise high availability (HA). This document provides an independent assessment establishing the operational boundaries, recovery metrics, and procedures for Terra Trace.

---

## 2. Recovery Metrics: Target vs Reality

| Parameter | Local Test Simulation | Cloud SQL Regional HA (Staging) | Cloud SQL Multi-Region HA (Prod) |
|---|---|---|---|
| **Architecture** | Single-instance PG 18.6 | Regional HA (Dual-zone standby) | Regional HA + Cross-region Read Replica |
| **Replication Mode** | Synchronous WAL loopback | Synchronous regional disk replication | Regional synchronous + Cross-region async |
| **Failover Trigger** | Manual container restart | Automatic health check failure | Automatic regional / Manual cross-region |
| **Failover Time (RTO)** | ~5 – 10 seconds | **60 – 120 seconds** | **60 – 120s** (Regional), **< 15 min** (DR) |
| **Data Loss (RPO)** | 0 (Local commit) | **RPO = 0** (Zero data loss within region)| **RPO = 0** (Regional), **RPO ≤ 60s** (Cross-region) |
| **Point-In-Time Recovery** | Basebackup / pg_dump | Continuous WAL archiving (7 days) | Continuous WAL archiving (30 days) |
| **PITR Granularity** | Snapshot boundary | **To the exact second** | **To the exact second** |

---

## 3. Local Test Simulation Boundaries

- Tests in `tests/phase17_2_17/test_failure_recovery.py` and `test_audit_pooling_resilience.py` validate **application-level resilience**:
  - Connection pool reconnection after connection termination.
  - Transaction rollback upon unhandled exception.
  - Read-after-write hash chain integrity after restart.
- These tests **do not prove Cloud SQL control plane failover orchestration**. They prove that the Python application layer reconnects and resumes cleanly without data corruption once the database engine recovers.

---

## 4. Cloud SQL Production Disaster Recovery Runbook

1. **Primary Instance Failure (Zone A):**
   - Cloud SQL detects zone failure via Google Cloud heartbeat.
   - Secondary instance in Zone B mounts the replicated persistent disk.
   - DNS record / Cloud SQL Proxy automatically switches IP routing to standby.
   - Terra Trace connection pool detects socket termination, purges broken sockets, and initiates new connections to the proxy within `pool_timeout` (30s).
   - RPO = 0. RTO = 60–120 seconds.
2. **Catastrophic Human Error / Data Corruption (Logical Disaster):**
   - Administrator executes PITR clone via Google Cloud Console or gcloud:
     ```bash
     gcloud sql instances clone terra-trace-prod-pg18 terra-trace-prod-restored \
       --point-in-time "2026-11-22T08:30:00.000Z"
     ```
   - Restored database is inspected and hash-chain audit ledger verified.
   - Applications re-pointed to restored instance.
