# Phase 17.6 — External Cryptographic Audit Anchoring & Superuser Threat Model Report

## 1. Executive Summary
While internal PostgreSQL triggers and cryptographic hash chaining protect audit logs from application-level manipulation, an attacker with PostgreSQL superuser (`postgres`) privileges has the technical capability to disable triggers (`ALTER TABLE DISABLE TRIGGER ALL`) and recompute sequential hashes to make `verify_integrity()` pass.

To eliminate this single point of failure, Phase 17.6 implemented and validated the **External Cryptographic Audit Anchoring Subsystem** (`packages/audit/external_anchoring.py`).

By anchoring periodic, cryptographically signed checkpoints (`ExternalCheckpoint`) to an external medium outside PostgreSQL, silent database rewriting becomes mathematically detectable.

---

## 2. Checkpoint Architecture & Chaining Mechanism

```mermaid
sequenceDiagram
    autonumber
    participant App as Application / Cron
    participant DB as PostgreSQL (audit_log_entries)
    participant AnchorMgr as ExternalAnchorManager
    participant ExternalStore as External WORM / Auditor Store
    
    App->>DB: Normal Event Appends (seq 1, 2, ... N)
    App->>AnchorMgr: create_checkpoint(backend, key_id="k_2026_v1")
    AnchorMgr->>DB: fetch_all() (Read tip_hash & all hashes)
    AnchorMgr->>AnchorMgr: Compute Merkle Root & prev_checkpoint_hash link
    AnchorMgr->>AnchorMgr: Sign Checkpoint with HMAC-SHA256
    AnchorMgr->>ExternalStore: Store ExternalCheckpoint (Immutable Object)
    
    Note over ExternalStore,DB: Independent Audit Verification
    ExternalStore->>AnchorMgr: verify_checkpoint(checkpoint, backend)
    AnchorMgr->>DB: fetch_all()
    AnchorMgr->>AnchorMgr: Authenticate HMAC Signature
    AnchorMgr->>AnchorMgr: Verify Height, Tip Hash, and Merkle Root
    alt Database Untampered
        AnchorMgr-->>ExternalStore: Checkpoint 100% VALID
    else Superuser Altered History & Recomputed DB Chain
        AnchorMgr-->>ExternalStore: TAMPER DETECTED: Historical Rewrite / Tip Mismatch!
    end
```

### Key Checkpoint Fields
- **`checkpoint_id`**: Globally unique anchor identifier (`anchor-YYYYMMDDHHMMSS-seq`).
- **`sequence_number`**: Monotonically increasing checkpoint counter.
- **`entry_count`**: Audit ledger height at the exact snapshot moment.
- **`tip_hash`**: SHA-256 digest of the top audit record.
- **`merkle_root`**: Deterministic root digest computed over all committed records.
- **`prev_checkpoint_hash`**: Cryptographic digest of checkpoint N-1, creating a secondary meta-chain of checkpoints.
- **`key_id`**: Active key identifier supporting seamless key rotation.
- **`signature`**: HMAC-SHA256 signature generated using a key inaccessible to PostgreSQL.

---

## 3. Superuser Threat Model Evaluation

| Threat Vector | Can Superuser Execute in PostgreSQL? | Detection by Internal Trigger | Detection by External Anchoring |
| :--- | :---: | :---: | :---: |
| **Modify historical row text** | Yes (via `DISABLE TRIGGER`) | ❌ Triggers bypassed | **DETECTED (SHA-256 digest mismatch)** |
| **Recompute sequential hash chain** | Yes (via scripted SQL updates) | ❌ Internal check passes! | **DETECTED (Tip hash & Merkle root mismatch)** |
| **Replace chain head** | Yes (can update latest record) | ❌ Internal check passes! | **DETECTED (Anchored tip hash mismatch)** |
| **Delete historical records (tail truncation)** | Yes (`DELETE WHERE seq > N`) | ❌ Triggers bypassed | **DETECTED (Ledger height < Checkpoint count)** |
| **Forge external checkpoint** | ❌ No (requires external key) | N/A | **REJECTED (Invalid HMAC signature)** |
| **Rewrite external checkpoints** | ❌ No (stored on WORM storage) | N/A | **PREVENTED (GCS Object Lock WORM retention)** |

---

## 4. Empirical Test Verification
In `tests/phase17_6/test_audit_anchoring.py`:
- **6 / 6 tests PASSED**.
- **`test_superuser_historical_rewrite_detected_by_anchor`**: Simulated a rogue DBA who modified row 2 from *"Quality check: PASSED"* to *"Quality check: FAILED_OVERRIDDEN"*, disabled triggers, and recomputed hashes for rows 2 and 3. Internal `verify_integrity()` passed, but `verify_checkpoint()` immediately flagged the fraud:
  `Historical rewrite detected! Tip hash mismatch at height 3`.
- **`test_key_rotation_continuity`**: Verified rotation from `k_2026_v1` to `k_2027_v2` without breaking audit verification history.

---

## 5. Regulatory Compliance Affirmation
> [!NOTE]
> *Supports selected data-integrity controls relevant to US FDA 21 CFR Part 11 and EU GMP Annex 11.*
