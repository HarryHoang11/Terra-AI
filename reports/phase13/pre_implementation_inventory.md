# TERRA TRACE — PHASE 13 PRE-IMPLEMENTATION INVENTORY & AUDIT

**Repository:** `D:\Terra_ai\terra-trace`  
**Git Baseline Commit:** `363e99b27102d5a142a8241d2dc8033d59778b60`  
**Branch:** `master`  
**Audit Date:** 2026-11-17  
**Engineers:** Principal Security Architect, Cryptography Engineer, Production Readiness Auditor  

---

## 1. Baseline Git & Workspace Forensics

- **Root Directory:** `D:\Terra_ai` (Project workspace: `D:\Terra_ai\terra-trace`)
- **Current HEAD:** `363e99b27102d5a142a8241d2dc8033d59778b60`
- **Current Branch:** `master`
- **Git Protection Status:** Zero commit, zero push, zero reset, zero clean, working tree modifications preserved.
- **Safety Backup Created:** `D:\Terra_ai\backups\pre_phase13`

### 1.1 Tracked Modifications
- `.gitignore`
- `terra-trace/packages/audit/__init__.py`
- `terra-trace/packages/audit/privacy_logger.py`
- `terra-trace/packages/schemas/__init__.py`
- `terra-trace/packages/schemas/answer.py`
- `terra-trace/packages/schemas/evidence.py`
- `terra-trace/packages/schemas/verification.py`
- `terra-trace/services/verifier/policy_gate.py`
- `terra-trace/tests/test_audit_integrity.py`
- `terra-trace/tests/test_audit_privacy.py`
- `terra-trace/tests/test_policy_gate.py`
- `terra-trace/tests/test_prompt_injection.py`

### 1.2 Untracked Project Artifacts (Phase 11C–12E.2 Additions)
- `packages/security/health_privacy.py`
- `services/verifier/independent_verifier.py`
- `tests/test_phase12e1_scientific_validation.py`
- `tests/test_phase12e2_adversarial_suite.py`
- `scripts/run_phase12e2_verifier_matrix.py`
- Reports and benchmarks in `reports/` and `docs/ai/`

---

## 2. Existing Cryptographic Interfaces & Deficiencies

### 2.1 Existing Implementation (`packages/security/health_privacy.py`)
1. **Schema:** `EncryptedFieldEnvelope`
   ```python
   class EncryptedFieldEnvelope(BaseModel):
       ciphertext: str
       key_id: str
       algorithm: str = "HKDF-HMAC-SHA256-STREAM"
       nonce: str
       auth_tag: str
   ```
2. **Encryptor:** `FieldLevelEncryptor`
   - Key ingestion: In-memory `secret_key: bytes` passed into `__init__`.
   - Derivation: Custom HMAC-SHA256 (`nonce + b"-enc"` and `nonce + b"-mac"`).
   - Primitive: Stream XOR using counter-mode HMAC-SHA256 chunks.
   - Tag: HMAC-SHA256 over `nonce + cipher_bytes`.

### 2.2 Critical Vulnerabilities to Resolve (Phase 12E.2 Findings)
- **SEC-12E2-01 (CRITICAL):**
  - Ephemeral process-local key storage: Keys are not backed by persistent Key Management Service (KMS) or Hardware Security Module (HSM).
  - Process/pod restart causes permanent, unrecoverable data loss of all historically encrypted database fields.
  - Custom stream cipher lacks hardware acceleration and formal standardization compared to NIST-approved AES-256-GCM.
- **SEC-12E2-02 (HIGH):**
  - `EncryptedFieldEnvelope` lacks binding to `tenant_id`, `user_id`, `record_id`, or `field_name` in Additional Authenticated Data (AAD).
  - An attacker with access to the decryptor could decrypt ciphertexts across tenant boundaries if application-level checks fail.

---

## 3. Database Dependencies & Schema State

- **Database Engine:** PostgreSQL 18.6 on x86_64-windows
- **Connection Endpoint:** localhost port `2402`, database `terra_ai_test`
- **Extensions:**
  - `plpgsql` (version 1.0)
  - `vector` (pgvector version 0.8.6)
- **Existing Tables:**
  - `evidence_records`: Core evidence storage with `evidence_id`, `source_id`, `publisher`, `embedding` vector(1536).
  - `audit_log_entries`: Persistent HMAC-SHA256 hash-chained audit ledger.
- **Migration Strategy:** Additive DDL via `init_schema()` in `services/retrieval/repository_contract.py`. Zero destructive schema mutations.

---

## 4. Existing Security Controls & Guardrails

| Component | Module | Enforced Invariant |
| :--- | :--- | :--- |
| `CrossDomainAccessGuard` | `packages/security/health_privacy.py` | Enforces caller `user_id` matching for `RESTRICTED_HEALTH_PII`. |
| `HealthDataSanitizer` | `packages/security/health_privacy.py` | Redacts Vietnam BHYT and hospital MRN/BA codes. |
| `AIMedicalDisclaimerEnforcer` | `packages/security/health_privacy.py` | Prohibits diagnostic claims and prescriptions; injects mandatory disclaimer. |
| `PolicyGateEngine` | `services/verifier/policy_gate.py` | Tool allowlists, SSRF IP filtering, command token rejection, fail-closed execution. |
| `PersistentAuditLedger`| `packages/audit/privacy_logger.py` | Tamper-evident sequential HMAC hash chaining. |

---

## 5. Existing Test Coverage Baseline

- **Automated Pytest Tests:** 571 tests (100% passing across 48 test files).
- **Benchmark Scenarios:** 92 scenarios (100% passing across 4 benchmark suites).
- **PostgreSQL Integration:** 8 tests (100% passing).
- **Confusion Matrix:** 12 adversarial scenarios (100% accuracy, 0% FAR, 0% FRR).

---

## 6. Compatibility & Migration Risks

1. **Envelope Schema Evolution:**
   Existing tests (`test_phase12b_unified_foundation.py`, `test_phase12e2_adversarial_suite.py`) instantiate `EncryptedFieldEnvelope`. The new versioned envelope (`EncryptedFieldEnvelopeV2`) must either extend or transparently wrap the legacy format, supporting automatic format discrimination.
2. **Legacy Ciphertext Detection:**
   When encountering legacy `HKDF-HMAC-SHA256-STREAM` ciphertext, the system must not attempt AES-GCM decryption (which would fail with an ambiguous tag error). It must recognize the legacy algorithm, verify the legacy tag with the legacy key (if available), or report the record as unrecoverable if the ephemeral key is missing.
3. **No Cloud Credentials in Environment:**
   No live AWS KMS, GCP KMS, or Vault credentials exist in the local test environment. The KMS architecture must implement a pluggable `KeyManagementProvider` with:
   - `LocalFileKMSProvider` / `DevelopmentKMSProvider` (persisted master key with secure file permissions for dev/test).
   - Stubs/adapters for `AWSKMSProvider` and `VaultKMSProvider` that fail-closed if credentials are missing.
   - Strict environment separation: Production mode (`TERRA_ENV=production`) MUST fail closed and refuse to start if cloud KMS credentials are missing.

---
*Inventory certified by Principal Security Architect & Lead Cryptography Engineer.*
