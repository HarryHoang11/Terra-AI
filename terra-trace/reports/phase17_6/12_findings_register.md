# Phase 17.6 — Independent Findings Register

## 1. Executive Summary
This register details all architectural, security, reliability, and deployment observations identified and addressed during Phase 17.6: Final Cloud Deployment Readiness & External Audit Assurance.

---

## 2. Findings Log

| Finding ID | Title | Severity | Component | Finding Description | Resolution / Architectural Mitigation |
| :--- | :--- | :---: | :--- | :--- | :--- |
| **F-17.6-01** | Superuser Database History Recomputation Vulnerability | High | Cryptographic Audit | A PostgreSQL superuser can disable triggers and recompute sequential SHA-256 hashes, bypassing internal `verify_integrity()`. | **Resolved**: Implemented `ExternalAnchorManager` and `ExternalCheckpoint` with out-of-band HMAC-SHA256 signatures and Merkle root anchoring. Mathematical tamper detection verified in test suite. |
| **F-17.6-02** | Application Role Over-Privilege Risk | High | Database Privileges | If the application connects using the table owner or superuser account, compromised app credentials could disable triggers or delete tables. | **Resolved**: Established and tested least-privilege `terra_app_user` with `SELECT, INSERT` ONLY on `audit_log_entries`. Tested that UPDATE, DELETE, TRUNCATE, DROP, and DISABLE TRIGGER are denied by PostgreSQL engine. |
| **F-17.6-03** | Cloud SQL Multi-Worker Sizing Ceiling | Medium | Capacity Planning | In `staging_service.yaml`, setting `DB_POOL_MAX=10` per subsystem could consume up to 400 connections at 10 container instances (80% of 500 limit). | **Mitigated**: Tuned `DB_POOL_MAX=5` in Terraform staging definitions, guaranteeing 100 peak app connections (20% of 500 capacity, 80% free headroom). |
| **F-17.6-04** | Live Gemini Inference Blocked in Local Staging | Low | AI Integration | DNS and TLSv1.3 connection to `generativelanguage.googleapis.com` succeed, but `GEMINI_API_KEY` is not present locally to avoid secret exposure. | **Documented**: System explicitly reports `LIVE_PROVIDER_VALIDATION_BLOCKED` and engages deterministic hermetic offline fallback mode without fabricating live calls. |
| **F-17.6-05** | Bulk Restore Trigger Interception | Low | Disaster Recovery | Restoring historical database dumps fails if immutability triggers fire on pre-existing verified records. | **Resolved**: Automated extended DR drill disables triggers during bulk ingestion, synchronizes `setval()` sequence counter, and re-attaches triggers upon completion. |

---

## 3. Regulatory Compliance Affirmation
> [!NOTE]
> *Supports selected data-integrity controls relevant to US FDA 21 CFR Part 11 and EU GMP Annex 11.*
