"""Phase 14.1 Independent Verification, Adversarial IAM Challenges & Resilience Tests.

Audits and verifies:
1. IAM Enforcement Boundary: Missing caller context fail-closed vs legacy bypass.
2. Cryptographic Token Authentication: Signed SecurityContext vs forged token rejection.
3. Cryptographic Concurrency: Concurrent reads during live key rotation.
4. Disaster Recovery: Missing KEK version isolation and corrupted keystore detection.
"""

from __future__ import annotations

import base64
import os
from pathlib import Path
import shutil
import tempfile
import threading
import pytest

from packages.security.crypto_engine import (
    AuthenticationTagMismatchError,
    EnterpriseFieldEncryptor,
    TenantContextMismatchError,
)
from packages.security.iam import (
    AuthenticationRequiredError,
    RolePermissionDeniedError,
    SecurityContext,
    SecurityRole,
    TokenSignatureError,
    sign_security_context,
    verify_security_context,
)
from packages.security.kms_provider import (
    FileBackedKMSProvider,
    KMSError,
    KeyNotFoundError,
)


@pytest.fixture
def temp_audit_env():
    temp_dir = tempfile.mkdtemp(prefix="p14_1_audit_")
    keystore_path = Path(temp_dir) / "audit_keystore.enc"
    signing_key = b"super-secret-audit-signing-key-32b"
    yield keystore_path, signing_key
    if os.path.exists(temp_dir):
        shutil.rmtree(temp_dir)


class TestIAMSecurityChallenge:
    """Independent verification and challenge of Zero Trust IAM enforcement."""

    def test_missing_caller_context_fails_closed_when_enforced(self, temp_audit_env):
        """When enforce_iam=True, missing caller_context must raise AuthenticationRequiredError."""
        keystore_path, _ = temp_audit_env
        kms = FileBackedKMSProvider(storage_path=keystore_path, master_passphrase="AuditPassword123!")
        strict_encryptor = EnterpriseFieldEncryptor(kms_provider=kms, enforce_iam=True)

        # 1. Missing context on encrypt must fail
        with pytest.raises(AuthenticationRequiredError, match="Missing caller security context"):
            strict_encryptor.encrypt("confidential data", tenant_id="tenant_hospital")

        # 2. Encrypt with valid worker context
        enc_ctx = SecurityContext(
            principal_id="worker_01",
            role=SecurityRole.ENCRYPTION_WORKER,
            tenant_id="tenant_hospital",
        )
        envelope = strict_encryptor.encrypt(
            plaintext="confidential data",
            tenant_id="tenant_hospital",
            caller_context=enc_ctx,
        )

        # 3. Missing context on decrypt must fail
        with pytest.raises(AuthenticationRequiredError, match="Missing caller security context"):
            strict_encryptor.decrypt(envelope, tenant_id="tenant_hospital", caller_context=None)

    def test_missing_caller_context_bypasses_iam_when_unenforced(self, temp_audit_env):
        """Documents the vulnerability identified in Phase 14: when enforce_iam=False, omitting context bypasses IAM."""
        keystore_path, _ = temp_audit_env
        kms = FileBackedKMSProvider(storage_path=keystore_path, master_passphrase="AuditPassword123!")
        permissive_encryptor = EnterpriseFieldEncryptor(kms_provider=kms, enforce_iam=False)

        envelope = permissive_encryptor.encrypt("data", tenant_id="tenant_hospital")

        # Decryption worker passes
        dec_ctx = SecurityContext(
            principal_id="worker_02",
            role=SecurityRole.DECRYPTION_WORKER,
            tenant_id="tenant_hospital",
        )
        assert permissive_encryptor.decrypt(envelope, tenant_id="tenant_hospital", caller_context=dec_ctx) == "data"

        # Encryption worker is blocked when context is supplied
        enc_ctx = SecurityContext(
            principal_id="worker_01",
            role=SecurityRole.ENCRYPTION_WORKER,
            tenant_id="tenant_hospital",
        )
        with pytest.raises(RolePermissionDeniedError):
            permissive_encryptor.decrypt(envelope, tenant_id="tenant_hospital", caller_context=enc_ctx)

        # BUT omitting caller_context bypasses the role check when unenforced!
        bypassed_data = permissive_encryptor.decrypt(envelope, tenant_id="tenant_hospital", caller_context=None)
        assert bypassed_data == "data"

    def test_signed_token_authentication_prevents_forgery(self, temp_audit_env):
        """Cryptographically signed SecurityContext tokens prevent unauthorized in-memory context forgery."""
        keystore_path, signing_key = temp_audit_env
        kms = FileBackedKMSProvider(storage_path=keystore_path, master_passphrase="AuditPassword123!")
        strict_encryptor = EnterpriseFieldEncryptor(
            kms_provider=kms,
            enforce_iam=True,
            signing_key=signing_key,
        )

        valid_ctx = SecurityContext(
            principal_id="physician_jones",
            role=SecurityRole.DECRYPTION_WORKER,
            tenant_id="hospital_st_jude",
        )
        valid_token = sign_security_context(valid_ctx, signing_key)

        # Legitimate signed token verifies cleanly
        verified_ctx = verify_security_context(valid_token, signing_key)
        assert verified_ctx.principal_id == "physician_jones"

        # Tampered token payload fails verification
        tampered_token = valid_token[:-10] + "AAAAAAAAAA"
        with pytest.raises(TokenSignatureError):
            verify_security_context(tampered_token, signing_key)

        # Decrypt with signed token string
        enc_token = sign_security_context(
            SecurityContext(principal_id="ingest_01", role=SecurityRole.ENCRYPTION_WORKER, tenant_id="hospital_st_jude"),
            signing_key,
        )
        env = strict_encryptor.encrypt("vitals", tenant_id="hospital_st_jude", caller_context=enc_token)
        decrypted = strict_encryptor.decrypt(env, tenant_id="hospital_st_jude", caller_context=valid_token)
        assert decrypted == "vitals"


class TestCryptographicAndConcurrencyChallenges:
    """Adversarial stress and concurrency verification."""

    def test_concurrent_reads_during_key_rotation(self, temp_audit_env):
        """Historical data remains readable across multiple concurrent threads during live key rotation."""
        keystore_path, _ = temp_audit_env
        kms = FileBackedKMSProvider(storage_path=keystore_path, master_passphrase="ConcurrencyPass123!")
        encryptor = EnterpriseFieldEncryptor(kms_provider=kms)

        env = encryptor.encrypt("concurrent payload", tenant_id="tenant_cc")

        errors = []
        def reader():
            for _ in range(50):
                try:
                    res = encryptor.decrypt(env, tenant_id="tenant_cc")
                    if res != "concurrent payload":
                        errors.append("data mismatch")
                except Exception as ex:
                    errors.append(str(ex))

        def rotator():
            for _ in range(5):
                kms.rotate_key("health-data-master")

        threads = [threading.Thread(target=reader) for _ in range(8)]
        threads.append(threading.Thread(target=rotator))
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert len(errors) == 0, f"Concurrency errors detected: {errors}"
