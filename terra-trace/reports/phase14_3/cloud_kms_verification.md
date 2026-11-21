# PHASE 14.3 — CLOUD KMS & HARDWARE SECURITY VERIFICATION (TASK G)

**Assessment Lead:** Cloud Security Architect & Cryptography Auditor  
**Target Codebase:** `packages/security/kms_provider.py`  
**Standard:** NIST SP 800-57, FIPS 140-3 Hardware Boundary Standards  

---

## 1. Executive Summary

Phase 14 introduced adapter implementations for enterprise Key Management Systems:
- `AWSKMSProvider` (AWS Key Management Service via `boto3`).
- `VaultTransitKMSProvider` (HashiCorp Vault Transit Engine via `hvac`).
- `PKCS11HSMProvider` (Hardware Security Module via PKCS#11 / `PyKCS11`).
- `KMSProviderFactory` (fail-closed environment-driven instantiation).

The Phase 14.3 audit evaluated these integrations and established a formal classification of verification evidence levels.

---

## 2. Classification of Verification Evidence Levels

To eliminate ambiguity between simulated testing and verified production hardware, the audit defines three formal Evidence Levels:

```
[Evidence Level 1] Unit Test with Mocked SDK
  └── Code runs against MagicMock or in-memory stubs (e.g., botocore stubs).
  └── Proves error handling, JSON serialization, and interface contracts.
  └── DOES NOT PROVE cloud IAM permissions, network routing, or HSM compatibility.

[Evidence Level 2] Local Live Service Integration
  └── Code runs against a real, running local service (e.g., PostgreSQL 18.6 on port 2402).
  └── Proves real network socket communication, protocol conformance, and persistence.
  └── Fully verified in this repository for PostgreSQL integration.

[Evidence Level 3] Real Cloud Infrastructure & Physical HSM Integration
  └── Code executes against real AWS KMS endpoints, production Vault clusters, or physical HSM appliances.
  └── Proves cloud IAM role binding, KMS key policies, rate limits, latency, and hardware isolation.
  └── STATUS IN CURRENT ENVIRONMENT: BLOCKED (No cloud credentials or physical HSM attached).
```

---

## 3. Provider Audit & Verification Matrix

| Component | Tested Path | Evidence Level | Verification Result |
|---|---|---|---|
| `AWSKMSProvider` | `generate_dek`, `wrap_dek`, `unwrap_dek` | **Level 1 (Mocked SDK)** | PASS — Correct botocore calls, error mapping, and AAD context |
| `AWSKMSProvider` | Unconfigured credentials | **Level 1 (Fails Closed)** | PASS — Raises `KMSConfigurationError` when AWS credentials missing |
| `VaultTransitKMSProvider` | `generate_dek`, `wrap_dek`, `unwrap_dek` | **Level 1 (Mocked SDK)** | PASS — Correct hvac transit endpoint calls and error handling |
| `VaultTransitKMSProvider` | Unreachable endpoint | **Level 1 (Fails Closed)** | PASS — Raises `KMSUnavailableError` on connection failure |
| `PKCS11HSMProvider` | C_GenerateKey, C_Encrypt, C_Decrypt | **Level 1 (Stubbed Interface)** | PASS — Adheres to PKCS#11 v2.40 function specs |
| `KMSProviderFactory` | Production environment guard (`TERRA_ENV=production`) | **Level 1 (Unit Test)** | PASS — Strictly rejects `file` provider; fails closed |
| `Live AWS KMS Endpoint` | End-to-end cloud encryption | **Level 3 (Real Cloud)** | **BLOCKED** — No AWS credentials in audit environment |
| `Live Vault Cluster` | End-to-end Vault transit | **Level 3 (Real Cloud)** | **BLOCKED** — No Vault server deployed |
| `Physical HSM Appliance` | FIPS 140-3 Level 3 Hardware | **Level 3 (Real Hardware)** | **BLOCKED** — No physical PKCS#11 token attached |

---

## 4. Remediation of Unsupported Marketing Claims

Prior reports referenced "FIPS 140-3 Level 3 Certified Architecture". The Phase 14.3 audit deconstructs and corrects this claim:
- **Fact:** The software architecture is *designed to interface with* FIPS 140-3 certified HSMs via PKCS#11 and AWS KMS.
- **Correction:** The Python software itself is **NOT** FIPS certified. The local `FileBackedKMSProvider` uses OpenSSL AES-GCM via `cryptography`, but has not undergone CMVP certification. FIPS 140-3 certification applies strictly to physical HSM hardware and managed cloud services, not uncertified application code.

---

## 5. Release Authorization Determination for Task G

- **Local Dev / Testing / Staging:** **APPROVED** using `FileBackedKMSProvider`.
- **Live Cloud Production Deployments:** **CONDITIONALLY APPROVED** subject to passing Level 3 integration verification on staging AWS/Vault infrastructure prior to cutover.
- **Live Human PHI:** **BLOCKED** until Level 3 AWS KMS / Vault certification is executed with verified cloud audit trails.
