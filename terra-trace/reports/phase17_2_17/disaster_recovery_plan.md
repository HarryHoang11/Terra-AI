# Phase 17.2.17 — Disaster Recovery & Business Continuity Plan

## 1. Executive Summary

This Disaster Recovery (DR) plan outlines procedures to restore Terra Trace operational integrity following regional cloud outages, catastrophic data corruption, or compromised deployment credentials.

- **Recovery Point Objective (RPO):** 0 seconds (RPO=0) for database state via synchronous replication; $\le 5$ minutes for automated backups.
- **Recovery Time Objective (RTO):** $\le 15$ minutes for full service restoration.

---

## 2. Backup & Snapshot Architecture

### 2.1 Automated Cloud SQL Backups
- **Continuous WAL Archiving:** Point-in-time recovery (PITR) enabled with 7-day retention window.
- **Daily Automated Storage Snapshots:** Scheduled at 02:00 UTC with geo-redundant copy to secondary region (`asia-east1`).
- **Cryptographic Immobility:** Immutable audit ledger hashes are validated against separate storage bucket audit snapshots.

### 2.2 Backup Restoration Procedure
To restore from PITR to a specific timestamp $T_{\text{target}}$:
```bash
gcloud sql instances clone terra-sql-primary terra-sql-restored \
    --restore-time="2026-11-21T12:00:00Z" \
    --project=terra-ai-prod
```

---

## 3. Disaster Scenarios & Failover Procedures

### Scenario A: Cloud SQL Regional Master Failure
1. Cloud SQL High Availability automatically initiates zero-downtime failover to the standby replica within the secondary zone.
2. Cloud SQL Auth Proxy automatically redirects container database connections to the new primary within 30–60 seconds.
3. Applications retry transient failed transactions using built-in exponential backoff.

### Scenario B: Cloud Run Regional Outage (`asia-southeast1`)
1. Traffic routing is managed by Google Cloud External Application Load Balancer.
2. A secondary Cloud Run service pre-provisioned in `asia-east1` is activated.
3. Multi-region backend service shifts 100% of global HTTP traffic to `asia-east1`.
4. RTO: $< 5$ minutes.

---

## 4. Disaster Recovery Testing Cadence
- **Semi-Annual Tabletop Exercise:** Simulated regional failure and DNS cutover.
- **Quarterly PITR Restoration Drill:** Restore backup to isolated test instance and run Phase 17.2.17 verification tests to prove schema and data integrity.
