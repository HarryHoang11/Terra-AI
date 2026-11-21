"""Phase 13 Comprehensive Enterprise Cryptographic Security & KMS Test Suite.

Validates:
1. AES-256-GCM authenticated encryption & decryption with 256-bit DEK.
2. 96-bit unique CSPRNG nonce generation.
3. Cryptographic Additional Authenticated Data (AAD) binding tenant_id, user_id, record_id, field_name, envelope_version.
4. Cross-tenant, cross-user, and cross-record envelope transplantation rejection (fail-closed).
5. Tampering detection on ciphertext, nonce, and auth tag.
6. Key lifecycle management: KEK rotation, DEK rewrapping without re-encryption, key revocation.
7. Process restart durability: historical records remain decryptable after keystore reload.
8. Production environment guardrails: strict rejection of local dev KMS in production.
9. Legacy V1 to V2 migration: dry-run, successful roundtrip, classification of unrecoverable data, rollback.
10. Secret leakage prevention: repr/str inspection, thread safety, and strict validation.
"""

from __future__ import annotations

import base64
from concurrent.futures import ThreadPoolExecutor
import copy
from datetime import datetime, timezone
import os
from pathlib import Path
import secrets
import tempfile
import pytest

from packages.security.crypto_engine import (
    AuthenticationTagMismatchError,
    CryptographicSecurityError,
    EncryptedFieldEnvelopeV2,
    EnterpriseFieldEncryptor,
    TenantContextMismatchError,
    UnrecoverableHistoricalKeyError,
    build_canonical_aad,
)
from packages.security.health_privacy import EncryptedFieldEnvelope, FieldLevelEncryptor
from packages.security.kms_provider import (
    FileBackedKMSProvider,
    KMSConfigurationError,
    KMSError,
    KeyMetadata,
    KeyNotFoundError,
    KeyRevokedError,
    KeyStatus,
    create_kms_provider,
)
from packages.security.migration import (
    LegacyMigrationService,
    MigrationRecordStatus,
)


@pytest.fixture
def temp_kms_dir():
    with tempfile.TemporaryDirectory() as td:
        yield Path(td)


@pytest.fixture
def kms_provider(temp_kms_dir):
    return FileBackedKMSProvider(temp_kms_dir / "keystore.enc")


@pytest.fixture
def enterprise_encryptor(kms_provider):
    return EnterpriseFieldEncryptor(kms_provider, default_key_id="test-health-master")


# ==============================================================================
# 1. CORE CRYPTOGRAPHY & AAD CONTEXT BINDING
# ==============================================================================

class TestCoreCryptographyAndAAD:
    def test_aes_256_gcm_encryption_and_decryption(self, enterprise_encryptor):
        """Verifies standard AES-256-GCM encryption and roundtrip decryption."""
        plaintext = "Patient Diagnostic Summary: Normal Cardiovascular Health"
        env = enterprise_encryptor.encrypt(
            plaintext=plaintext,
            tenant_id="tenant-alpha",
            user_id="user-001",
            record_id="rec-100",
            field_name="summary",
        )

        assert env.envelope_version == 2
        assert env.algorithm == "AES-256-GCM"
        assert env.key_version == 1
        assert len(base64.b64decode(env.nonce)) == 12  # 96-bit nonce
        assert len(base64.b64decode(env.auth_tag)) == 16  # 128-bit tag

        decrypted = enterprise_encryptor.decrypt(
            envelope=env,
            tenant_id="tenant-alpha",
            user_id="user-001",
            record_id="rec-100",
            field_name="summary",
        )
        assert decrypted == plaintext

    def test_nonce_uniqueness_under_high_volume(self, enterprise_encryptor):
        """Ensures that 200 consecutive encryptions never produce duplicate nonces."""
        nonces = set()
        plaintext = "Constant Message"
        for _ in range(200):
            env = enterprise_encryptor.encrypt(plaintext, tenant_id="tenant-alpha")
            assert env.nonce not in nonces
            nonces.add(env.nonce)

    def test_cross_tenant_decryption_strictly_blocked(self, enterprise_encryptor):
        """Decrypting an envelope using a different tenant_id must fail closed."""
        env = enterprise_encryptor.encrypt(
            plaintext="Confidential Patient Lab Result",
            tenant_id="tenant-alpha",
            user_id="user-001",
        )

        # Attempt to decrypt under tenant-beta
        with pytest.raises(TenantContextMismatchError, match="Tenant isolation breach"):
            enterprise_encryptor.decrypt(
                envelope=env,
                tenant_id="tenant-beta",
                user_id="user-001",
            )

    def test_cross_user_aad_mismatch_strictly_blocked(self, enterprise_encryptor):
        """Supplying a mismatched user_id must fail authentication via AAD mismatch."""
        env = enterprise_encryptor.encrypt(
            plaintext="User A Confidential Report",
            tenant_id="tenant-alpha",
            user_id="patient-alice",
            record_id="rec-01",
        )

        # Attacker tries to decrypt alice's record with bob's user context
        with pytest.raises((TenantContextMismatchError, AuthenticationTagMismatchError)):
            enterprise_encryptor.decrypt(
                envelope=env,
                tenant_id="tenant-alpha",
                user_id="attacker-bob",
                record_id="rec-01",
            )

    def test_transplanted_record_id_fails_aad_authentication(self, enterprise_encryptor):
        """Moving an envelope to a different record_id causes cryptographic tag mismatch."""
        env = enterprise_encryptor.encrypt(
            plaintext="Blood Pressure: 120/80",
            tenant_id="tenant-alpha",
            user_id="user-001",
            record_id="record-original-123",
            field_name="bp",
        )

        with pytest.raises(AuthenticationTagMismatchError, match="Tag mismatch"):
            enterprise_encryptor.decrypt(
                envelope=env,
                tenant_id="tenant-alpha",
                user_id="user-001",
                record_id="record-transplanted-999",  # Tampered record_id
                field_name="bp",
            )

    def test_transplanted_field_name_fails_aad_authentication(self, enterprise_encryptor):
        """Moving an envelope from 'allergies' to 'diagnosis' causes cryptographic tag mismatch."""
        env = enterprise_encryptor.encrypt(
            plaintext="Peanut Allergy",
            tenant_id="tenant-alpha",
            user_id="user-001",
            record_id="rec-01",
            field_name="allergies",
        )

        with pytest.raises(AuthenticationTagMismatchError, match="Tag mismatch"):
            enterprise_encryptor.decrypt(
                envelope=env,
                tenant_id="tenant-alpha",
                user_id="user-001",
                record_id="rec-01",
                field_name="diagnosis",  # Tampered field
            )

    def test_ciphertext_tampering_fails_closed(self, enterprise_encryptor):
        """Flipping a single bit in ciphertext triggers immediate authentication failure."""
        env = enterprise_encryptor.encrypt("Vital Metrics", tenant_id="tenant-alpha")
        tampered_env = env.model_copy()

        raw_ct = bytearray(base64.b64decode(env.ciphertext))
        raw_ct[0] ^= 0x01  # Flip 1 bit
        tampered_env.ciphertext = base64.b64encode(bytes(raw_ct)).decode("ascii")

        with pytest.raises(AuthenticationTagMismatchError, match="Tag mismatch"):
            enterprise_encryptor.decrypt(tampered_env, tenant_id="tenant-alpha")

    def test_auth_tag_tampering_fails_closed(self, enterprise_encryptor):
        """Flipping a bit in the authentication tag triggers immediate failure."""
        env = enterprise_encryptor.encrypt("Vital Metrics", tenant_id="tenant-alpha")
        tampered_env = env.model_copy()

        raw_tag = bytearray(base64.b64decode(env.auth_tag))
        raw_tag[-1] ^= 0x01
        tampered_env.auth_tag = base64.b64encode(bytes(raw_tag)).decode("ascii")

        with pytest.raises(AuthenticationTagMismatchError, match="Tag mismatch"):
            enterprise_encryptor.decrypt(tampered_env, tenant_id="tenant-alpha")

    def test_nonce_tampering_fails_closed(self, enterprise_encryptor):
        """Flipping a bit in the nonce triggers immediate authentication failure."""
        env = enterprise_encryptor.encrypt("Vital Metrics", tenant_id="tenant-alpha")
        tampered_env = env.model_copy()

        raw_nonce = bytearray(base64.b64decode(env.nonce))
        raw_nonce[0] ^= 0x01
        tampered_env.nonce = base64.b64encode(bytes(raw_nonce)).decode("ascii")

        with pytest.raises(AuthenticationTagMismatchError, match="Tag mismatch"):
            enterprise_encryptor.decrypt(tampered_env, tenant_id="tenant-alpha")


# ==============================================================================
# 2. KEY LIFECYCLE, ROTATION & PROCESS RESTART RECOVERY
# ==============================================================================

class TestKeyLifecycleAndRotation:
    def test_process_restart_persistence_resolves_sec_12e2_01(self, temp_kms_dir):
        """Proves that restarting the process / reloading keystore preserves decryptability."""
        keystore_file = temp_kms_dir / "persistent_keystore.enc"
        kms1 = FileBackedKMSProvider(keystore_file)
        enc1 = EnterpriseFieldEncryptor(kms1, default_key_id="persist-master")

        plaintext = "Critical Medical History That Must Survive Server Reboot"
        env = enc1.encrypt(plaintext, tenant_id="tenant-prime", user_id="patient-42")

        # Simulate complete container restart by destroying instance and reloading from disk
        del enc1
        del kms1

        kms2 = FileBackedKMSProvider(keystore_file)
        enc2 = EnterpriseFieldEncryptor(kms2, default_key_id="persist-master")

        decrypted = enc2.decrypt(env, tenant_id="tenant-prime", user_id="patient-42")
        assert decrypted == plaintext

    def test_key_rotation_and_envelope_rewrapping(self, enterprise_encryptor, kms_provider):
        """Tests that rotating KEK allows rewrapping DEK without altering ciphertext payload."""
        plaintext = "Patient Sensitive Data Under KEK Version 1"
        env = enterprise_encryptor.encrypt(plaintext, tenant_id="tenant-alpha")
        assert env.key_version == 1

        # Rotate KEK in KMS
        new_meta = kms_provider.rotate_key(env.key_id)
        assert new_meta.version == 2
        assert new_meta.status == KeyStatus.ACTIVE

        # Historical V1 ciphertext is still decryptable
        assert enterprise_encryptor.decrypt(env, tenant_id="tenant-alpha") == plaintext

        # Rewrap envelope to KEK Version 2
        rewrapped_env = enterprise_encryptor.rewrap_envelope(env, target_key_version=2)
        assert rewrapped_env.key_version == 2
        assert rewrapped_env.ciphertext == env.ciphertext  # Ciphertext payload UNCHANGED
        assert rewrapped_env.auth_tag == env.auth_tag      # Tag UNCHANGED
        assert rewrapped_env.wrapped_dek != env.wrapped_dek # Wrapped DEK updated!

        # Decrypt rewrapped envelope
        assert enterprise_encryptor.decrypt(rewrapped_env, tenant_id="tenant-alpha") == plaintext

    def test_revoked_key_version_blocks_decryption(self, enterprise_encryptor, kms_provider):
        """Revoking a KEK version must permanently block unwrapping of DEKs."""
        env = enterprise_encryptor.encrypt("Secret Document", tenant_id="tenant-alpha")
        assert env.key_version == 1

        # Revoke KEK version 1
        kms_provider.revoke_key(env.key_id, version=1, reason="Security compromise simulation")

        with pytest.raises(KeyRevokedError, match="is revoked"):
            enterprise_encryptor.decrypt(env, tenant_id="tenant-alpha")


# ==============================================================================
# 3. ENVIRONMENT SEPARATION & PRODUCTION GUARDRAILS
# ==============================================================================

class TestEnvironmentSeparation:
    def test_production_environment_rejects_file_kms(self, monkeypatch, temp_kms_dir):
        """Production environment (TERRA_ENV=production) must refuse local dev keys."""
        monkeypatch.setenv("TERRA_ENV", "production")
        monkeypatch.setenv("TERRA_KMS_PROVIDER", "file")

        with pytest.raises(KMSConfigurationError, match="FATAL SECURITY VIOLATION"):
            create_kms_provider()

    def test_development_environment_uses_file_kms(self, monkeypatch, temp_kms_dir):
        """Development environment initializes FileBackedKMSProvider."""
        monkeypatch.setenv("TERRA_ENV", "development")
        provider = create_kms_provider(storage_path=temp_kms_dir / "dev_keystore.enc")
        assert isinstance(provider, FileBackedKMSProvider)


# ==============================================================================
# 4. LEGACY MIGRATION & RECOVERY
# ==============================================================================

class TestLegacyMigration:
    def test_legacy_v1_migration_with_historical_key_succeeds(self, enterprise_encryptor):
        """Historical V1 ciphertext is safely migrated to V2 AES-256-GCM when key is available."""
        legacy_key = b"0123456789abcdef0123456789abcdef"
        legacy_enc = FieldLevelEncryptor(secret_key=legacy_key, key_id="legacy-key-01")
        v1_env = legacy_enc.encrypt("Patient Prescription: Metformin 500mg")

        migration_service = LegacyMigrationService(
            enterprise_encryptor=enterprise_encryptor,
            historical_keys={"legacy-key-01": legacy_key},
        )

        item_res, new_v2_env = migration_service.migrate_record(
            record_id="patient-record-500",
            field_name="prescription",
            envelope_data=v1_env,
            tenant_id="hospital-central",
            user_id="user-metformin",
            dry_run=False,
        )

        assert item_res.status == MigrationRecordStatus.MIGRATED_SUCCESS
        assert new_v2_env is not None
        assert new_v2_env.envelope_version == 2
        assert new_v2_env.algorithm == "AES-256-GCM"

        # Verify roundtrip decryption of migrated record
        dec = enterprise_encryptor.decrypt(
            new_v2_env,
            tenant_id="hospital-central",
            user_id="user-metformin",
            record_id="patient-record-500",
            field_name="prescription",
        )
        assert dec == "Patient Prescription: Metformin 500mg"

    def test_legacy_v1_migration_without_key_classifies_unrecoverable(self, enterprise_encryptor):
        """Missing historical keys classify data as unrecoverable without fabricating keys."""
        legacy_enc = FieldLevelEncryptor(secret_key=secrets.token_bytes(32), key_id="lost-key-999")
        v1_env = legacy_enc.encrypt("Orphaned Medical Observation")

        migration_service = LegacyMigrationService(
            enterprise_encryptor=enterprise_encryptor,
            historical_keys={},  # Key is lost
        )

        item_res, new_v2_env = migration_service.migrate_record(
            record_id="orphan-rec-01",
            field_name="observation",
            envelope_data=v1_env,
            tenant_id="hospital-central",
        )

        assert item_res.status == MigrationRecordStatus.UNRECOVERABLE_HISTORICAL_KEY
        assert new_v2_env is None
        assert "permanently unavailable" in item_res.error_message

    def test_legacy_migration_dry_run_leaves_data_untouched(self, enterprise_encryptor):
        """Dry-run returns WOULD_MIGRATE and does not generate ciphertext."""
        legacy_key = secrets.token_bytes(32)
        legacy_enc = FieldLevelEncryptor(secret_key=legacy_key, key_id="key-dry")
        v1_env = legacy_enc.encrypt("Dry Run Data")

        migration_service = LegacyMigrationService(
            enterprise_encryptor=enterprise_encryptor,
            historical_keys={"key-dry": legacy_key},
        )

        item_res, new_v2_env = migration_service.migrate_record(
            record_id="dry-rec",
            field_name="field",
            envelope_data=v1_env,
            tenant_id="tenant-dry",
            dry_run=True,
        )

        assert item_res.status == MigrationRecordStatus.WOULD_MIGRATE
        assert new_v2_env is None

    def test_migration_rollback_restores_original_v1(self, enterprise_encryptor):
        """Rollback restores the exact legacy V1 envelope from pre-migration backup."""
        legacy_key = secrets.token_bytes(32)
        legacy_enc = FieldLevelEncryptor(secret_key=legacy_key, key_id="key-rb")
        v1_env = legacy_enc.encrypt("Rollback Test Data")

        migration_service = LegacyMigrationService(
            enterprise_encryptor=enterprise_encryptor,
            historical_keys={"key-rb": legacy_key},
        )

        item_res, _ = migration_service.migrate_record(
            record_id="rec-rb-1",
            field_name="field",
            envelope_data=v1_env,
            tenant_id="tenant-rb",
            dry_run=False,
        )
        assert item_res.status == MigrationRecordStatus.MIGRATED_SUCCESS

        # Perform rollback
        restored_v1 = migration_service.rollback_record("rec-rb-1", "field")
        assert restored_v1 is not None
        assert restored_v1.algorithm == "HKDF-HMAC-SHA256-STREAM"
        assert restored_v1.ciphertext == v1_env.ciphertext


# ==============================================================================
# 5. SECRET LEAKAGE PREVENTION & THREAD SAFETY
# ==============================================================================

class TestSecretLeakageAndConcurrency:
    def test_no_secret_leakage_in_repr_or_str(self, enterprise_encryptor):
        """Envelope and encryptor string representations must never reveal keys or plaintext."""
        plaintext = "Extremely Sensitive PHI Patient Heart Rate 88 bpm"
        env = enterprise_encryptor.encrypt(plaintext, tenant_id="tenant-alpha")

        env_str = str(env)
        env_repr = repr(env)
        enc_repr = repr(enterprise_encryptor)

        assert plaintext not in env_str
        assert plaintext not in env_repr
        assert plaintext not in enc_repr
        assert "master" not in env.ciphertext

    def test_concurrent_encryption_thread_safety(self, enterprise_encryptor):
        """Verifies concurrent multi-threaded encryptions and decryptions without race conditions."""
        def worker(idx: int):
            msg = f"Thread message {idx}"
            env = enterprise_encryptor.encrypt(msg, tenant_id=f"tenant-{idx}", record_id=f"rec-{idx}")
            dec = enterprise_encryptor.decrypt(env, tenant_id=f"tenant-{idx}", record_id=f"rec-{idx}")
            assert dec == msg
            return True

        with ThreadPoolExecutor(max_workers=8) as pool:
            futures = [pool.submit(worker, i) for i in range(50)]
            results = [f.result() for f in futures]
            assert all(results)

    def test_strict_input_validation(self, enterprise_encryptor):
        """Empty plaintext or empty tenant_id must be rejected immediately."""
        with pytest.raises(ValueError, match="Plaintext cannot be empty"):
            enterprise_encryptor.encrypt("", tenant_id="tenant-alpha")

        with pytest.raises(ValueError, match="tenant_id is mandatory"):
            enterprise_encryptor.encrypt("Some text", tenant_id="")
