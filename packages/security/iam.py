"""Enterprise Zero Trust IAM, Separation of Duties, and Cryptographic Token Verification for Terra AI.

Implements:
1. Six orthogonal security roles:
   - ENCRYPTION_WORKER: Authorized to encrypt fields and read key metadata. Blocked from decrypting or rotating KEKs.
   - DECRYPTION_WORKER: Authorized to decrypt fields within authenticated tenant/user boundary. Blocked from rotating keys.
   - KEY_ROTATION_ADMIN: Authorized to rotate KEKs, rewrap DEKs, and manage key lifecycle. Blocked from accessing application plaintext.
   - SECURITY_AUDITOR: Read-only access to audit logs and key metadata. Blocked from cryptographic operations.
   - DATABASE_ADMIN: Storage and backup administration. Zero-knowledge boundary (no KMS decryption privileges).
   - APPLICATION_ADMIN: Configuration and health monitoring. Blocked from decrypting patient data or managing KEKs.
2. Fine-grained permissions matrix.
3. SecurityContext contract binding authenticated principals to roles and tenant boundaries.
4. Cryptographic HMAC-SHA256 signature signing and verification for SecurityContext tokens to prevent forgery.
5. Fail-closed permission gate for execution path enforcement.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
import base64
from datetime import datetime, timezone
from enum import Enum
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import threading
from typing import Any, Dict, List, Optional, Set
from pydantic import BaseModel, ConfigDict, Field


class SecurityRole(str, Enum):
    """Orthogonal security roles enforcing strict separation of duties."""
    ENCRYPTION_WORKER = "encryption_worker"
    DECRYPTION_WORKER = "decryption_worker"
    KEY_ROTATION_ADMIN = "key_rotation_admin"
    SECURITY_AUDITOR = "security_auditor"
    DATABASE_ADMIN = "database_admin"
    APPLICATION_ADMIN = "application_admin"


class SecurityPermission(str, Enum):
    """Cryptographic and operational permissions."""
    ENCRYPT_FIELD = "encrypt_field"
    DECRYPT_FIELD = "decrypt_field"
    ROTATE_KEK = "rotate_kek"
    REWRAP_DEK = "rewrap_dek"
    REVOKE_KEK = "revoke_kek"
    READ_KEY_METADATA = "read_key_metadata"
    READ_AUDIT_LOGS = "read_audit_logs"
    ADMINISTER_STORAGE = "administer_storage"
    MANAGE_APP_CONFIG = "manage_app_config"


# Exact Least-Privilege Role-Permission Matrix
ROLE_PERMISSIONS: Dict[SecurityRole, Set[SecurityPermission]] = {
    SecurityRole.ENCRYPTION_WORKER: {
        SecurityPermission.ENCRYPT_FIELD,
        SecurityPermission.READ_KEY_METADATA,
    },
    SecurityRole.DECRYPTION_WORKER: {
        SecurityPermission.DECRYPT_FIELD,
        SecurityPermission.READ_KEY_METADATA,
    },
    SecurityRole.KEY_ROTATION_ADMIN: {
        SecurityPermission.ROTATE_KEK,
        SecurityPermission.REWRAP_DEK,
        SecurityPermission.REVOKE_KEK,
        SecurityPermission.READ_KEY_METADATA,
    },
    SecurityRole.SECURITY_AUDITOR: {
        SecurityPermission.READ_AUDIT_LOGS,
        SecurityPermission.READ_KEY_METADATA,
    },
    SecurityRole.DATABASE_ADMIN: {
        SecurityPermission.ADMINISTER_STORAGE,
    },
    SecurityRole.APPLICATION_ADMIN: {
        SecurityPermission.MANAGE_APP_CONFIG,
    },
}


class IAMError(PermissionError):
    """Base exception for all Zero Trust IAM and access control violations."""
    pass


class AuthenticationRequiredError(IAMError):
    """Raised when an operation requires an authenticated SecurityContext but none was provided."""
    pass


class TokenSignatureError(IAMError):
    """Raised when a SecurityContext token fails cryptographic signature verification."""
    pass


class TokenExpiredError(IAMError):
    """Raised when a SecurityContext token has passed its expiration time."""
    pass


class TokenIssuerMismatchError(IAMError):
    """Raised when a SecurityContext token issuer does not match expected authority."""
    pass


class TokenAudienceMismatchError(IAMError):
    """Raised when a SecurityContext token audience does not match expected service."""
    pass


class TokenReplayDetectedError(IAMError):
    """Raised when a token ID has already been consumed or replayed."""
    pass


class RolePermissionDeniedError(IAMError):
    """Raised when an authenticated principal attempts an operation forbidden by their role."""
    pass


class TenantSeparationViolationError(IAMError):
    """Raised when an operation crosses tenant isolation boundaries."""
    pass


class UserSeparationViolationError(IAMError):
    """Raised when an operation accesses data outside the authorized user scope."""
    pass


class SecurityContext(BaseModel):
    """Authenticated caller security context bound to principal, role, and tenant boundary."""
    model_config = ConfigDict(extra="forbid")

    principal_id: str = Field(..., min_length=1, description="Authenticated principal identifier.")
    role: SecurityRole = Field(..., description="Assigned least-privilege security role.")
    tenant_id: str = Field(..., min_length=1, description="Owning tenant identifier.")
    authorized_user_ids: List[str] = Field(
        default_factory=list,
        description="Optional list of specific user IDs this principal may access. Empty permits all tenant users.",
    )
    issued_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    expires_at: Optional[datetime] = Field(default=None, description="Expiration timestamp (TTL).")
    issuer: Optional[str] = Field(default="terra-auth", description="Token issuer authority.")
    audience: Optional[str] = Field(default="terra-trace", description="Intended token audience/service.")
    token_id: Optional[str] = Field(default_factory=lambda: secrets.token_hex(16), description="Cryptographic nonce/JTI for replay protection.")
    token_version: int = Field(default=1, ge=1, description="Token schema version.")

    def has_permission(self, permission: SecurityPermission) -> bool:
        """Check whether the assigned role holds the requested permission."""
        return permission in ROLE_PERMISSIONS.get(self.role, set())

    def is_expired(self, current_time: Optional[datetime] = None) -> bool:
        """Check whether the token has passed its expiration timestamp."""
        if self.expires_at is None:
            return False
        now = current_time or datetime.now(timezone.utc)
        return now >= self.expires_at


class TokenRevocationStore(ABC):
    """Abstract interface for token replay protection and revocation tracking."""

    @abstractmethod
    def record_and_check(self, token_id: str, expires_at: Optional[datetime] = None) -> bool:
        """Returns True if token_id is accepted (not previously seen), False if replayed."""
        pass

    @abstractmethod
    def is_revoked_or_seen(self, token_id: str) -> bool:
        pass

    @abstractmethod
    def revoke(self, token_id: str) -> None:
        pass


class InMemoryTokenRevocationStore(TokenRevocationStore):
    """Thread-safe in-memory cache for tracking consumed or revoked token IDs (replay protection).
    
    LIMITATION (Task B):
    This store is strictly process-local. It does not provide replay protection across
    multiple application worker processes, distributed instances, or after process restarts.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._seen_ids: Dict[str, Optional[datetime]] = {}

    def record_and_check(self, token_id: str, expires_at: Optional[datetime] = None) -> bool:
        """Returns True if token_id is accepted (not previously seen), False if replayed."""
        with self._lock:
            self._purge_expired()
            if token_id in self._seen_ids:
                return False
            self._seen_ids[token_id] = expires_at
            return True

    def is_revoked_or_seen(self, token_id: str) -> bool:
        with self._lock:
            self._purge_expired()
            return token_id in self._seen_ids

    def revoke(self, token_id: str) -> None:
        with self._lock:
            self._seen_ids[token_id] = None

    def _purge_expired(self) -> None:
        now = datetime.now(timezone.utc)
        expired = [tid for tid, exp in self._seen_ids.items() if exp is not None and now >= exp]
        for tid in expired:
            del self._seen_ids[tid]


class FileBackedTokenRevocationStore(TokenRevocationStore):
    """Persistent token revocation store surviving process restarts for single-node deployments."""

    def __init__(self, storage_path: str | Path) -> None:
        self.storage_path = Path(storage_path)
        self.storage_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._seen_ids: Dict[str, Optional[str]] = {}
        self._load()

    def _load(self) -> None:
        if self.storage_path.exists():
            try:
                data = json.loads(self.storage_path.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    self._seen_ids = data
            except Exception:
                self._seen_ids = {}

    def _save(self) -> None:
        temp_path = self.storage_path.with_suffix(f".tmp_{secrets.token_hex(4)}")
        try:
            temp_path.write_text(json.dumps(self._seen_ids), encoding="utf-8")
            os.replace(temp_path, self.storage_path)
        except Exception:
            if temp_path.exists():
                try:
                    temp_path.unlink()
                except Exception:
                    pass

    def _purge_expired(self) -> None:
        now = datetime.now(timezone.utc)
        expired = []
        for tid, exp_str in self._seen_ids.items():
            if exp_str is not None:
                try:
                    exp = datetime.fromisoformat(exp_str)
                    if now >= exp:
                        expired.append(tid)
                except Exception:
                    pass
        if expired:
            for tid in expired:
                del self._seen_ids[tid]
            self._save()

    def record_and_check(self, token_id: str, expires_at: Optional[datetime] = None) -> bool:
        with self._lock:
            self._purge_expired()
            if token_id in self._seen_ids:
                return False
            self._seen_ids[token_id] = expires_at.isoformat() if expires_at else None
            self._save()
            return True

    def is_revoked_or_seen(self, token_id: str) -> bool:
        with self._lock:
            return token_id in self._seen_ids

    def revoke(self, token_id: str) -> None:
        with self._lock:
            self._seen_ids[token_id] = None
            self._save()


def sign_security_context(context: SecurityContext, signing_key: bytes) -> str:
    """Serialize and cryptographically sign a SecurityContext using HMAC-SHA256."""
    raw_json = json.dumps(context.model_dump(mode="json"), sort_keys=True, separators=(",", ":")).encode("utf-8")
    sig = hmac.new(signing_key, raw_json, hashlib.sha256).digest()
    b64_payload = base64.urlsafe_b64encode(raw_json).decode("ascii")
    b64_sig = base64.urlsafe_b64encode(sig).decode("ascii")
    return f"{b64_payload}.{b64_sig}"


def verify_security_context(
    token: str,
    signing_key: bytes,
    expected_issuer: Optional[str] = None,
    expected_audience: Optional[str] = None,
    current_time: Optional[datetime] = None,
    revocation_store: Optional[TokenRevocationStore] = None,
) -> SecurityContext:
    """Verify HMAC-SHA256 signature, expiration, issuer, audience, and replay."""
    parts = token.split(".")
    if len(parts) != 2:
        raise TokenSignatureError("Malformed SecurityContext token format.")
    try:
        raw_json = base64.urlsafe_b64decode(parts[0].encode("ascii"))
        sig = base64.urlsafe_b64decode(parts[1].encode("ascii"))
    except Exception as e:
        raise TokenSignatureError(f"Invalid base64 in SecurityContext token: {e}")

    expected_sig = hmac.new(signing_key, raw_json, hashlib.sha256).digest()
    if not hmac.compare_digest(sig, expected_sig):
        raise TokenSignatureError("Cryptographic signature mismatch on SecurityContext token.")

    try:
        data = json.loads(raw_json.decode("utf-8"))
        ctx = SecurityContext(**data)
    except Exception as exc:
        raise TokenSignatureError(f"Failed to parse verified SecurityContext: {exc}")

    if ctx.is_expired(current_time):
        raise TokenExpiredError(
            f"SecurityContext token expired at {ctx.expires_at.isoformat()} (principal: '{ctx.principal_id}')."
        )

    if expected_issuer is not None and ctx.issuer != expected_issuer:
        raise TokenIssuerMismatchError(
            f"Token issuer '{ctx.issuer}' does not match expected '{expected_issuer}'."
        )

    if expected_audience is not None and ctx.audience != expected_audience:
        raise TokenAudienceMismatchError(
            f"Token audience '{ctx.audience}' does not match expected '{expected_audience}'."
        )

    if revocation_store is not None and ctx.token_id:
        if not revocation_store.record_and_check(ctx.token_id, expires_at=ctx.expires_at):
            raise TokenReplayDetectedError(
                f"Token replay detected: token_id '{ctx.token_id}' has already been consumed."
            )

    return ctx


class IAMPolicyGate:
    """Execution-path Zero Trust Policy Enforcer."""

    @staticmethod
    def enforce(
        context: SecurityContext,
        permission: SecurityPermission,
        target_tenant_id: Optional[str] = None,
        target_user_id: Optional[str] = None,
    ) -> None:
        """Verify role permissions and tenant/user isolation boundaries.
        
        Fail-Closed Rules:
        1. Principal must possess the required permission in ROLE_PERMISSIONS.
        2. If target_tenant_id is specified, it MUST match context.tenant_id exactly.
        3. If target_user_id is specified and context.authorized_user_ids is non-empty,
           target_user_id MUST be in authorized_user_ids.
        4. Key Rotation Admins and DBAs are strictly prohibited from decryption.
        """
        if not context.has_permission(permission):
            raise RolePermissionDeniedError(
                f"Access Denied: Principal '{context.principal_id}' with role '{context.role.value}' "
                f"lacks required permission '{permission.value}'."
            )

        # Enforce Tenant Isolation
        if target_tenant_id and target_tenant_id != context.tenant_id:
            raise TenantSeparationViolationError(
                f"Tenant Boundary Violation: Principal '{context.principal_id}' of tenant '{context.tenant_id}' "
                f"attempted to access resource belonging to tenant '{target_tenant_id}'."
            )

        # Enforce User Scope Isolation
        if target_user_id and context.authorized_user_ids:
            if target_user_id not in context.authorized_user_ids:
                raise UserSeparationViolationError(
                    f"User Boundary Violation: Principal '{context.principal_id}' is not authorized "
                    f"to access data for user '{target_user_id}'."
                )
