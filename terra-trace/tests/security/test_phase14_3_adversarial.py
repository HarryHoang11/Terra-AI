"""Phase 14.3 Independent Adversarial Security Verification Suite.

Tests and challenges:
1. AuthorizedKeyBroker Fail-Closed Access Control (Task A, D).
2. Direct KMS Provider Reference Bypass Resistance (Task D).
3. Signed ReconciliationCertificate & Inventory Digest Tamper-Resistance (Task E).
4. Atomic Keystore Writes, Crash Resilience & Thread Safety (Task F).
5. TokenRevocationStore Persistence & TTL Expiration (Task B).
6. Multi-Tenant Cryptographic Separation in Batch Rewrapping (Task H).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
import threading
import pytest

from packages.security.crypto_engine import (
    AuthenticationTagMismatchError,
    EncryptedFieldEnvelopeV2,
    EnterpriseFieldEncryptor,
    ReconciliationCertificate,
    RewrapReconciliationService,
    TenantContextMismatchError,
    sign_reconciliation_certificate,
    verify_reconciliation_certificate,
)
from packages.security.iam import (
    FileBackedTokenRevocationStore,
    IAMPolicyGate,
    InMemoryTokenRevocationStore,
    RolePermissionDeniedError,
    SecurityContext,
    SecurityPermission,
    SecurityRole,
    TenantSeparationViolationError,
    TokenReplayDetectedError,
    sign_security_context,
    verify_security_context,
)
from packages.security.kms_provider import (
    AuthorizedKeyBroker,
    FileBackedKMSProvider,
    KMSAccessDeniedError,
    KMSError,
    KeyStatus,
)


@pytest.fixture
def temp_sec_env():
    temp_dir = tempfile.mkdtemp(prefix="p14_3_test_")
    keystore_path = Path(temp_dir) / "test_keystore.enc"
    revocation_file = Path(temp_dir) / "revocation_store.json"
    signing_key = b"phase14-3-audit-signing-key-32b"
    yield keystore_path, revocation_file, signing_key
    if os.path.exists(temp_dir):
        shutil.rmtree(temp_dir, ignore_errors=True)


class TestAuthorizedKeyBrokerAdversarial:
    """Task A & D: Challenge AuthorizedKeyBroker fail-closed mediation."""

    def test_direct_provider_call_without_context_fails_closed_all_operations(self, temp_sec_env):
        keystore_path, _, _ = temp_sec_env
        raw_kms = FileBackedKMSProvider(storage_path=keystore_path, master_passphrase="SecPassword123!")
        broker = AuthorizedKeyBroker(raw_kms)

        # 1. generate_dek
        with pytest.raises(KMSAccessDeniedError, match="authenticated caller_context required"):
            broker.generate_dek("health-data-master", caller_context=None)

        # 2. wrap_dek
        with pytest.raises(KMSAccessDeniedError, match="authenticated caller_context required"):
            broker.wrap_dek(raw_dek=b"\x00" * 32, key_id="health-data-master", caller_context=None)

        # 3. unwrap_dek
        with pytest.raises(KMSAccessDeniedError, match="authenticated caller_context required"):
            broker.unwrap_dek(wrapped_dek=b"dummy", key_id="health-data-master", key_version=1, caller_context=None)

        # 4. rotate_key
        with pytest.raises(KMSAccessDeniedError, match="authenticated caller_context required"):
            broker.rotate_key("health-data-master", caller_context=None)

        # 5. revoke_key
        with pytest.raises(KMSAccessDeniedError, match="authenticated caller_context required"):
            broker.revoke_key("health-data-master", version=1, caller_context=None)

        # 6. transition_key_status
        with pytest.raises(KMSAccessDeniedError, match="authenticated caller_context required"):
            broker.transition_key_status("health-data-master", version=1, target_status=KeyStatus.RETIRED, caller_context=None)

        # 7. delete_key_version
        with pytest.raises(KMSAccessDeniedError, match="authenticated caller_context required"):
            broker.delete_key_version("health-data-master", version=1, caller_context=None)

    def test_unauthorized_role_denied_for_all_administrative_actions(self, temp_sec_env):
        keystore_path, _, _ = temp_sec_env
        raw_kms = FileBackedKMSProvider(storage_path=keystore_path, master_passphrase="SecPassword123!")
        broker = AuthorizedKeyBroker(raw_kms)

        unprivileged_ctx = SecurityContext(
            principal_id="unprivileged_user",
            role=SecurityRole.ENCRYPTION_WORKER,
            tenant_id="hospital_alpha",
        )

        with pytest.raises(RolePermissionDeniedError):
            broker.rotate_key("health-data-master", caller_context=unprivileged_ctx)

        with pytest.raises(RolePermissionDeniedError):
            broker.revoke_key("health-data-master", version=1, caller_context=unprivileged_ctx)

        with pytest.raises(RolePermissionDeniedError):
            broker.delete_key_version("health-data-master", version=1, caller_context=unprivileged_ctx)

        with pytest.raises(RolePermissionDeniedError):
            broker.transition_key_status(
                "health-data-master",
                version=1,
                target_status=KeyStatus.RETIRED,
                caller_context=unprivileged_ctx,
            )

    def test_field_encryptor_enforce_iam_wraps_in_broker_and_blocks_unauthorized_extraction(self, temp_sec_env):
        keystore_path, _, _ = temp_sec_env
        raw_kms = FileBackedKMSProvider(storage_path=keystore_path, master_passphrase="SecPassword123!")
        encryptor = EnterpriseFieldEncryptor(kms_provider=raw_kms, enforce_iam=True)

        assert isinstance(encryptor.kms, AuthorizedKeyBroker)

        # Direct unwrap through encryptor.kms without caller_context must fail
        with pytest.raises(KMSAccessDeniedError):
            encryptor.kms.unwrap_dek(wrapped_dek=b"dummy", key_id="health-data-master", key_version=1, caller_context=None)


class TestAtomicKeystoreAndCrashResilience:
    """Task F: FileBackedKMSProvider atomic file save and thread safety."""

    def test_atomic_file_write_uses_replace_and_preserves_keystore(self, temp_sec_env):
        keystore_path, _, _ = temp_sec_env
        kms = FileBackedKMSProvider(storage_path=keystore_path, master_passphrase="SecPassword123!")

        # Initial write
        kms.rotate_key("health-data-master")
        assert keystore_path.exists()
        original_size = keystore_path.stat().st_size
        assert original_size > 0

        # Rotate again
        kms.rotate_key("health-data-master")
        assert keystore_path.exists()
        new_size = keystore_path.stat().st_size
        assert new_size > original_size

        # Confirm no orphaned .tmp files left in directory
        tmp_files = list(keystore_path.parent.glob("*.tmp*"))
        assert len(tmp_files) == 0

    def test_concurrent_rotations_and_reads_thread_safety(self, temp_sec_env):
        keystore_path, _, _ = temp_sec_env
        kms = FileBackedKMSProvider(storage_path=keystore_path, master_passphrase="SecPassword123!")
        errors: list[Exception] = []

        def worker_task(thread_id: int):
            try:
                for i in range(5):
                    raw_dek, wrapped_dek, ver = kms.generate_dek("health-data-master")
                    assert len(raw_dek) == 32
                    assert len(wrapped_dek) > 0
                    assert ver >= 1
            except Exception as e:
                errors.append(e)

        threads = [threading.Thread(target=worker_task, args=(i,)) for i in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert len(errors) == 0, f"Thread safety errors occurred: {errors}"


class TestSignedReconciliationCertificateAdversarial:
    """Task E: Reconciliation certificate HMAC signature and digest verification."""

    def test_tampered_signature_rejected_on_retirement(self, temp_sec_env):
        keystore_path, _, signing_key = temp_sec_env
        kms = FileBackedKMSProvider(storage_path=keystore_path, master_passphrase="SecPassword123!")
        encryptor = EnterpriseFieldEncryptor(kms_provider=kms, signing_key=signing_key, enforce_iam=True)
        reconciler = RewrapReconciliationService(encryptor)

        admin_ctx = SecurityContext(
            principal_id="crypto_admin",
            role=SecurityRole.KEY_ROTATION_ADMIN,
            tenant_id="hospital_alpha",
        )

        cert = ReconciliationCertificate(
            key_id="health-data-master",
            from_version=1,
            to_version=2,
            total_envelopes=10,
            reconciled_envelopes=10,
            residual_dependencies=0,
            inventory_digest="dummy_digest",
            signature="forged_bad_signature_deadbeef",
            status="CERTIFIED",
        )

        with pytest.raises(KMSError, match="Cryptographic signature verification failed"):
            reconciler.retire_old_key_with_certificate(
                "health-data-master",
                old_version=1,
                certificate=cert,
                caller_context=admin_ctx,
            )

    def test_tampered_residual_dependencies_rejected(self, temp_sec_env):
        keystore_path, _, signing_key = temp_sec_env
        kms = FileBackedKMSProvider(storage_path=keystore_path, master_passphrase="SecPassword123!")
        encryptor = EnterpriseFieldEncryptor(kms_provider=kms, signing_key=signing_key, enforce_iam=True)
        reconciler = RewrapReconciliationService(encryptor)

        admin_ctx = SecurityContext(
            principal_id="crypto_admin",
            role=SecurityRole.KEY_ROTATION_ADMIN,
            tenant_id="hospital_alpha",
        )

        cert = ReconciliationCertificate(
            key_id="health-data-master",
            from_version=1,
            to_version=2,
            total_envelopes=10,
            reconciled_envelopes=8,
            residual_dependencies=2,
            inventory_digest="dummy_digest",
            status="FAILED",
        )

        with pytest.raises(KMSError, match="residual dependencies remain unmigrated"):
            reconciler.retire_old_key_with_certificate(
                "health-data-master",
                old_version=1,
                certificate=cert,
                caller_context=admin_ctx,
            )

    def test_inventory_digest_mismatch_rejected(self, temp_sec_env):
        keystore_path, _, signing_key = temp_sec_env
        kms = FileBackedKMSProvider(storage_path=keystore_path, master_passphrase="SecPassword123!")
        encryptor = EnterpriseFieldEncryptor(kms_provider=kms, signing_key=signing_key, enforce_iam=True)
        reconciler = RewrapReconciliationService(encryptor)

        admin_ctx = SecurityContext(
            principal_id="crypto_admin",
            role=SecurityRole.KEY_ROTATION_ADMIN,
            tenant_id="hospital_alpha",
        )

        cert = ReconciliationCertificate(
            key_id="health-data-master",
            from_version=1,
            to_version=2,
            total_envelopes=10,
            reconciled_envelopes=10,
            residual_dependencies=0,
            inventory_digest="actual_digest_abc",
            status="CERTIFIED",
        )
        cert = sign_reconciliation_certificate(cert, signing_key)

        with pytest.raises(KMSError, match="Inventory digest mismatch"):
            reconciler.retire_old_key_with_certificate(
                "health-data-master",
                old_version=1,
                certificate=cert,
                expected_inventory_digest="expected_digest_xyz",
                caller_context=admin_ctx,
            )


class TestTokenRevocationStorePersistence:
    """Task B: FileBackedTokenRevocationStore persistence, replay protection, and TTL purge."""

    def test_file_backed_revocation_store_survives_process_restart(self, temp_sec_env):
        _, revocation_file, signing_key = temp_sec_env

        # 1. First process instance records a token
        store1 = FileBackedTokenRevocationStore(storage_path=revocation_file)
        ctx = SecurityContext(
            principal_id="doc_1",
            role=SecurityRole.DECRYPTION_WORKER,
            tenant_id="hospital_alpha",
        )
        token = sign_security_context(ctx, signing_key)
        verified_ctx = verify_security_context(token, signing_key)

        # First consumption succeeds
        assert store1.record_and_check(verified_ctx.token_id, expires_at=verified_ctx.expires_at) is True
        assert store1.is_revoked_or_seen(verified_ctx.token_id) is True

        # 2. Simulate process exit and cold restart with new store instance
        del store1
        store2 = FileBackedTokenRevocationStore(storage_path=revocation_file)
        assert store2.is_revoked_or_seen(verified_ctx.token_id) is True

        # 3. Verification with store2 must detect replay/revocation
        with pytest.raises(TokenReplayDetectedError):
            verify_security_context(token, signing_key, revocation_store=store2)

    def test_token_revocation_ttl_cleanup(self, temp_sec_env):
        _, revocation_file, _ = temp_sec_env
        store = FileBackedTokenRevocationStore(storage_path=revocation_file)

        # Record an already expired token
        past_expiration = datetime.now(timezone.utc) - timedelta(seconds=10)
        store.record_and_check("expired_jti_123", expires_at=past_expiration)

        # An active token
        future_expiration = datetime.now(timezone.utc) + timedelta(hours=1)
        store.record_and_check("active_jti_456", expires_at=future_expiration)

        # Trigger purge
        store._purge_expired()

        assert store.is_revoked_or_seen("expired_jti_123") is False
        assert store.is_revoked_or_seen("active_jti_456") is True


class TestMultiTenantBatchRewrappingIsolation:
    """Task H: Multi-tenant boundaries during batch DEK rewrapping."""

    def test_batch_rewrapping_rejects_cross_tenant_envelope(self, temp_sec_env):
        keystore_path, _, signing_key = temp_sec_env
        kms = FileBackedKMSProvider(storage_path=keystore_path, master_passphrase="SecPassword123!")
        encryptor = EnterpriseFieldEncryptor(kms_provider=kms, signing_key=signing_key, enforce_iam=True)
        reconciler = RewrapReconciliationService(encryptor)

        ctx_enc_a = SecurityContext(
            principal_id="enc_worker_a",
            role=SecurityRole.ENCRYPTION_WORKER,
            tenant_id="hospital_alpha",
        )
        ctx_enc_b = SecurityContext(
            principal_id="enc_worker_b",
            role=SecurityRole.ENCRYPTION_WORKER,
            tenant_id="hospital_beta",
        )
        ctx_admin_a = SecurityContext(
            principal_id="admin_a",
            role=SecurityRole.KEY_ROTATION_ADMIN,
            tenant_id="hospital_alpha",
        )

        # Encrypt an envelope for hospital_alpha
        env_a = encryptor.encrypt(
            plaintext="diagnosis_alpha",
            tenant_id="hospital_alpha",
            caller_context=ctx_enc_a,
        )

        # Encrypt an envelope for hospital_beta
        env_b = encryptor.encrypt(
            plaintext="diagnosis_beta",
            tenant_id="hospital_beta",
            caller_context=ctx_enc_b,
        )

        # Admin for hospital_alpha attempts to rewrap a batch containing tenant_beta's envelope
        with pytest.raises(TenantSeparationViolationError, match="Cannot rewrap envelope belonging to tenant 'hospital_beta'"):
            reconciler.rewrap_and_reconcile_batch(
                envelopes=[env_a, env_b],
                target_key_version=2,
                caller_context=ctx_admin_a,
            )
