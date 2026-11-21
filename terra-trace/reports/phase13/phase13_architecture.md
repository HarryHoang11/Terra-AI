# TERRA TRACE — PHASE 13 ARCHITECTURE SPECIFICATION
## Enterprise Cryptographic Security, KMS Integration & Disaster Recovery

**Repository:** `D:\Terra_ai\terra-trace`  
**Phase:** 13  
**Authors:** Principal Security Architect, Cryptography Engineer, Cloud KMS Specialist  
**Status:** APPROVED ARCHITECTURE  
**Evaluation Date:** 2026-11-17  

---

## 1. Architectural Mission & Scope

Phase 13 establishes an enterprise-grade cryptographic security architecture for Terra AI to resolve the critical findings identified during Phase 12E.2:
- **SEC-12E2-01 (CRITICAL):** Ephemeral in-memory key storage and custom HMAC-SHA256 stream cipher.
- **SEC-12E2-02 (HIGH):** Lack of tenant and user context binding in authenticated envelope metadata.

The architecture ensures:
1. **Envelope Encryption Root of Trust:** Separation of Key Encryption Keys (KEK) managed in external KMS/HSM from per-record Data Encryption Keys (DEK).
2. **Standard AEAD Primitive:** Migration to **AES-256-GCM** with 96-bit CSPRNG nonces and 128-bit authentication tags.
3. **Cryptographic AAD Context Binding:** Binding `tenant_id`, `user_id`, `record_id`, `field_name`, and `envelope_version` directly into the AEAD Additional Authenticated Data.
4. **Key Lifecycle Management:** Support for key states (`ACTIVE`, `ROTATING`, `DEPRECATED`, `REVOKED`, `COMPROMISED`), automated KEK rotation, and DEK rewrapping without re-encrypting application data.
5. **Multi-Provider KMS Abstraction:** Pluggable `KeyManagementProvider` interface with production cloud adapters (AWS KMS, HashiCorp Vault) and isolated development/test providers (`FileBackedKMSProvider`).
6. **Strict Environment Guardrails:** Production environments strictly forbid development fallback keys.

---

## 2. Core Cryptographic Design: Envelope Encryption (DEK / KEK)

```
+-----------------------------------------------------------------------------------+
|                              ENCRYPTION WORKFLOW                                  |
+-----------------------------------------------------------------------------------+
| 1. Application calls EnterpriseFieldEncryptor.encrypt(plaintext, context)          |
| 2. Encryptor requests DEK from KeyManagementProvider:                             |
|    - Provider generates 256-bit cryptographically secure DEK (os.urandom(32))     |
|    - Provider wraps DEK using active KEK (key_id, active_version):                |
|      wrapped_dek = KMS.Wrap(DEK, KEK_id)                                         |
| 3. Encryptor generates 96-bit random nonce (os.urandom(12))                       |
| 4. Encryptor constructs Canonical AAD:                                            |
|    aad_bytes = SHA256(v=2 | tenant_id | user_id | record_id | field_name)         |
| 5. Encryptor performs AES-256-GCM encryption:                                     |
|    ciphertext, tag = AESGCM(DEK).encrypt(nonce, plaintext, aad_bytes)            |
| 6. Plaintext DEK is zeroized in memory                                            |
| 7. Returns EncryptedFieldEnvelopeV2(wrapped_dek, ciphertext, tag, nonce, context) |
+-----------------------------------------------------------------------------------+

+-----------------------------------------------------------------------------------+
|                              DECRYPTION WORKFLOW                                  |
+-----------------------------------------------------------------------------------+
| 1. Application calls EnterpriseFieldEncryptor.decrypt(envelope, context)          |
| 2. Cryptographic Context Verification:                                             |
|    - Ensures context.tenant_id == envelope.tenant_id                              |
|    - Reconstructs expected Canonical AAD from context                             |
| 3. Encryptor requests DEK unwrapping from KeyManagementProvider:                   |
|    - Provider checks KEK status (must be ACTIVE, ROTATING, or DEPRECATED)        |
|    - If REVOKED or COMPROMISED -> Denies unwrap with KeyRevokedError              |
|    - DEK = KMS.Unwrap(envelope.wrapped_dek, envelope.key_id, envelope.key_version)|
| 4. Encryptor performs AES-256-GCM authenticated decryption:                       |
|    plaintext = AESGCM(DEK).decrypt(nonce, ciphertext + tag, aad_bytes)            |
|    (If AAD or ciphertext was tampered with, AESGCM raises TagMismatchError)       |
| 5. Plaintext DEK is zeroized                                                      |
| 6. Returns plaintext UTF-8 string                                                 |
+-----------------------------------------------------------------------------------+
```

---

## 3. Envelope Schema Evolution (`EncryptedFieldEnvelopeV2`)

To ensure 100% backward compatibility while adding enterprise metadata, the schema supports explicit versioning:

```python
class EncryptedFieldEnvelopeV2(BaseModel):
    envelope_version: int = Field(default=2, description="Envelope schema version (2 = Phase 13 Enterprise).")
    algorithm: str = Field(default="AES-256-GCM", description="Cryptographic AEAD algorithm.")
    key_id: str = Field(..., description="Key identifier of the wrapping KEK.")
    key_version: int = Field(default=1, description="Version of the wrapping KEK.")
    wrapped_dek: str = Field(..., description="Base64 encoded encrypted Data Encryption Key.")
    nonce: str = Field(..., description="Base64 encoded 96-bit AES-GCM nonce.")
    ciphertext: str = Field(..., description="Base64 encoded ciphertext.")
    auth_tag: str = Field(..., description="Base64 encoded 128-bit authentication tag.")
    tenant_id: str = Field(..., description="Tenant identifier cryptographically bound in AAD.")
    user_id: Optional[str] = Field(default=None, description="User identifier bound in AAD.")
    record_id: Optional[str] = Field(default=None, description="Record identifier bound in AAD.")
    field_name: Optional[str] = Field(default=None, description="Target field name bound in AAD.")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
```

### Legacy V1 Envelope Compatibility:
The legacy V1 envelope (`algorithm="HKDF-HMAC-SHA256-STREAM"`, no `envelope_version` or `wrapped_dek`) is detected automatically:
- If a legacy master key is supplied, a dedicated `LegacyFieldDecryptor` verifies the HMAC tag and extracts the plaintext.
- If the legacy key is absent, the decryptor raises `UnrecoverableHistoricalKeyError` with clear audit logging.

---

## 4. Key Management Provider Architecture (`KeyManagementProvider`)

### 4.1 Abstract Interface (`packages/security/kms_provider.py`)
```python
class KeyStatus(str, Enum):
    ACTIVE = "active"
    ROTATING = "rotating"
    DEPRECATED = "deprecated"
    REVOKED = "revoked"
    COMPROMISED = "compromised"

class KeyManagementProvider(ABC):
    @abstractmethod
    def generate_dek(self, key_id: str) -> Tuple[bytes, bytes, int]:
        """Generate a 256-bit DEK, wrap with current KEK, return (raw_dek, wrapped_dek, key_version)."""

    @abstractmethod
    def wrap_dek(self, raw_dek: bytes, key_id: str, key_version: Optional[int] = None) -> Tuple[bytes, int]:
        """Wrap plaintext DEK with specified or active KEK version."""

    @abstractmethod
    def unwrap_dek(self, wrapped_dek: bytes, key_id: str, key_version: int) -> bytes:
        """Unwrap ciphertext DEK using specified KEK version."""

    @abstractmethod
    def rotate_key(self, key_id: str) -> KeyMetadata:
        """Promote new active key version; mark previous version deprecated."""

    @abstractmethod
    def revoke_key(self, key_id: str, key_version: int, reason: str) -> None:
        """Revoke key version, permanently halting future unwraps."""
```

### 4.2 Provider Implementations:
1. **`FileBackedKMSProvider` (Dev/Test/Local):**
   - Persists versioned KEKs in an encrypted keystore file using AES Key Wrap (RFC 3394) or PBKDF2-derived master storage key with strict OS permissions (`0600`).
   - Survives container and process restarts, eliminating the ephemeral key loss flaw (`SEC-12E2-01`).
2. **`AWSKMSProvider` (Production AWS):**
   - Connects to AWS KMS (`GenerateDataKey`, `Encrypt`, `Decrypt`).
   - Enforces IAM role validation and cloud trail logging.
   - Fails closed immediately if AWS credentials or KMS Key ARN are unconfigured.
3. **`VaultKMSProvider` (Production On-Prem / Hybrid):**
   - Integrates with HashiCorp Vault Transit Secret Engine.
   - Fails closed if `VAULT_ADDR` or `VAULT_TOKEN` are invalid.

---

## 5. Security & Isolation Invariants

1. **Deny-by-Default on AAD Mismatch:**
   Even if a user possesses legitimate read access to the database, decrypting Tenant A's ciphertext under Tenant B's session context fails inside the AES-GCM engine with `InvalidTag`.
2. **Rewrapping vs. Re-encryption:**
   When rotating a KEK from Version 1 to Version 2:
   $$\text{new\_wrapped\_dek} = \text{Wrap}(\text{Unwrap}(\text{wrapped\_dek}, \text{KEK}_{v1}), \text{KEK}_{v2})$$
   The application data ciphertext remains untouched; only the lightweight 32-byte DEK is rewrapped. This allows rotating millions of records in seconds without loading sensitive plaintext into memory.
3. **Process Restart Durability:**
   Because KEKs are stored in the persistent KMS provider, restarting the application process retains full decryption capability for all historical records.

---
*Architecture approved for implementation in Phase 13.*
