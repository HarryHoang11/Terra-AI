# PHASE 14.3 — AUTHORIZED KEY BROKER BYPASS & RAW PROVIDER LEAKAGE ASSESSMENT (TASK D)

**Assessment Lead:** Application Security Auditor & Senior Cryptography Engineer  
**Target Codebase:** `packages/security/kms_provider.py`, `packages/security/crypto_engine.py`  
**Standard:** Principle of Least Privilege, Reference Hardening, In-Depth Defense  

---

## 1. Executive Summary

Phase 14.2 introduced `AuthorizedKeyBroker` as an IAM mediation wrapper intended to enforce Zero Trust access control on raw `KeyManagementProvider` instances. 
The Phase 14.3 adversarial audit inspected how `AuthorizedKeyBroker` is instantiated, held, and mediated throughout the system.

### Key Findings
1. **Raw Provider Extraction (FINDING-14.3-01 - HIGH):** 
   In Phase 14.2, `EnterpriseFieldEncryptor.__init__` accepted an unmediated raw `KeyManagementProvider` on `kms_provider` and stored it directly on `self.kms`. Even when `enforce_iam=True`, callers with access to the encryptor instance could invoke `encryptor.kms.unwrap_dek(...)` or `encryptor.kms.generate_dek(...)` directly without providing any `caller_context`, extracting plaintext DEKs and bypassing `IAMPolicyGate` entirely.
2. **Unauthenticated Admin Methods (FINDING-14.3-02 - HIGH):**
   In `AuthorizedKeyBroker`, lines 1077-1093 of `kms_provider.py` previously contained:
   ```python
   if caller_context is not None:
       IAMPolicyGate.enforce(caller_context, SecurityPermission.ROTATE_KEK)
   return self._inner.rotate_key(...)
   ```
   If a caller called `broker.rotate_key("key-id", caller_context=None)`, the IAM check was skipped, allowing unauthenticated key rotation and revocation.
3. **Hard Boundary vs. Convention:**
   If `AuthorizedKeyBroker` is merely an optional wrapper passed by convention, callers can bypass it simply by holding a reference to the inner provider.

---

## 2. Remediation Architecture & Invariants

To eliminate these vulnerabilities, the following hard architectural boundaries were implemented:

1. **Mandatory Broker Wrapping in `EnterpriseFieldEncryptor`:**
   In `packages/security/crypto_engine.py`:
   ```python
   if self.enforce_iam:
       from packages.security.kms_provider import AuthorizedKeyBroker
       if not isinstance(kms_provider, AuthorizedKeyBroker):
           self.kms = AuthorizedKeyBroker(inner_provider=kms_provider)
       else:
           self.kms = kms_provider
   ```
   Callers interacting with `EnterpriseFieldEncryptor` cannot directly access the underlying raw KMS provider without passing through the broker.

2. **Strict Fail-Closed Enforcement on All Broker Methods:**
   In `packages/security/kms_provider.py`, all methods of `AuthorizedKeyBroker` (`generate_dek`, `wrap_dek`, `unwrap_dek`, `rotate_key`, `revoke_key`, `delete_key_version`, `transition_key_status`) now enforce:
   ```python
   if caller_context is None:
       raise KMSAccessDeniedError("Direct KMS access denied: authenticated caller_context required.")
   ```

3. **Propagated Context in Engine Operations:**
   All encryptor operations (`encrypt`, `decrypt`, `rewrap_envelope`) pass `caller_context=resolved_ctx` directly down to KMS broker calls.

---

## 3. Adversarial Test Verification

The remediations were validated in `tests/security/test_phase14_3_adversarial.py`:
- `test_direct_provider_call_without_context_fails_closed_all_operations`: Confirmed that all 7 KMS broker operations raise `KMSAccessDeniedError` when `caller_context=None`.
- `test_unauthorized_role_denied_for_all_administrative_actions`: Confirmed unprivileged roles (`ENCRYPTION_WORKER`, `DECRYPTION_WORKER`) cannot execute administrative operations.
- `test_field_encryptor_enforce_iam_wraps_in_broker_and_blocks_unauthorized_extraction`: Confirmed that `encryptor.kms` is an `AuthorizedKeyBroker` and direct unwrap without context is rejected.

---

## 4. Conclusion

The bypass vulnerabilities have been remediated. `AuthorizedKeyBroker` is now an enforced, fail-closed mediation layer that prevents raw provider leakage and unauthenticated access.
