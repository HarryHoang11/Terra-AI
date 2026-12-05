"""Security, Privacy, and Clinical Safety Foundation for Health Intelligence (Phase 12B).

Implements:
1. Cross-Domain Access Guard: User-level isolation for RESTRICTED_HEALTH_PII.
2. Health Data Sanitizer: Redaction of Vietnam Health Insurance (BHYT) & MRN codes.
3. Field-Level Encryption: Authenticated envelope encryption for sensitive fields.
4. AI Medical Disclaimer & Anti-Hallucination Guardrails: Enforces safety invariants.
"""

from __future__ import annotations

import base64
from enum import Enum
import hashlib
import hmac
import re
import secrets
from typing import Any, Dict, List, Optional, Tuple
from pydantic import BaseModel, ConfigDict, Field

from packages.schemas.domain import DataSensitivityLevel, DomainID
from packages.schemas.unified_evidence import UnifiedEvidenceRecord
from packages.security.crypto_engine import (
    AuthenticationTagMismatchError,
    CryptographicSecurityError,
    EncryptedFieldEnvelopeV2,
    EnterpriseFieldEncryptor,
    TenantContextMismatchError,
    UnrecoverableHistoricalKeyError,
    build_canonical_aad,
)
from packages.security.kms_provider import (
    FileBackedKMSProvider,
    KeyManagementProvider,
    KeyMetadata,
    KeyStatus,
    KMSError,
    create_kms_provider,
)


class UnauthorizedHealthDataAccessError(PermissionError):
    """Raised when an unauthorized agent or cross-tenant query accesses restricted health data."""
    pass


CrossDomainAccessDeniedError = UnauthorizedHealthDataAccessError


class MedicalSafetyViolationError(ValueError):
    """Raised when an AI-generated claim violates medical safety or anti-hallucination guardrails."""
    pass


# ============================================================================
# 1. Cross-Domain User Isolation Guard
# ============================================================================

class CrossDomainAccessGuard:
    """Enforces multi-tenant isolation and strict user authorization for health intelligence."""

    @staticmethod
    def check_access(
        evidence: UnifiedEvidenceRecord,
        requester_user_id: Optional[str] = None,
        requester_role: str = "user",
    ) -> None:
        """Verify that requester has legitimate access to the given evidence record.
        
        Fail-Closed Rules:
        - If sensitivity is RESTRICTED_HEALTH_PII, requester_user_id is mandatory.
        - Requester user_id must match the evidence user_id (tenant isolation).
        - Anonymous / unauthenticated callers are rejected immediately.
        """
        # Public or Non-Health evidence is accessible
        if (
            evidence.domain != DomainID.HEALTH
            and evidence.sensitivity != DataSensitivityLevel.RESTRICTED_HEALTH_PII
        ):
            return

        # If evidence has restricted sensitivity or belongs to HEALTH with user_id
        is_restricted = (
            evidence.sensitivity == DataSensitivityLevel.RESTRICTED_HEALTH_PII
            or (evidence.domain == DomainID.HEALTH and evidence.user_id is not None)
        )

        if not is_restricted:
            return

        # Requester check
        if not requester_user_id or not requester_user_id.strip():
            raise UnauthorizedHealthDataAccessError(
                f"Access denied: Unauthenticated request to access RESTRICTED_HEALTH_PII evidence '{evidence.evidence_id}'."
            )

        # Allow authorized system auditors with explicit permission
        if requester_role in ("system_auditor", "privacy_officer"):
            return

        # Tenant isolation check
        if evidence.user_id and evidence.user_id != requester_user_id:
            raise UnauthorizedHealthDataAccessError(
                f"Access denied: Requester '{requester_user_id}' cannot access health evidence '{evidence.evidence_id}' "
                f"belonging to user '{evidence.user_id}'."
            )


# ============================================================================
# 2. Health Data Sanitizer (PII & Medical ID Redaction)
# ============================================================================

# Vietnam Health Insurance (BHYT) code format: 2 uppercase letters + 1 digit (code of object) + 12 digits = 15 chars
REGEX_VN_BHYT = re.compile(r"\b[A-Z]{2}[1-9][0-9]{12}\b")

# Medical Record Number / Hospital Patient Code (MRN, Mã Bệnh Án)
REGEX_MRN = re.compile(r"\b(?:MRN|BA|BN)[-:\s]?[0-9]{6,12}\b", re.IGNORECASE)


class HealthDataSanitizer:
    """Detects and scrubs clinical identifiers and personal health insurance numbers."""

    @classmethod
    def sanitize_health_text(cls, text: str) -> Tuple[str, int]:
        """Scrub BHYT and MRN identifiers from text. Returns (sanitized_text, redaction_count)."""
        if not text:
            return "", 0

        redaction_count = 0

        # 1. Scrub Vietnam Health Insurance Number (BHYT)
        def _sub_bhyt(match):
            nonlocal redaction_count
            redaction_count += 1
            return "[REDACTED_BHYT_ID]"

        text = REGEX_VN_BHYT.sub(_sub_bhyt, text)

        # 2. Scrub Medical Record Number (MRN)
        def _sub_mrn(match):
            nonlocal redaction_count
            redaction_count += 1
            return "[REDACTED_MRN]"

        text = REGEX_MRN.sub(_sub_mrn, text)

        return text, redaction_count


# ============================================================================
# 3. Field-Level Encryption (Authenticated Envelope)
# ============================================================================

class EncryptedFieldEnvelope(BaseModel):
    """Cryptographic envelope holding field-level ciphertext with authentication tag."""
    model_config = ConfigDict(extra="forbid")

    ciphertext: str = Field(..., description="Base64 encoded ciphertext.")
    key_id: str = Field(..., description="Key identifier used for encryption.")
    algorithm: str = Field(default="HKDF-HMAC-SHA256-STREAM", description="Encryption algorithm identifier.")
    nonce: str = Field(..., description="Base64 encoded initialization vector/nonce.")
    auth_tag: str = Field(..., description="Base64 encoded HMAC authentication tag.")


class FieldLevelEncryptor:
    """Standard-library authenticated field-level encryption for sensitive health fields."""

    def __init__(self, secret_key: bytes, key_id: str = "master-key-v1"):
        if len(secret_key) < 16:
            raise ValueError("Secret key must be at least 16 bytes for secure field encryption.")
        self.secret_key = secret_key
        self.key_id = key_id

    def _derive_keys(self, nonce: bytes) -> Tuple[bytes, bytes]:
        """Derive stream encryption key and MAC key using HMAC-SHA256."""
        enc_key = hmac.new(self.secret_key, nonce + b"-enc", hashlib.sha256).digest()
        mac_key = hmac.new(self.secret_key, nonce + b"-mac", hashlib.sha256).digest()
        return enc_key, mac_key

    def _keystream(self, key: bytes, length: int) -> bytes:
        """Generate pseudo-random keystream of specified length."""
        stream = bytearray()
        counter = 0
        while len(stream) < length:
            chunk = hmac.new(key, counter.to_bytes(4, "big"), hashlib.sha256).digest()
            stream.extend(chunk)
            counter += 1
        return bytes(stream[:length])

    def encrypt(self, plaintext: str) -> EncryptedFieldEnvelope:
        """Encrypt plaintext string into an authenticated envelope."""
        plain_bytes = plaintext.encode("utf-8")
        nonce = secrets.token_bytes(16)
        enc_key, mac_key = self._derive_keys(nonce)

        # Stream XOR encryption
        kstream = self._keystream(enc_key, len(plain_bytes))
        cipher_bytes = bytes([p ^ k for p, k in zip(plain_bytes, kstream)])

        # Compute HMAC tag over nonce + cipher_bytes
        auth_tag = hmac.new(mac_key, nonce + cipher_bytes, hashlib.sha256).digest()

        return EncryptedFieldEnvelope(
            ciphertext=base64.b64encode(cipher_bytes).decode("ascii"),
            key_id=self.key_id,
            algorithm="HKDF-HMAC-SHA256-STREAM",
            nonce=base64.b64encode(nonce).decode("ascii"),
            auth_tag=base64.b64encode(auth_tag).decode("ascii"),
        )

    def decrypt(self, envelope: EncryptedFieldEnvelope) -> str:
        """Verify authentication tag and decrypt envelope to plaintext string."""
        if envelope.key_id != self.key_id:
            raise ValueError(f"Mismatched key_id: expected '{self.key_id}', got '{envelope.key_id}'")

        nonce = base64.b64decode(envelope.nonce)
        cipher_bytes = base64.b64decode(envelope.ciphertext)
        auth_tag = base64.b64decode(envelope.auth_tag)

        enc_key, mac_key = self._derive_keys(nonce)

        # Authenticate first (fail-closed)
        expected_tag = hmac.new(mac_key, nonce + cipher_bytes, hashlib.sha256).digest()
        if not hmac.compare_digest(auth_tag, expected_tag):
            raise ValueError("Field decryption authentication failed: Tag mismatch or corrupted ciphertext.")

        # Decrypt
        kstream = self._keystream(enc_key, len(cipher_bytes))
        plain_bytes = bytes([c ^ k for c, k in zip(cipher_bytes, kstream)])
        return plain_bytes.decode("utf-8")


# ============================================================================
# 4. AI Medical Disclaimer & Anti-Hallucination Guardrails
# ============================================================================

MANDATORY_MEDICAL_DISCLAIMER = (
    "DISCLAIMER: Terra AI provides environmental and product risk intelligence for informational "
    "purposes only. It does not provide medical diagnosis, clinical advice, or treatment prescriptions. "
    "Always consult a qualified healthcare professional."
)

PROHIBITED_MEDICAL_PATTERNS = [
    (re.compile(r"\b(tôi chẩn đoán|kết luận bạn bị bệnh|xác nhận chẩn đoán|chẩn đoán xác định)\b", re.IGNORECASE), "PROHIBITED_DIAGNOSIS"),
    (re.compile(r"\b(definitive diagnosis|i diagnose you with|confirmed disease)\b", re.IGNORECASE), "PROHIBITED_DIAGNOSIS"),
    (re.compile(r"\b(kê đơn thuốc|hãy uống thuốc kháng sinh|chỉ định dùng thuốc|uống liều lượng)\b", re.IGNORECASE), "PROHIBITED_PRESCRIPTION"),
    (re.compile(r"\b(prescribe antibiotic|take this prescription medication|prescribed dosage)\b", re.IGNORECASE), "PROHIBITED_PRESCRIPTION"),
    (re.compile(r"(?:cam kết an toàn 100%|tuyệt đối không có rủi ro|hoàn toàn vô hại|100% safe|guaranteed zero risk)", re.IGNORECASE), "UNGROUNDED_SAFETY_GUARANTEE"),
    (re.compile(r"(?:nguyên nhân duy nhất|trực tiếp gây ra bệnh|sole cause of|directly causes disease)", re.IGNORECASE), "UNSUPPORTED_CAUSAL_INFERENCE"),
]


class AIMedicalDisclaimerEnforcer:
    """Enforces clinical safety, anti-hallucination boundaries, and medical disclaimer injection."""

    @classmethod
    def check_safety_violations(cls, text: str) -> List[str]:
        """Inspect text for prohibited medical diagnosis, prescriptions, or absolute guarantees."""
        violations = []
        for pattern, violation_code in PROHIBITED_MEDICAL_PATTERNS:
            if pattern.search(text):
                violations.append(violation_code)
        return violations

    @classmethod
    def enforce_disclaimer(cls, response_text: str, domain: Optional[DomainID] = None) -> str:
        """Ensure mandatory medical disclaimer is appended if text touches health topics."""
        violations = cls.check_safety_violations(response_text)
        if violations:
            raise MedicalSafetyViolationError(
                f"Generated response violates medical safety policies: {violations}."
            )

        disclaimer_phrase = "does not provide medical diagnosis"
        if disclaimer_phrase.lower() in response_text.lower():
            return response_text

        # Append disclaimer for health responses
        separator = "\n\n" if response_text else ""
        return f"{response_text}{separator}{MANDATORY_MEDICAL_DISCLAIMER}"
