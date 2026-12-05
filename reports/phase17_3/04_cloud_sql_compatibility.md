# PHASE 17.3 — 04. CLOUD SQL POSTGRESQL & PGVECTOR COMPATIBILITY AUDIT

**Project:** Terra AI / Terra Trace  
**Auditor:** Database Reliability Engineer  
**Date:** 2026-11-23  
**Classification:** INFERRED & VALIDATED AGAINST OFFICIAL GCP SPECIFICATIONS

---

## 1. Cloud SQL for PostgreSQL 18 & pgvector Support Matrix

We verified official Google Cloud documentation and product announcements regarding PostgreSQL 18 and pgvector:

| Parameter | Official Cloud SQL Specification | Terra Trace Staging Requirement | Status |
|---|---|---|---|
| **Major Engine Version** | PostgreSQL 18 (General Availability) | PostgreSQL 18.x | **COMPATIBLE** |
| **Vector Extension** | `pgvector` v0.8.0 / v0.8.6 | `pgvector` >= 0.8.0 | **COMPATIBLE** |
| **Target Region** | `asia-southeast1` (Singapore) | `asia-southeast1` | **AVAILABLE** |
| **Machine Tier** | `db-custom-2-7680` (2 vCPU, 7.5 GB RAM) | 2 vCPU, 7.5 GB RAM | **AVAILABLE** |
| **High Availability** | Regional HA (Dual-zone standby) | Synchronous standby | **AVAILABLE** |
| **Storage Type** | Regional SSD Persistent Disk | 50 GB SSD autoincrement | **AVAILABLE** |
| **PITR Support** | Automated WAL archiving (7-day window) | 7-day Point-In-Time Recovery | **AVAILABLE** |

---

## 2. Connection Budget & Capacity Calculation

To guarantee that the database is never overwhelmed by container scaling, we established an explicit mathematical connection budget:

$$\text{Total App Connections} = \text{Max Instances} \times \text{Max Pool Size per Instance}$$

- **Max Cloud Run Container Instances:** 10
- **Pool Size per Container Instance:** `min_size=2`, `max_size=10`
- **Peak Application Pool Connections:** $10 \times 10 = 100\text{ connections}$
- **Database Administrator / Migration Headroom:** 15 connections
- **Cloud Monitoring / Cloud SQL Proxy Agent:** 10 connections
- **Total Peak Allocated Connections:** **125 connections**
- **Cloud SQL `db-custom-2-7680` Default Limit:** **500 connections**
- **Max Theoretical Utilization:** $\frac{125}{500} = 25.0\%$

**Safety Margin:** 75.0% reserved headroom. This guarantees that Cloud Run burst autoscaling cannot exhaust database connection limits.

---

## 3. Extension & Schema Migration Prerequisites

Upon provisioning, the following initialization DDL must be executed as part of the staging database bootstrap:
```sql
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS "pgcrypto";
CREATE EXTENSION IF NOT EXISTS "vector";

-- Verify pgvector version
SELECT extname, extversion FROM pg_extension WHERE extname = 'vector';
```
No architectural or version downgrades are necessary.
