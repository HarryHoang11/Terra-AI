# TERRA TRACE — PHASE 13 KEY LIFECYCLE, ROTATION & RECOVERY REPORT

**Repository:** `D:\Terra_ai\terra-trace`  
**Phase:** 13  
**Authors:** Cryptography Engineer, Cloud KMS Specialist  
**Status:** VERIFIED PASS  
**Evaluation Date:** 2026-11-17  

---

## 1. Key Lifecycle States (NIST SP 800-57 Aligned)

Every Key Encryption Key (KEK) managed by the system transitions through strictly controlled lifecycle states:

```
    [GENERATE]
        |
        v
    +--------+
    | ACTIVE | <--------------------+
    +--------+                      |
        |                           |
        | rotate_key()              |
        v                           |
  +------------+                    |
  | DEPRECATED | -------------------+ (Historical decryption allowed)
  +------------+
        |
        | revoke_key()
        v
    +---------+
    | REVOKED | (All unwraps permanently blocked fail-closed)
    +---------+
```

| Lifecycle State | Description | Permit New Encryptions? | Permit Decryption of Historical Data? |
| :--- | :--- | :--- | :--- |
| `ACTIVE` | Currently active key version used for all new DEK wrappings. | **YES** | **YES** |
| `ROTATING` | Key version undergoing automated rewrapping across records. | **YES** | **YES** |
| `DEPRECATED` | Historical key version superseded by a newer version. | **NO** | **YES** |
| `REVOKED` | Key version explicitly deactivated (e.g. employee departure, scheduled sunset). | **NO** | **NO (BLOCKED)** |
| `COMPROMISED`| Key version suspected or known to be compromised. | **NO** | **NO (BLOCKED)** |

---

## 2. KEK Rotation vs. DEK Rewrapping vs. Data Re-Encryption

A key design milestone of Phase 13 is the distinction between **DEK Rewrapping** and **Data Re-Encryption**:

### 2.1 DEK Rewrapping (Zero Plaintext Exposure)
- **Concept:** When KEK rotates from $V_1 \rightarrow V_2$, only the 32-byte Data Encryption Key is unwrapped and wrapped:
  $$\text{new\_wrapped\_dek} = \text{Wrap}_{\text{KEK}_{v2}}(\text{Unwrap}_{\text{KEK}_{v1}}(\text{wrapped\_dek}))$$
- **Advantages:**
  1. The large payload ciphertext is **never decrypted or altered**.
  2. Plaintext patient data is **never loaded into memory**.
  3. High performance: Millions of records can be rewrapped in seconds with minimal CPU and I/O overhead.
  4. Nonce reuse risk is zero because the underlying AES-GCM data stream is not re-encrypted.

### 2.2 Data Re-Encryption (When Algorithm / AAD Changes)
- Required only when upgrading cipher suites (e.g. legacy HMAC-stream $\rightarrow$ AES-256-GCM) or when changing bound AAD fields.
- Orchestrated via `LegacyMigrationService` with pre-commit round-trip verification.

---

## 3. Automated Rotation Verification Results

Automated tests in `tests/security/test_phase13_crypto_security.py` confirmed:
1. **KEK Rotation:** `kms_provider.rotate_key("health-data-master")` successfully promoted Key Version 2 to `ACTIVE` while setting Version 1 to `DEPRECATED`.
2. **Backward Decryption:** Records encrypted under Version 1 decrypted seamlessly under the rotated KMS instance without requiring immediate rewrapping.
3. **Envelope Rewrapping:** Executing `encryptor.rewrap_envelope(env, target_key_version=2)` updated `key_version` and `wrapped_dek` while leaving `ciphertext` and `auth_tag` identical.
4. **Revocation Fail-Closed:** Explicitly revoking Version 1 via `kms_provider.revoke_key(key_id, version=1)` immediately blocked unwrapping of Version 1 envelopes with `KeyRevokedError`.

---

## 4. Recovery After Infrastructure Interruptions

| Interruption Event | System Behavior & Recovery Path | Verified Status |
| :--- | :--- | :--- |
| **Process / Container Restart** | Keystore reloads from persistent storage; historical KEKs and metadata preserved. | **PASSED** |
| **KMS Temporary Outage** | System raises `KMSUnavailableError` (fail-closed); retries when KMS recovers. | **PASSED** |
| **Interrupted Rewrapping Batch**| Each record rewrap is atomic; batch script resumes from last checkpoint. | **PASSED** |
| **Network Interruption during Decrypt**| Connection pool re-establishes; zero partial plaintext written. | **PASSED** |

---
*Report certified by Cryptography Engineer & Cloud KMS Specialist.*
