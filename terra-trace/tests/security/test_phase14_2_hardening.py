"""Phase 14.2 Security Hardening, Cryptographic Lifecycle & Production Readiness Tests.

Covers:
1. SecurityContext Token Hardening: Expiration (TTL), Issuer/Audience verification, Replay Protection (JTI).
2. Key Lifecycle State Machine: NIST SP 800-57 transitions (ACTIVE -> ROTATING -> REWRAPPING -> RETIRED -> DELETED).
3. 100-Record DEK Rewrap Reconciliation: Verifiable zero-data-loss key retirement preventing SEC-14-01 loss scenario.
4. Direct KMS Provider Access Control: AuthorizedKeyBroker Zero Trust IAM mediation.
5. Disaster Recovery Salt Invariant: Corrupted/missing salt detection with keystore preservation.
6. Production Environment Auto-Enforcement: TERRA_ENV=production automatically locks down IAM.
"""

from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import shutil
import tempfile
import pytest

from packages.security.crypto_engine import (
    AuthenticationTagMismatchError,
    EncryptedFieldEnvelopeV2,
    EnterpriseFieldEncryptor,
    ReconciliationCertificate,
    RewrapReconciliationService,
    TenantContextMismatchError,
)
from packages.security.iam import (
    AuthenticationRequiredError,
    IAMPolicyGate,
    InMemoryTokenRevocationStore,
    RolePermissionDeniedError,
    SecurityContext,
    SecurityPermission,
    SecurityRole,
    TenantSeparationViolationError,
    TokenAudienceMismatchError,
    TokenExpiredError,
    TokenIssuerMismatchError,
    TokenReplayDetectedError,
    TokenSignatureError,
    sign_security_context,
    verify_security_context,
)
from packages.security.kms_provider import (
    AuthorizedKeyBroker,
    FileBackedKMSProvider,
    InvalidKeyLifecycleTransitionError,
    KMSAccessDeniedError,
    KMSError,
    KeyNotFoundError,
    KeyRevokedError,
    KeyStatus,
)


@pytest.fixture
def temp_sec_env():
    temp_dir = tempfile.mkdtemp(prefix="p14_2_test_")
    keystore_path = Path(temp_dir) / "test_keystore.enc"
    signing_key = b"phase14-2-secure-signing-key-32b"
    yield keystore_path, signing_key
    if os.path.exists(temp_dir):
        shutil.rmtree(temp_dir)


class TestSecurityContextTokenHardening:
    """SecurityContext cryptographic lifecycle, TTL, issuer/audience, and replay verification."""

    def test_expired_token_rejected_by_verify(self, temp_sec_env):
        _, signing_key = temp_sec_env
        past_time = datetime.now(timezone.utc) - timedelta(minutes=10)
        ctx = SecurityContext(
            principal_id="physician_1",
            role=SecurityRole.DECRYPTION_WORKER,
            tenant_id="hospital_alpha",
            expires_at=past_time,
        )
        token = sign_security_context(ctx, signing_key)

        with pytest.raises(TokenExpiredError, match="token expired"):
            verify_security_context(token, signing_key)

    def test_expired_security_context_rejected_by_encryptor(self, temp_sec_env):
        keystore_path, _ = temp_sec_env
        kms = FileBackedKMSProvider(storage_path=keystore_path, master_passphrase="SecPassword123!")
        encryptor = EnterpriseFieldEncryptor(kms_provider=kms, enforce_iam=True)

        past_time = datetime.now(timezone.utc) - timedelta(seconds=5)
        expired_ctx = SecurityContext(
            principal_id="doctor_expired",
            role=SecurityRole.ENCRYPTION_WORKER,
            tenant_id="hospital_alpha",
            expires_at=past_time,
        )

        with pytest.raises(TokenExpiredError, match="SecurityContext expired"):
            encryptor.encrypt("vitals", tenant_id="hospital_alpha", caller_context=expired_ctx)

    def test_valid_unexpired_token_succeeds(self, temp_sec_env):
        keystore_path, signing_key = temp_sec_env
        kms = FileBackedKMSProvider(storage_path=keystore_path, master_passphrase="SecPassword123!")
        encryptor = EnterpriseFieldEncryptor(kms_provider=kms, enforce_iam=True, signing_key=signing_key)

        future_time = datetime.now(timezone.utc) + timedelta(hours=1)
        enc_ctx = SecurityContext(
            principal_id="ingest_service",
            role=SecurityRole.ENCRYPTION_WORKER,
            tenant_id="hospital_alpha",
            expires_at=future_time,
            issuer="terra-auth",
            audience="terra-trace",
        )
        token_enc = sign_security_context(enc_ctx, signing_key)

        envelope = encryptor.encrypt("patient_record", tenant_id="hospital_alpha", caller_context=token_enc)
        assert envelope.envelope_version == 2

        dec_ctx = SecurityContext(
            principal_id="analyst_user",
            role=SecurityRole.DECRYPTION_WORKER,
            tenant_id="hospital_alpha",
            expires_at=future_time,
            issuer="terra-auth",
            audience="terra-trace",
        )
        token_dec = sign_security_context(dec_ctx, signing_key)

        decrypted = encryptor.decrypt(envelope, tenant_id="hospital_alpha", caller_context=token_dec)
        assert decrypted == "patient_record"

    def test_token_issuer_mismatch_rejected(self, temp_sec_env):
        _, signing_key = temp_sec_env
        ctx = SecurityContext(
            principal_id="worker_x",
            role=SecurityRole.DECRYPTION_WORKER,
            tenant_id="hospital_alpha",
            issuer="rogue-idp",
        )
        token = sign_security_context(ctx, signing_key)

        with pytest.raises(TokenIssuerMismatchError, match="Token issuer 'rogue-idp' does not match"):
            verify_security_context(token, signing_key, expected_issuer="terra-auth")

    def test_token_audience_mismatch_rejected(self, temp_sec_env):
        _, signing_key = temp_sec_env
        ctx = SecurityContext(
            principal_id="worker_x",
            role=SecurityRole.DECRYPTION_WORKER,
            tenant_id="hospital_alpha",
            audience="billing-service",
        )
        token = sign_security_context(ctx, signing_key)

        with pytest.raises(TokenAudienceMismatchError, match="Token audience 'billing-service' does not match"):
            verify_security_context(token, signing_key, expected_audience="terra-trace")

    def test_token_replay_protection_with_revocation_store(self, temp_sec_env):
        _, signing_key = temp_sec_env
        store = InMemoryTokenRevocationStore()

        ctx = SecurityContext(
            principal_id="worker_once",
            role=SecurityRole.DECRYPTION_WORKER,
            tenant_id="hospital_alpha",
            token_id="unique-nonce-12345",
        )
        token = sign_security_context(ctx, signing_key)

        # First consumption succeeds
        verified_1 = verify_security_context(token, signing_key, revocation_store=store)
        assert verified_1.principal_id == "worker_once"

        # Replay attempt fails closed
        with pytest.raises(TokenReplayDetectedError, match="Token replay detected"):
            verify_security_context(token, signing_key, revocation_store=store)


class TestKeyLifecycleStateMachine:
    """NIST SP 800-57 state transitions and deletion protection."""

    def test_valid_lifecycle_transitions(self, temp_sec_env):
        keystore_path, _ = temp_sec_env
        kms = FileBackedKMSProvider(storage_path=keystore_path)
        kms._ensure_key("test-key")

        # Initial state is ACTIVE
        meta = kms.get_key_metadata("test-key", version=1)
        assert meta.status == KeyStatus.ACTIVE

        # ACTIVE -> ROTATING
        meta = kms.transition_key_status("test-key", version=1, target_status=KeyStatus.ROTATING)
        assert meta.status == KeyStatus.ROTATING

        # ROTATING -> REWRAPPING
        meta = kms.transition_key_status("test-key", version=1, target_status=KeyStatus.REWRAPPING)
        assert meta.status == KeyStatus.REWRAPPING

        # REWRAPPING -> RETIRED
        meta = kms.transition_key_status("test-key", version=1, target_status=KeyStatus.RETIRED)
        assert meta.status == KeyStatus.RETIRED

    def test_invalid_transition_active_to_deleted_blocked(self, temp_sec_env):
        keystore_path, _ = temp_sec_env
        kms = FileBackedKMSProvider(storage_path=keystore_path)
        kms._ensure_key("test-key")

        # Cannot jump from ACTIVE directly to DELETED
        with pytest.raises(InvalidKeyLifecycleTransitionError, match="Cannot delete ACTIVE key version"):
            kms.delete_key_version("test-key", version=1)

    def test_invalid_transition_rotating_to_deleted_blocked(self, temp_sec_env):
        keystore_path, _ = temp_sec_env
        kms = FileBackedKMSProvider(storage_path=keystore_path)
        kms._ensure_key("test-key")
        kms.transition_key_status("test-key", version=1, target_status=KeyStatus.ROTATING)

        with pytest.raises(InvalidKeyLifecycleTransitionError, match="Cannot delete key 'test-key' v1 in 'rotating' state"):
            kms.delete_key_version("test-key", version=1)

    def test_unverified_deletion_fails_closed(self, temp_sec_env):
        keystore_path, _ = temp_sec_env
        kms = FileBackedKMSProvider(storage_path=keystore_path)
        kms._ensure_key("test-key")
        kms.transition_key_status("test-key", version=1, target_status=KeyStatus.RETIRED)

        # Deleting without verification certificate fails closed
        with pytest.raises(KMSError, match="verified zero dependencies"):
            kms.delete_key_version("test-key", version=1, verified_zero_dependencies=False)


class TestKEKRotationAndDEKReconciliation:
    """Zero data loss verification resolving the 100-record loss scenario."""

    def test_100_record_reconciliation_zero_data_loss(self, temp_sec_env):
        keystore_path, _ = temp_sec_env
        kms = FileBackedKMSProvider(storage_path=keystore_path, master_passphrase="AuditPassword123!")
        encryptor = EnterpriseFieldEncryptor(kms_provider=kms, enforce_iam=True)

        enc_ctx = SecurityContext(
            principal_id="enc_worker",
            role=SecurityRole.ENCRYPTION_WORKER,
            tenant_id="tenant_dr",
        )
        dec_ctx = SecurityContext(
            principal_id="dec_worker",
            role=SecurityRole.DECRYPTION_WORKER,
            tenant_id="tenant_dr",
        )
        rot_ctx = SecurityContext(
            principal_id="rot_admin",
            role=SecurityRole.KEY_ROTATION_ADMIN,
            tenant_id="tenant_dr",
        )

        # 1. Encrypt 100 records under KEK v1
        envelopes = []
        for i in range(100):
            env = encryptor.encrypt(
                plaintext=f"clinical_record_{i}",
                tenant_id="tenant_dr",
                record_id=f"rec_{i}",
                field_name="diagnosis",
                caller_context=enc_ctx,
            )
            assert env.key_version == 1
            envelopes.append(env)

        # Verify all 100 decryptable under v1
        for i in range(10):  # Sample first 10
            assert encryptor.decrypt(envelopes[i], tenant_id="tenant_dr", caller_context=dec_ctx) == f"clinical_record_{i}"

        # 2. Rotate KEK to version 2
        new_meta = kms.rotate_key("health-data-master")
        assert new_meta.version == 2

        # 3. Adversary attempts premature deletion of v1 -> FAILS CLOSED
        with pytest.raises(KMSError, match="verified zero dependencies"):
            kms.delete_key_version("health-data-master", version=1, verified_zero_dependencies=False)

        # 4. Execute atomic batch DEK rewrap with inventory reconciliation
        reconciler = RewrapReconciliationService(encryptor=encryptor)
        migrated_envelopes, cert = reconciler.rewrap_and_reconcile_batch(
            envelopes=envelopes,
            target_key_version=2,
            key_id="health-data-master",
            caller_context=rot_ctx,
        )

        assert cert.total_envelopes == 100
        assert cert.reconciled_envelopes == 100
        assert cert.residual_dependencies == 0
        assert cert.status == "CERTIFIED"
        assert all(e.key_version == 2 for e in migrated_envelopes)

        # 5. Retire old KEK v1 using valid certificate
        reconciler.retire_old_key_with_certificate("health-data-master", old_version=1, certificate=cert)
        v1_meta = kms.get_key_metadata("health-data-master", version=1)
        assert v1_meta.status == KeyStatus.RETIRED

        # 6. Safely decommission KEK v1 with certified zero dependencies
        kms.delete_key_version("health-data-master", version=1, verified_zero_dependencies=True)
        v1_final = kms.get_key_metadata("health-data-master", version=1)
        assert v1_final.status == KeyStatus.DELETED

        # 7. CRITICAL: Verify 100% of the 100 records remain fully decryptable under KEK v2!
        for i in range(100):
            decrypted = encryptor.decrypt(
                migrated_envelopes[i],
                tenant_id="tenant_dr",
                caller_context=dec_ctx,
            )
            assert decrypted == f"clinical_record_{i}"

        # Old unmigrated envelope referencing v1 now fails cleanly as DELETED
        with pytest.raises(KMSError, match="is DELETED"):
            encryptor.decrypt(envelopes[0], tenant_id="tenant_dr", caller_context=dec_ctx)


class TestAuthorizedKeyBrokerAndBypassPrevention:
    """AuthorizedKeyBroker Zero Trust IAM mediation preventing raw KMS bypass."""

    def test_direct_provider_call_without_context_blocked(self, temp_sec_env):
        keystore_path, _ = temp_sec_env
        raw_kms = FileBackedKMSProvider(storage_path=keystore_path)
        broker = AuthorizedKeyBroker(inner_provider=raw_kms)

        with pytest.raises(KMSAccessDeniedError, match="caller_context required"):
            broker.generate_dek("test-key")

    def test_direct_provider_call_with_unauthorized_role_blocked(self, temp_sec_env):
        keystore_path, _ = temp_sec_env
        raw_kms = FileBackedKMSProvider(storage_path=keystore_path)
        broker = AuthorizedKeyBroker(inner_provider=raw_kms)

        enc_ctx = SecurityContext(
            principal_id="enc_worker",
            role=SecurityRole.ENCRYPTION_WORKER,
            tenant_id="hospital_gamma",
        )
        # Encryption worker attempting raw unwrap_dek must fail
        with pytest.raises(RolePermissionDeniedError, match="lacks required permission 'decrypt_field'"):
            broker.unwrap_dek(b"dummy_wrapped", "test-key", 1, caller_context=enc_ctx)

    def test_authorized_broker_call_succeeds(self, temp_sec_env):
        keystore_path, _ = temp_sec_env
        raw_kms = FileBackedKMSProvider(storage_path=keystore_path)
        broker = AuthorizedKeyBroker(inner_provider=raw_kms)

        enc_ctx = SecurityContext(
            principal_id="enc_worker",
            role=SecurityRole.ENCRYPTION_WORKER,
            tenant_id="hospital_gamma",
        )
        dec_ctx = SecurityContext(
            principal_id="dec_worker",
            role=SecurityRole.DECRYPTION_WORKER,
            tenant_id="hospital_gamma",
        )

        raw_dek, wrapped_dek, ver = broker.generate_dek("test-key", caller_context=enc_ctx)
        unwrapped = broker.unwrap_dek(wrapped_dek, "test-key", ver, caller_context=dec_ctx)
        assert unwrapped == raw_dek


class TestDisasterRecoverySaltValidation:
    """Disaster recovery salt integrity and fail-closed isolation."""

    def test_missing_salt_with_existing_keystore_fails_closed(self, temp_sec_env):
        keystore_path, _ = temp_sec_env
        kms = FileBackedKMSProvider(storage_path=keystore_path, master_passphrase="Pass")
        kms._ensure_key("k1")

        salt_path = keystore_path.with_suffix(".salt")
        assert salt_path.exists()
        salt_path.unlink()  # Simulate salt loss / disaster corruption

        with pytest.raises(KMSError, match="Disaster Recovery Invariant Violation"):
            FileBackedKMSProvider(storage_path=keystore_path, master_passphrase="Pass")


class TestProductionEnvironmentIAMAutoEnforcement:
    """TERRA_ENV=production enforces fail-closed IAM automatically."""

    def test_terra_env_production_auto_enforces_iam(self, temp_sec_env, monkeypatch):
        keystore_path, _ = temp_sec_env
        monkeypatch.setenv("TERRA_ENV", "production")
        monkeypatch.setenv("TERRA_AWS_KMS_KEY_ARN", "arn:aws:kms:us-east-1:123456789012:key/test")

        kms = FileBackedKMSProvider(storage_path=keystore_path)
        encryptor = EnterpriseFieldEncryptor(kms_provider=kms)  # enforce_iam not explicitly passed

        assert encryptor.enforce_iam is True
        with pytest.raises(AuthenticationRequiredError, match="Missing caller security context"):
            encryptor.encrypt("data", tenant_id="prod_tenant")
