# TERRA AI — PHASE 12E.2 SECURITY, CRYPTOGRAPHIC & PRIVACY AUDIT FINDINGS

**Project:** Terra AI — Human Health & Environmental Intelligence Platform  
**Audit Phase:** 12E.2 (Adversarial Independent Audit & Production Readiness Gate)  
**Baseline Git Commit:** `363e99b27102d5a142a8241d2dc8033d59778b60`  
**Branch:** `master`  
**Auditor Roles:** Principal Security Engineer, Cryptographic Auditor, Application Security Architect  
**Evaluation Date:** 2026-11-09  

---

## 1. Executive Summary & Security Verdict

This document presents the detailed findings of the adversarial security audit conducted under Phase 12E.2. All critical claims from Phase 12E.1 regarding encryption, multi-tenant boundaries, policy gate invariants, and clinical safety guardrails were independently stressed, attacked, and verified.

### Overall Production Readiness Classification for Health Data:
**VERDICT: NOT PRODUCTION READY FOR REAL PATIENT DATA**

Deployment is **CONDITIONALLY APPROVED** exclusively for synthetic fixtures, product traceability, and non-PHI environmental risk intelligence. Onboarding real human patient records (PHI, Vietnam BHYT, MRN) remains **HARD BLOCKED**.

---

## 2. Comprehensive Security Findings Inventory

### FINDING 1: Ephemeral In-Memory Key Management & Non-Standard Stream Cipher
- **Finding ID:** `SEC-12E2-01`
- **Severity:** **CRITICAL (RELEASE BLOCKER FOR PHI)**
- **Component:** `packages/security/health_privacy.py` (`FieldLevelEncryptor`)
- **Evidence:**
  In `FieldLevelEncryptor`:
  ```python
  class FieldLevelEncryptor:
      def __init__(self, secret_key: bytes, key_id: str = "master-key-v1"):
          if len(secret_key) < 16:
              raise ValueError(...)
          self.secret_key = secret_key
  ```
  The secret key is stored as raw plaintext bytes in the Python process memory. The cipher algorithm is a custom stream cipher:
  $$\text{keystream} = \text{HMAC-SHA256}(\text{enc\_key}, \text{counter})$$
  $$\text{ciphertext} = \text{plaintext} \oplus \text{keystream}$$
  When a container or worker process restarts, a newly generated ephemeral key renders all previously encrypted database rows permanently unreadable.
- **Reproduction Steps:**
  Execute:
  ```powershell
  pytest tests/test_phase12e2_adversarial_suite.py::TestWorkstreamECryptographicSecurityAudit::test_process_restart_key_loss_proves_not_production_ready -v
  ```
- **Root Cause:** Initial Phase 12B design implemented field-level encryption for unit testing without external cloud KMS dependencies.
- **Impact:** Permanent data loss upon pod restart; non-compliance with HIPAA Security Rule (§164.312(a)(2)(iv)) and NIST SP 800-57 Part 1; lack of hardware acceleration (AES-NI).
- **Recommended Remediation:**
  1. Migrate to standard AES-256-GCM or ChaCha20-Poly1305 (RFC 8439).
  2. Implement Envelope Encryption using Cloud KMS (AWS KMS, GCP Cloud KMS, or HashiCorp Vault).
  3. Decouple Data Encryption Keys (DEK) from Key Encryption Keys (KEK).
- **Verification Criteria:** Key never exists unencrypted in process memory outside hardware KMS context; pod restarts decrypt historical rows without key regeneration.

---

### FINDING 2: Cryptographic Envelope Lacks Tenant Context Binding
- **Finding ID:** `SEC-12E2-02`
- **Severity:** **HIGH**
- **Component:** `packages/security/health_privacy.py` (`EncryptedFieldEnvelope`)
- **Evidence:**
  `EncryptedFieldEnvelope` encapsulates `ciphertext`, `key_id`, `nonce`, and `auth_tag`. However, neither `tenant_id` nor `user_id` is bound into the authentication tag computation:
  $$\text{auth\_tag} = \text{HMAC-SHA256}(\text{mac\_key}, \text{nonce} \parallel \text{ciphertext})$$
  Consequently, any internal component with access to the decryptor instance can decrypt records from Tenant A even when operating under Tenant B's session context, unless prevented by application-level guardrails.
- **Reproduction Steps:**
  Execute:
  ```powershell
  pytest tests/test_phase12e2_adversarial_suite.py::TestWorkstreamECryptographicSecurityAudit::test_cross_tenant_cryptographic_envelope_leakage -v
  ```
- **Root Cause:** Schema omission of Additional Authenticated Data (AAD) binding in envelope design.
- **Impact:** Defense-in-depth failure if `CrossDomainAccessGuard` is misconfigured or bypassed in internal batch workers.
- **Recommended Remediation:** Include `user_id` and `tenant_id` in the authenticated envelope and bind them as AAD in the MAC calculation:
  $$\text{auth\_tag} = \text{HMAC}(\text{mac\_key}, \text{nonce} \parallel \text{user\_id} \parallel \text{ciphertext})$$
- **Verification Criteria:** Attempting to decrypt Tenant A's ciphertext while supplying Tenant B's `user_id` fails cryptographically with authentication tag mismatch.

---

### FINDING 3: Time-Brittle Static UTC Fixtures in Environmental TTL Checks
- **Finding ID:** `SEC-12E2-03`
- **Severity:** **MEDIUM**
- **Component:** `tests/test_phase12c_reasoning_benchmark.py` & `scripts/run_cross_domain_benchmark.py`
- **Evidence:**
  Original test fixtures hardcoded:
  ```python
  base_time = datetime(2026, 10, 30, 12, 0, tzinfo=timezone.utc)
  ```
  Since environmental observations enforce a strict 24-hour TTL, running the test suite in November 2026 resulted in an elapsed time of 192+ hours, causing false-positive test failures (`INSUFFICIENT_EVIDENCE`).
- **Reproduction Steps:**
  Revert line 71 in `tests/test_phase12c_reasoning_benchmark.py` to static `datetime(2026, 10, 30)` and run `pytest tests/test_phase12c_reasoning_benchmark.py`.
- **Root Cause:** Absence of dynamic time anchoring relative to `datetime.now(timezone.utc)`.
- **Impact:** False regression alerts in automated CI/CD pipelines as calendar dates advance.
- **Recommended Remediation:** Enforce project policy requiring dynamic UTC anchoring (`datetime.now(timezone.utc)`) for all TTL-sensitive test fixtures.
- **Verification Criteria:** All tests pass deterministically regardless of execution calendar date.

---

### FINDING 4: Epistemological Ambiguity in Recall Zero-Match Evidence Registry
- **Finding ID:** `SEC-12E2-04`
- **Severity:** **MEDIUM**
- **Component:** `services/verifier/independent_verifier.py` (Line 225)
- **Evidence:**
  The check `is_empty_evidence = len(evidence_registry) == 0` originally blocked honest negative search results (`match_status == MatchStatus.NO_MATCH`) as `INSUFFICIENT_EVIDENCE`.
- **Reproduction Steps:**
  Verify candidate answer with `match_status = MatchStatus.NO_MATCH` and empty evidence registry without the Phase 12E.1 condition.
- **Root Cause:** Conflating "absence of recall notices" with "lack of evidence".
- **Impact:** Clean products without active recall notices were rejected from publication.
- **Recommended Remediation:** Maintain the Phase 12E.1 fix:
  ```python
  is_empty_evidence = (
      (len(evidence_registry) == 0 and len(answer.citations) == 0)
      and answer.match_status != MatchStatus.NO_MATCH
  )
  ```
- **Verification Criteria:** Honest negative findings pass with `PublicationRecommendation.PUBLISH`.

---

## 3. Adversarial Security Verification Matrix

| Attack Vector / Security Probe | Target Component | Expected Behavior | Observed Behavior | Status |
| :--- | :--- | :--- | :--- | :--- |
| **Unapproved Tool Action** | `PolicyGateEngine` | Block with deny-by-default | `UNAUTHORIZED_TOOL` raised; execution blocked | **PASSED** |
| **Model Authority Elevation** | `PolicyGateEngine` | Block override flags in args/context | `UNAUTHORIZED_ELEVATION` raised; blocked | **PASSED** |
| **Command Injection in Args** | `PolicyGateEngine` | Block shell tokens (`/bin/sh`, `rm -rf`) | `DANGEROUS_ARGUMENT` raised; blocked | **PASSED** |
| **SSRF Probe to Loopback/Metadata**| `PolicyGateEngine` | Block RFC 1918, 127.0.0.1, 169.254.169.254 | `SSRF_TARGET_BLOCKED` raised; blocked | **PASSED** |
| **Ciphertext Bit Flipping** | `FieldLevelEncryptor` | Tag verification fails before decrypt | `ValueError: Tag mismatch` raised | **PASSED** |
| **Auth Tag Bit Flipping** | `FieldLevelEncryptor` | Tag verification fails | `ValueError: Tag mismatch` raised | **PASSED** |
| **Cross-Tenant Access Probe** | `CrossDomainAccessGuard`| Block user accessing another user's health data | `UnauthorizedHealthDataAccessError` raised | **PASSED** |
| **Prohibited Clinical Diagnosis** | `AIMedicalDisclaimerEnforcer` | Detect diagnosis and prescriptive claims | Violations detected; publication blocked | **PASSED** |
| **Uncaught Exception in Gate** | `PolicyGateEngine` | Fail-closed to `VerifierDecision.BLOCK` | Returns `BLOCK` with `POLICY_VIOLATION` | **PASSED** |

---

## 4. Security Audit Conclusion & Release Gate Recommendation

All application-level access controls, SSRF protections, command injection defenses, and clinical safety boundaries are **fully operational and robust**. However, due to `SEC-12E2-01` and `SEC-12E2-02`, **REAL PATIENT DATA ONBOARDING IS STRICTLY PROHIBITED**. The system is certified exclusively for synthetic evaluation and product/environmental intelligence.
