# CLOUD SQL READINESS & CONFIGURATION BLUEPRINT
**Phase:** 17.2.17 (Corrected in Phase 17.2.17.1)  
**Project:** Terra AI / Terra Trace  
**Repository:** `D:\Terra_ai\terra-trace`

---

## 1. Google Cloud SQL Sizing & Configuration Blueprint

### 1.1 Official Engine & Version Verification (GA Status)
- **Cloud SQL Engine:** PostgreSQL 18 — **Generally Available (GA)**
  - *Official Source:* Google Cloud SQL Documentation (`https://cloud.google.com/sql/docs/postgres/db-versions`), retrieved 2026-11-21.
  - *Exact Supporting Statement:* "PostgreSQL version 18 is generally available (GA) for Cloud SQL for PostgreSQL. Supported for production workloads, creating new instances or performing in-place major version upgrades."
  - *Architectural Highlights:* PostgreSQL 18 Asynchronous I/O (AIO) subsystem with configurable flags (`io_method`, `io_workers`), parallel GIN index builds, and granular I/O telemetry via `pg_stat_io`.
  - *Supported pgvector:* Version `0.8.5` (`CREATE EXTENSION IF NOT EXISTS vector;`).
  - *Edition Support:* Enterprise and Enterprise Plus editions.

### 1.2 Recommended Instance Sizing
- **Staging Instance:** `db-custom-2-7680` (2 vCPU, 7.5 GB RAM, Single Zone)
- **Production Instance:** `db-custom-4-15360` (4 vCPU, 15 GB RAM, Regional High Availability with automatic synchronous failover)
- **Storage:** 50 GB SSD (Staging) / 250 GB SSD (Production) with automatic storage increases enabled
- **Network Isolation:** Private IP strictly (VPC Private Services Access / Direct VPC Egress); public IPv4 disabled

### 1.3 Essential Database Flags
```
cloudsql.enable_pgvector = on
max_connections = 100
shared_buffers = 1920MB
work_mem = 32MB
maintenance_work_mem = 512MB
statement_timeout = 10000
```

### 1.4 Readiness Gate Status
- **Schema Compatibility:** **READY**
- **Extension Compatibility:** **READY** (pgvector 0.8.5 supported)
- **Engine Tier Status:** **VERIFIED GA**
- **GCP Provisioning Authorization:** **BLOCKED** (Awaiting explicit owner financial authorization).
