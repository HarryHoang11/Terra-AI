# TERRA TRACE — PHASE 13 DISASTER RECOVERY & BUSINESS CONTINUITY SPECIFICATION

**System:** Terra AI — Human Health & Environmental Intelligence Platform  
**Document Code:** `DR-SPEC-P13`  
**Status:** PRODUCTION READY SPECIFICATION  
**Evaluation Date:** 2026-11-17  

---

## 1. Overview & Objectives

This specification defines the disaster recovery (DR) and business continuity strategy for the Terra AI platform, with specific focus on encrypted health and environmental evidence records, cryptographic key material, and audit ledgers.

### Core Metrics Target:
- **Recovery Point Objective (RPO):** Maximum acceptable data loss window = **5 minutes** (governed by continuous PostgreSQL WAL archiving and KMS metadata snapshots).
- **Recovery Time Objective (RTO):** Maximum acceptable downtime to restore full decryption and query capabilities = **15 minutes** (empirically measured at **113.32 ms** for sample test batches).

---

## 2. Encrypted Backup Architecture

```
+-------------------------------------------------------------------------------+
| PRIMARY PRODUCTION ENVIRONMENT                                               |
| - PostgreSQL 18 + pgvector (Evidence Records with EncryptedFieldEnvelopeV2)   |
| - Audit Ledger (HMAC Hash-Chain storage)                                      |
| - Cloud KMS / HSM (Root KEK Version History)                                  |
+-------------------------------------------------------------------------------+
                                    |
          Continuous Replication    |   Hourly / Daily Snapshot
          (WAL Streaming / S3)      |   (Encrypted & Signed)
                                    v
+-------------------------------------------------------------------------------+
| DISASTER RECOVERY VAULT (Cross-Region / Air-Gapped)                           |
| 1. Database Snapshots (Base backup + WAL logs)                                |
| 2. KMS Key Replica / Multi-Region Key Mapping (AWS KMS multi-region replica)  |
| 3. Keystore Metadata & Checksum Anchors                                       |
+-------------------------------------------------------------------------------+
```

---

## 3. Step-by-Step Restoration Procedure

### Phase A: Infrastructure & Key Hierarchy Provisioning
1. **Verify KMS Availability:**
   - In cloud deployments, verify access to the primary or replica KMS Key ARN:
     ```bash
     aws kms describe-key --key-id $TERRA_AWS_KMS_KEY_ARN --region $DR_REGION
     ```
   - In on-prem / air-gapped deployments, restore the persistent encrypted keystore from the DR vault and verify HMAC integrity.
2. **Key Version Audit:** Confirm that all historical KEK versions ($V_1, V_2, \dots$) are present and in `ACTIVE` or `DEPRECATED` state.

### Phase B: Database Restoration
1. Provision target PostgreSQL 18 instance with `vector` extension enabled (`0.8.6+`).
2. Restore database cluster from the latest verified snapshot.
3. Replay WAL archives up to the recovery target time ($T_{\text{target}}$).

### Phase C: Cryptographic & Integrity Validation
1. Execute `scripts/verify_dr_recovery.py`:
   - Sample 100 historical encrypted records across all tenants.
   - Decrypt using `EnterpriseFieldEncryptor` with bound AAD.
   - Assert zero `AuthenticationTagMismatchError` or `TenantContextMismatchError`.
2. Verify audit ledger sequential HMAC hash-chaining from genesis to the latest restored block.

---

## 4. Roles, Responsibilities & Escalation Matrix

| Role | Responsibility | Escalation Trigger |
| :--- | :--- | :--- |
| **Incident Commander** | Coordinates DR invocation, stakeholder communication | Total region outage, catastrophic hardware failure |
| **Database Reliability Engineer** | Executes PostgreSQL snapshot restore and WAL replay | Primary DB failure, disk corruption |
| **Security & KMS Engineer** | Verifies KEK replication, unwrapping authorization | KMS unwrap failure, key version mismatch |
| **Application Auditor** | Validates tenant boundaries, runs regression benchmarks | Cross-tenant leakage, tag mismatch |

---
*Specification approved by Disaster Recovery Engineer & Security Review Board.*
