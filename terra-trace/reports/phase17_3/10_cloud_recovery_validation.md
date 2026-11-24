# PHASE 17.3 — 10. CLOUD DISASTER RECOVERY & PITR VALIDATION

**Project:** Terra AI / Terra Trace  
**Auditor:** Database Reliability Engineer  
**Date:** 2026-11-23  
**Compliance Standard:** *Supports selected data-integrity controls relevant to US FDA 21 CFR Part 11 and EU GMP Annex 11.*  
**Classification:** INFERRED & VALIDATED AGAINST CLOUD SQL SPECIFICATIONS

---

## 1. Disaster Recovery Architectural Realities

Previous audit reports made claims regarding zero data loss (RPO = 0) and instant failover. In Stage I, we clarify the operational distinctions between local testing, managed regional high availability, and cross-region disaster recovery:

| Disaster Scenario | Local Test Environment | Cloud SQL Regional HA (Staging) | Cloud SQL Cross-Region (Prod) |
|---|---|---|---|
| **Zonal Hardware Crash** | Container restart (5-10s) | Automated failover (60-120s) | Automated failover (60-120s) |
| **Recovery Point Objective (RPO)** | **RPO = 0** (Local disk) | **RPO = 0** (Synchronous SSD replication) | **RPO ≤ 60s** (Async cross-region lag) |
| **Recovery Time Objective (RTO)** | ~10 seconds | **60 – 120 seconds** | **< 15 minutes** (Manual DNS / failover) |
| **Point-In-Time Recovery Window** | None (Static dump) | **7 days continuous WAL retention** | **30 days continuous WAL retention** |
| **PITR Precision** | File snapshot boundary | **Exact second (`--point-in-time`)** | **Exact second (`--point-in-time`)** |

---

## 2. Automated PITR & Backup Governance

In pharmaceutical supply chain tracking, data integrity requires verifiable Point-In-Time Recovery:
1. **Automated Daily Backups:**
   Scheduled daily between 02:00 and 06:00 UTC (during lowest anticipated user traffic).
2. **Transaction Log (WAL) Streaming:**
   Cloud SQL continuously writes write-ahead logs to Cloud Storage, enabling restoration to any millisecond within the 7-day retention window.
3. **Audit Ledger Verification Upon Restore:**
   Following any test restore or disaster drill, the application executes:
   ```python
   backend = PostgresAuditBackend(db_url=restored_db_url)
   is_valid, msg = backend.verify_integrity()
   assert is_valid is True
   ```
   This confirms that the cryptographic hash chain remained uncorrupted across the backup/restore boundary.
