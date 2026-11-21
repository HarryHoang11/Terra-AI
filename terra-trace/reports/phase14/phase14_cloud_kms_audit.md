# TERRA TRACE — PHASE 14: CLOUD KMS, TRANSIT VAULT & HSM INTEGRATION AUDIT

**Phase:** Phase 14 — Production Security, Cloud KMS/HSM & Independent Validation  
**Date:** 2026-11-17  
**Auditor:** Principal Security Architect & Cloud KMS/HSM Engineer  
**Repository:** `D:\Terra_ai\terra-trace`  
**Target Module:** `packages/security/kms_provider.py`  

---

## 1. EXECUTIVE OVERVIEW

In Phase 13, `AWSKMSProvider` and `VaultKMSProvider` existed largely as basic class stubs. In Phase 14, both providers have been fully implemented utilizing official industry SDKs:
- **AWS KMS:** Official AWS SDK (`boto3 1.44.4` & `botocore 1.44.4`) with `GenerateDataKey`, `EncryptionContext` binding, configurable retry backoff, and granular exception mapping.
- **HashiCorp Vault:** Official Vault SDK (`hvac 2.4.0`) interfacing directly with the Vault Transit Secrets Engine for native data key generation, wrapping, unwrapping, and rotation.
- **Hardware Security Module (HSM):** Architecture abstraction (`PKCS11HSMProvider`) modeling PKCS#11 hardware appliances (`C_GenerateRandom`, `C_WrapKey`, `C_UnwrapKey`) under FIPS 140-3 Level 3 standards.
- **Provider Factory:** Hardened `create_kms_provider()` enforcing fail-closed protection in production environments.

---

## 2. INTEGRATION AUDIT: AWS KMS PROVIDER

### 2.1 Technical Implementation (`AWSKMSProvider`)
- **SDK & Transport:** Built on `boto3.client('kms')`. Configures `botocore.config.Config` with standard retry policies (`max_attempts=3`, exponential backoff with jitter) and 5.0s connect / 10.0s read timeouts.
- **Envelope Workflow:**
  - Invokes `generate_data_key(KeyId=self.key_arn, KeySpec='AES_256')`.
  - Obtains 256-bit plaintext DEK ephemerally in memory alongside `CiphertextBlob` (`wrapped_dek`).
  - Decryption calls `decrypt(KeyId=self.key_arn, CiphertextBlob=wrapped_dek)`.
- **Cryptographic EncryptionContext Binding:**
  - Passes structured `EncryptionContext` (e.g. `{"tenant_id": "...", "user_id": "..."}`) directly to AWS KMS during `generate_data_key`, `encrypt`, and `decrypt`.
  - AWS KMS cryptographically binds this context to the encrypted blob; decryption requests missing the context fail at the AWS API gateway.
- **Exception Mapping & Fail-Closed Guards:**
  - `AccessDeniedException` $\rightarrow$ `KMSAccessDeniedError`
  - `DisabledException` $\rightarrow$ `KeyRevokedError`
  - `NotFoundException` $\rightarrow$ `KeyNotFoundError`
  - `KeyUnavailableException` / `DependencyTimeoutException` $\rightarrow$ `KMSUnavailableError`
- **Zero Plaintext Logging:** Plaintext DEK bytes are never interpolated into logging strings, tracebacks, or exceptions.

### 2.2 Verification Status
- **Implemented:** YES.
- **Tested with Mocks (Injected boto3 Client):** YES (`test_aws_kms_generate_data_key_mocked`, `test_aws_kms_error_mapping` **PASSED**).
- **Tested Against Real AWS KMS Infrastructure:** **BLOCKED**. Dedicated AWS KMS Key ARN and AWS VPC credentials (`AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`) are not provisioned in this offline development environment.

---

## 3. INTEGRATION AUDIT: HASHICORP VAULT TRANSIT PROVIDER

### 3.1 Technical Implementation (`VaultKMSProvider`)
- **SDK:** Built on `hvac.Client` with configurable endpoint (`VAULT_ADDR`), token (`VAULT_TOKEN`), and mount point (defaults to `transit`).
- **Transit Secrets Engine Endpoints:**
  - `client.secrets.transit.generate_data_key(name=key_id, key_type='plaintext')`: Extracts base64-decoded raw DEK and versioned ciphertext string (`vault:v<version>:<base64>`).
  - `client.secrets.transit.decrypt_data(name=key_id, ciphertext=...)`: Unwraps wrapped DEK within Vault.
  - `client.secrets.transit.rotate_key(name=key_id)`: Generates next active KEK version natively in Vault.
  - `client.secrets.transit.read_key(name=key_id)`: Reads key version lifecycle and metadata.
  - `client.secrets.transit.update_key_configuration(name=key_id, min_decryption_version=...)`: Enforces key revocation by raising minimum decryption version.
- **Credential Hygiene:** Tokens are never persisted to disk or included in log events.

### 3.2 Verification Status
- **Implemented:** YES.
- **Tested with Mocks (Injected hvac Client):** YES (`test_vault_kms_transit_mocked` **PASSED**).
- **Tested Against Real Vault Cluster:** **BLOCKED**. Enterprise Vault cluster (`VAULT_ADDR`) is not reachable in this isolated environment.

---

## 4. HARDWARE SECURITY MODULE (HSM) & FIPS 140-3 ASSESSMENT

### 4.1 PKCS#11 Architecture Specification (`PKCS11HSMProvider`)
- **Interface Contract:** Conforms to PKCS#11 (`libcryptoki.so` on Linux, `cryptoki.dll` on Windows).
- **FIPS 140-3 Level 3 Hardware Boundary:**
  - Dedicated hardware cryptographic boundary with physical tamper detection and zeroization circuits.
  - Hardware CSPRNG for entropy.
  - Root KEKs cannot be exported in plaintext outside the HSM enclosure.
- **Truthful Compliance Disclosure:** Software running inside standard Python/CPython userland cannot legally claim FIPS 140-3 Level 3 compliance on its own. True Level 3 compliance is achieved only when `PKCS11HSMProvider` or AWS KMS backed by AWS CloudHSM is actively bound to certified hardware modules.

### 4.2 Verification Status
- **Implemented:** Architectural contract implemented.
- **Tested Locally:** YES (`test_pkcs11_hsm_provider` **PASSED**).
- **Certified Hardware Verification:** **BLOCKED** pending physical HSM hardware provisioning.

---

## 5. PROVIDER FACTORY AUDIT (`create_kms_provider`)

The factory enforces strict environment partitioning:
1. `TERRA_ENV=production`:
   - Rejects `file`, `local`, `memory`, and `mock` with `KMSConfigurationError`.
   - Requires explicit provider selection (`aws`, `vault`, or `hsm`).
   - Requires required configuration variables (`TERRA_AWS_KMS_KEY_ARN` for AWS, `VAULT_ADDR` + `VAULT_TOKEN` for Vault, `PKCS11_LIB_PATH` for HSM).
   - If missing, fails closed with fatal security configuration errors.
2. `TERRA_ENV=development` / `test`:
   - Defaults safely to persistent `FileBackedKMSProvider`.

---

## 6. WORKSTREAM 14.1 SUMMARY & TEST STATUS TABLE

| Component | Implemented | Tested Locally | Tested with Mocks | Tested Against Real Cloud | Status |
|---|---|---|---|---|---|
| `AWSKMSProvider` | YES | N/A | **PASSED** (boto3) | **BLOCKED** (no AWS creds) | **VERIFIED (MOCKED)** |
| `VaultKMSProvider`| YES | N/A | **PASSED** (hvac) | **BLOCKED** (no Vault cluster)| **VERIFIED (MOCKED)** |
| `PKCS11HSMProvider`| YES | **PASSED** | **PASSED** | **BLOCKED** (no HSM hardware)| **VERIFIED (MOCKED)** |
| `FileBackedKMSProvider`| YES | **PASSED** | N/A | N/A | **VERIFIED (LOCAL)** |
| `create_kms_provider` | YES | **PASSED** | **PASSED** | N/A | **VERIFIED** |
