"""Phase 14 Enterprise Security, Cloud KMS, Zero Trust IAM & Adversarial Regression Suite.

Covers:
1. Cloud KMS Provider Integrations (AWS KMS boto3, HashiCorp Vault hvac, PKCS#11 HSM).
2. Zero Trust IAM & Separation of Duties (6 roles, permission enforcement in execution path).
3. Cryptographic Hardening & Adversarial Penetration (Delimiter injection resistance, memory zeroization, bit flips).
4. Key Resilience & Disaster Recovery (Missing KEK versions, corrupted keystores, multi-tenant restore).
"""

from __future__ import annotations

import base64
import json
import os
from pathlib import Path
import shutil
import tempfile
from unittest.mock import MagicMock, patch
import pytest

from packages.security.crypto_engine import (
    AuthenticationTagMismatchError,
    CryptographicSecurityError,
    EncryptedFieldEnvelopeV2,
    EnterpriseFieldEncryptor,
    TenantContextMismatchError,
    UnrecoverableHistoricalKeyError,
    build_canonical_aad,
    zeroize_buffer,
)
from packages.security.iam import (
    IAMError,
    IAMPolicyGate,
    RolePermissionDeniedError,
    SecurityContext,
    SecurityPermission,
    SecurityRole,
    TenantSeparationViolationError,
    UserSeparationViolationError,
)
from packages.security.kms_provider import (
    AWSKMSProvider,
    FileBackedKMSProvider,
    KMSAccessDeniedError,
    KMSConfigurationError,
    KMSError,
    KeyMetadata,
    KeyNotFoundError,
    KeyRevokedError,
    KeyStatus,
    KMSUnavailableError,
    PKCS11HSMProvider,
    VaultKMSProvider,
    create_kms_provider,
)


@pytest.fixture
def temp_keystore_path():
    temp_dir = tempfile.mkdtemp(prefix="terra_p14_keystore_")
    keystore_file = Path(temp_dir) / "test_keystore.enc"
    yield keystore_file
    if os.path.exists(temp_dir):
        shutil.rmtree(temp_dir)


# ==============================================================================
# 1. Workstream 14.1 — Cloud KMS & HSM Integration Tests
# ==============================================================================

class TestCloudKMSIntegration:
    """Validates real and mocked AWS KMS, HashiCorp Vault, and HSM integrations."""

    def test_aws_kms_generate_data_key_mocked(self):
        """Verify AWS KMS GenerateDataKey and Decrypt workflows using injected boto3 client."""
        mock_client = MagicMock()
        mock_client.generate_data_key.return_value = {
            "Plaintext": b"\x01" * 32,
            "CiphertextBlob": b"wrapped-dek-blob",
        }
        mock_client.decrypt.return_value = {
            "Plaintext": b"\x01" * 32,
        }
        mock_client.describe_key.return_value = {
            "KeyMetadata": {
                "KeyState": "Enabled",
                "CustomerMasterKeySpec": "SYMMETRIC_DEFAULT",
                "Arn": "arn:aws:kms:us-east-1:123456789012:key/test-uuid",
                "Origin": "AWS_KMS",
            }
        }

        provider = AWSKMSProvider(
            key_arn_or_alias="arn:aws:kms:us-east-1:123456789012:key/test-uuid",
            boto3_client=mock_client,
        )

        ctx = {"tenant_id": "tenant_alpha"}
        raw_dek, wrapped_dek, ver = provider.generate_dek("health-data-master", encryption_context=ctx)
        assert raw_dek == b"\x01" * 32
        assert wrapped_dek == b"wrapped-dek-blob"
        assert ver == 1
        mock_client.generate_data_key.assert_called_once_with(
            KeyId="arn:aws:kms:us-east-1:123456789012:key/test-uuid",
            KeySpec="AES_256",
            EncryptionContext=ctx,
        )

        # Test unwrap
        unwrapped = provider.unwrap_dek(wrapped_dek, "health-data-master", 1, encryption_context=ctx)
        assert unwrapped == b"\x01" * 32
        mock_client.decrypt.assert_called_once_with(
            KeyId="arn:aws:kms:us-east-1:123456789012:key/test-uuid",
            CiphertextBlob=b"wrapped-dek-blob",
            EncryptionContext=ctx,
        )

    def test_aws_kms_error_mapping(self):
        """Verify AWS ClientError codes are cleanly mapped into domain exceptions."""
        from botocore.exceptions import ClientError

        mock_client = MagicMock()
        # Simulate AccessDeniedException
        mock_client.generate_data_key.side_effect = ClientError(
            {"Error": {"Code": "AccessDeniedException", "Message": "IAM User unauthorized"}},
            "GenerateDataKey",
        )
        provider = AWSKMSProvider("test-arn", boto3_client=mock_client)
        with pytest.raises(KMSAccessDeniedError, match="access denied"):
            provider.generate_dek("key-1")

        # Simulate DisabledException
        mock_client.generate_data_key.side_effect = ClientError(
            {"Error": {"Code": "DisabledException", "Message": "Key is disabled"}},
            "GenerateDataKey",
        )
        with pytest.raises(KeyRevokedError, match="disabled or revoked"):
            provider.generate_dek("key-1")

        # Simulate NotFoundException
        mock_client.generate_data_key.side_effect = ClientError(
            {"Error": {"Code": "NotFoundException", "Message": "Key does not exist"}},
            "GenerateDataKey",
        )
        with pytest.raises(KeyNotFoundError, match="not found"):
            provider.generate_dek("key-1")

    def test_aws_kms_unconfigured_fails_closed(self):
        """Unconfigured AWS KMS provider must raise KMSUnavailableError immediately."""
        with patch.dict(os.environ, {}, clear=True):
            provider = AWSKMSProvider("arn:aws:kms:us-east-1:12345:key/test")
            provider._client = None
            with pytest.raises(KMSUnavailableError, match="No valid AWS credentials"):
                provider.generate_dek("key-1")

    def test_vault_kms_transit_mocked(self):
        """Verify HashiCorp Vault Transit engine integration using injected hvac client."""
        mock_client = MagicMock()
        mock_client.secrets.transit.generate_data_key.return_value = {
            "data": {
                "plaintext": base64.b64encode(b"\x02" * 32).decode("ascii"),
                "ciphertext": "vault:v1:wrappedCiphertextBase64==",
            }
        }
        mock_client.secrets.transit.decrypt_data.return_value = {
            "data": {
                "plaintext": base64.b64encode(b"\x02" * 32).decode("ascii"),
            }
        }
        mock_client.secrets.transit.read_key.return_value = {
            "data": {
                "latest_version": 2,
                "type": "aes256-gcm96",
                "keys": {"1": {}, "2": {}},
            }
        }

        provider = VaultKMSProvider(
            vault_addr="http://127.0.0.1:8200",
            token="s.mock-vault-token",
            hvac_client=mock_client,
        )

        raw_dek, wrapped_dek, ver = provider.generate_dek("clinical-master")
        assert raw_dek == b"\x02" * 32
        assert wrapped_dek == b"vault:v1:wrappedCiphertextBase64=="
        assert ver == 1

        # Test unwrap
        unwrapped = provider.unwrap_dek(wrapped_dek, "clinical-master", 1)
        assert unwrapped == b"\x02" * 32

        # Test metadata
        meta = provider.get_key_metadata("clinical-master")
        assert meta.version == 2
        assert meta.status == KeyStatus.ACTIVE

    def test_vault_kms_unconfigured_fails_closed(self):
        """Vault provider without addr/token must raise KMSUnavailableError."""
        provider = VaultKMSProvider(vault_addr="", token="")
        with pytest.raises(KMSUnavailableError, match="VAULT_ADDR, VAULT_TOKEN"):
            provider.generate_dek("key-1")

    def test_pkcs11_hsm_provider(self):
        """Verify PKCS#11 HSM provider contract and FIPS 140-3 metadata."""
        hsm = PKCS11HSMProvider(lib_path="C:/hsm/libcryptoki.dll")
        meta = hsm.get_key_metadata("hsm-kek")
        assert meta.hsm_backed is True
        assert meta.algorithm == "AES-256-KW-HSM"

        raw_dek, wrapped, ver = hsm.generate_dek("hsm-kek")
        assert len(raw_dek) == 32
        assert wrapped.startswith(b"hsm-wrapped:")
        assert hsm.unwrap_dek(wrapped, "hsm-kek", ver) == raw_dek

    def test_factory_production_fail_closed_rules(self, temp_keystore_path):
        """Production environment must refuse file/local/mock and require valid cloud KMS config."""
        with pytest.raises(KMSConfigurationError, match="FATAL SECURITY VIOLATION"):
            create_kms_provider(env="production", provider_type="file")

        with pytest.raises(KMSConfigurationError, match="TERRA_AWS_KMS_KEY_ARN is required"):
            with patch.dict(os.environ, {}, clear=True):
                create_kms_provider(env="production", provider_type="aws")

        with pytest.raises(KMSConfigurationError, match="VAULT_ADDR and VAULT_TOKEN are required"):
            with patch.dict(os.environ, {}, clear=True):
                create_kms_provider(env="production", provider_type="vault")

        # Staging / Dev allows persistent file-backed KMS
        dev_kms = create_kms_provider(env="development", provider_type="file", storage_path=temp_keystore_path)
        assert isinstance(dev_kms, FileBackedKMSProvider)


# ==============================================================================
# 2. Workstream 14.2 — Zero Trust IAM & Separation of Duties Tests
# ==============================================================================

class TestZeroTrustIAM:
    """Validates execution-path Zero Trust least-privilege enforcement across 6 roles."""

    @pytest.fixture
    def encryptor(self, temp_keystore_path):
        kms = FileBackedKMSProvider(storage_path=temp_keystore_path, master_passphrase="IamTestPassword123!")
        return EnterpriseFieldEncryptor(kms_provider=kms)

    def test_encryption_worker_cannot_decrypt(self, encryptor):
        """ENCRYPTION_WORKER can encrypt, but is forbidden from decrypting plaintext."""
        worker_ctx = SecurityContext(
            principal_id="worker_enc_01",
            role=SecurityRole.ENCRYPTION_WORKER,
            tenant_id="tenant_hospital_a",
        )

        envelope = encryptor.encrypt(
            plaintext="patient blood glucose: 105 mg/dL",
            tenant_id="tenant_hospital_a",
            caller_context=worker_ctx,
        )
        assert envelope is not None

        # Attempt to decrypt with encryption worker context must fail
        with pytest.raises(RolePermissionDeniedError, match="lacks required permission 'decrypt_field'"):
            encryptor.decrypt(
                envelope=envelope,
                tenant_id="tenant_hospital_a",
                caller_context=worker_ctx,
            )

    def test_decryption_worker_cannot_rotate_or_rewrap(self, encryptor):
        """DECRYPTION_WORKER can decrypt within tenant, but cannot rewrap or rotate KEKs."""
        enc_ctx = SecurityContext(
            principal_id="worker_enc_01",
            role=SecurityRole.ENCRYPTION_WORKER,
            tenant_id="tenant_hospital_a",
        )
        dec_ctx = SecurityContext(
            principal_id="worker_dec_01",
            role=SecurityRole.DECRYPTION_WORKER,
            tenant_id="tenant_hospital_a",
        )

        envelope = encryptor.encrypt(
            plaintext="patient blood pressure: 120/80",
            tenant_id="tenant_hospital_a",
            caller_context=enc_ctx,
        )

        decrypted = encryptor.decrypt(
            envelope=envelope,
            tenant_id="tenant_hospital_a",
            caller_context=dec_ctx,
        )
        assert decrypted == "patient blood pressure: 120/80"

        # Attempt rewrap with decryption worker context must fail
        with pytest.raises(RolePermissionDeniedError, match="lacks required permission 'rewrap_dek'"):
            encryptor.rewrap_envelope(
                envelope=envelope,
                caller_context=dec_ctx,
            )

    def test_key_rotation_admin_cannot_decrypt_plaintext(self, encryptor):
        """KEY_ROTATION_ADMIN can rewrap envelopes, but is strictly blocked from reading plaintext."""
        enc_ctx = SecurityContext(
            principal_id="worker_enc_01",
            role=SecurityRole.ENCRYPTION_WORKER,
            tenant_id="tenant_hospital_a",
        )
        admin_ctx = SecurityContext(
            principal_id="admin_sec_01",
            role=SecurityRole.KEY_ROTATION_ADMIN,
            tenant_id="tenant_hospital_a",
        )

        envelope = encryptor.encrypt(
            plaintext="confidential clinical diagnosis",
            tenant_id="tenant_hospital_a",
            caller_context=enc_ctx,
        )

        # Rotate key and rewrap DEK succeeds
        encryptor.kms.rotate_key("health-data-master")
        rewrapped = encryptor.rewrap_envelope(envelope, caller_context=admin_ctx)
        assert rewrapped.key_version == 2

        # But Key Rotation Admin attempting to view plaintext payload is strictly blocked
        with pytest.raises(RolePermissionDeniedError, match="lacks required permission 'decrypt_field'"):
            encryptor.decrypt(
                envelope=rewrapped,
                tenant_id="tenant_hospital_a",
                caller_context=admin_ctx,
            )

    def test_database_admin_zero_knowledge(self, encryptor):
        """DATABASE_ADMIN manages storage but possesses ZERO decryption privileges."""
        dba_ctx = SecurityContext(
            principal_id="dba_ops_01",
            role=SecurityRole.DATABASE_ADMIN,
            tenant_id="tenant_hospital_a",
        )
        envelope = encryptor.encrypt(
            plaintext="sensitive vitals",
            tenant_id="tenant_hospital_a",
        )

        with pytest.raises(RolePermissionDeniedError, match="lacks required permission 'decrypt_field'"):
            encryptor.decrypt(
                envelope=envelope,
                tenant_id="tenant_hospital_a",
                caller_context=dba_ctx,
            )

    def test_cross_tenant_iam_boundary_enforced(self, encryptor):
        """Worker belonging to Tenant A cannot encrypt or decrypt for Tenant B."""
        tenant_a_ctx = SecurityContext(
            principal_id="worker_a",
            role=SecurityRole.ENCRYPTION_WORKER,
            tenant_id="tenant_alpha",
        )

        # Cannot encrypt for different tenant
        with pytest.raises(TenantSeparationViolationError, match="Tenant Boundary Violation"):
            encryptor.encrypt(
                plaintext="test data",
                tenant_id="tenant_beta",
                caller_context=tenant_a_ctx,
            )

    def test_user_scope_iam_boundary_enforced(self, encryptor):
        """Worker authorized for specific user cannot access data of another user."""
        scoped_worker = SecurityContext(
            principal_id="worker_doc_jones",
            role=SecurityRole.DECRYPTION_WORKER,
            tenant_id="tenant_alpha",
            authorized_user_ids=["patient_001", "patient_002"],
        )

        envelope = encryptor.encrypt(
            plaintext="patient 003 record",
            tenant_id="tenant_alpha",
            user_id="patient_003",
        )

        with pytest.raises(UserSeparationViolationError, match="User Boundary Violation"):
            encryptor.decrypt(
                envelope=envelope,
                tenant_id="tenant_alpha",
                user_id="patient_003",
                caller_context=scoped_worker,
            )


# ==============================================================================
# 3. Workstream 14.3 — Cryptographic Hardening & Adversarial Tests
# ==============================================================================

class TestCryptographicHardeningAndAdversarial:
    """Validates delimiter-free AAD, memory zeroization, and cryptographic robustness."""

    @pytest.fixture
    def encryptor(self, temp_keystore_path):
        kms = FileBackedKMSProvider(storage_path=temp_keystore_path, master_passphrase="CryptoHardening123!")
        return EnterpriseFieldEncryptor(kms_provider=kms)

    def test_delimiter_injection_resistance(self):
        """Verify delimiter injection cannot forge AAD hashes between different parameter sets."""
        # Case 1: tenant="alpha|user=victim", user=""
        aad_1 = build_canonical_aad(
            envelope_version=2,
            tenant_id="alpha|user=victim",
            user_id=None,
        )
        # Case 2: tenant="alpha", user="victim"
        aad_2 = build_canonical_aad(
            envelope_version=2,
            tenant_id="alpha",
            user_id="victim",
        )
        assert aad_1 != aad_2, "Delimiter injection collision detected in canonical AAD!"

    def test_memory_zeroization_scrubs_bytearray(self):
        """Verify zeroize_buffer wipes mutable bytearrays completely."""
        buf = bytearray(b"highly-sensitive-ephemeral-dek-key")
        assert any(b != 0 for b in buf)
        zeroize_buffer(buf)
        assert all(b == 0 for b in buf)
        assert len(buf) == 34

    def test_adversarial_ciphertext_bit_flipping(self, encryptor):
        """Flipping any bit in ciphertext or tag must cause AuthenticationTagMismatchError."""
        envelope = encryptor.encrypt(
            plaintext="unmodified clinical record",
            tenant_id="tenant_x",
            field_name="cholesterol",
        )

        # Corrupt ciphertext
        ct_raw = bytearray(base64.b64decode(envelope.ciphertext))
        ct_raw[0] ^= 0x01
        corrupted_envelope = envelope.model_copy()
        corrupted_envelope.ciphertext = base64.b64encode(ct_raw).decode("ascii")

        with pytest.raises(AuthenticationTagMismatchError):
            encryptor.decrypt(corrupted_envelope, tenant_id="tenant_x", field_name="cholesterol")

        # Corrupt auth tag
        tag_raw = bytearray(base64.b64decode(envelope.auth_tag))
        tag_raw[0] ^= 0x01
        corrupted_envelope2 = envelope.model_copy()
        corrupted_envelope2.auth_tag = base64.b64encode(tag_raw).decode("ascii")

        with pytest.raises(AuthenticationTagMismatchError):
            encryptor.decrypt(corrupted_envelope2, tenant_id="tenant_x", field_name="cholesterol")

    def test_revoked_key_blocks_decryption_immediately(self, encryptor):
        """Revoking a KEK version immediately blocks decryption of all records under that version."""
        envelope = encryptor.encrypt(
            plaintext="pre-revocation secret",
            tenant_id="tenant_x",
        )
        assert encryptor.decrypt(envelope, tenant_id="tenant_x") == "pre-revocation secret"

        # Revoke version 1
        encryptor.kms.revoke_key("health-data-master", 1, reason="Emergency audit revocation")

        with pytest.raises(KeyRevokedError, match="is revoked"):
            encryptor.decrypt(envelope, tenant_id="tenant_x")


# ==============================================================================
# 4. Workstream 14.4 — Disaster Recovery & Key Resilience Tests
# ==============================================================================

class TestDisasterRecoveryAndKeyResilience:
    """Validates system behavior under disaster recovery and missing key scenarios."""

    def test_dr_missing_kek_version_fails_closed(self, temp_keystore_path):
        """Simulate disaster where historical KEK version 1 is lost; system must fail closed."""
        kms = FileBackedKMSProvider(storage_path=temp_keystore_path, master_passphrase="DrTest123!")
        encryptor = EnterpriseFieldEncryptor(kms_provider=kms)

        env1 = encryptor.encrypt("record v1", tenant_id="tenant_dr")
        kms.rotate_key("health-data-master")
        env2 = encryptor.encrypt("record v2", tenant_id="tenant_dr")

        assert env1.key_version == 1
        assert env2.key_version == 2

        # Manually purge version 1 from keystore (simulating key deletion disaster)
        del kms._keystore["health-data-master"]["versions"]["1"]
        kms._save()

        # Reload KMS in fresh instance
        fresh_kms = FileBackedKMSProvider(storage_path=temp_keystore_path, master_passphrase="DrTest123!")
        fresh_encryptor = EnterpriseFieldEncryptor(kms_provider=fresh_kms)

        # env1 must fail safely with KeyNotFoundError
        with pytest.raises(KeyNotFoundError, match="version 1 not found"):
            fresh_encryptor.decrypt(env1, tenant_id="tenant_dr")

        # env2 must decrypt perfectly without corruption
        assert fresh_encryptor.decrypt(env2, tenant_id="tenant_dr") == "record v2"

    def test_dr_corrupted_keystore_fails_closed(self, temp_keystore_path):
        """Corrupting the persistent keystore file must prevent loading corrupt keys."""
        kms = FileBackedKMSProvider(storage_path=temp_keystore_path, master_passphrase="DrTest123!")
        kms.generate_dek("key-1")

        # Corrupt keystore bytes on disk
        data = bytearray(temp_keystore_path.read_bytes())
        data[20] ^= 0xFF
        temp_keystore_path.write_bytes(data)

        # Reload must raise KMSError
        with pytest.raises(KMSError, match="Failed to decrypt persistent KMS keystore"):
            FileBackedKMSProvider(storage_path=temp_keystore_path, master_passphrase="DrTest123!")

    def test_dr_multi_tenant_backup_and_restore(self, temp_keystore_path):
        """Generate 50 records across 5 tenants, simulate backup, restore, and verify integrity."""
        kms = FileBackedKMSProvider(storage_path=temp_keystore_path, master_passphrase="DrRestoreTest123!")
        encryptor = EnterpriseFieldEncryptor(kms_provider=kms)

        records = []
        for i in range(50):
            tid = f"tenant_{i % 5}"
            uid = f"user_{i}"
            pt = f"Patient vitals payload #{i}: heart_rate=7{i % 10}"
            env = encryptor.encrypt(plaintext=pt, tenant_id=tid, user_id=uid)
            records.append((env, tid, uid, pt))

        # Rotate key halfway through
        kms.rotate_key("health-data-master")
        for i in range(25):
            tid = f"tenant_{i % 5}"
            uid = f"user_{i+50}"
            pt = f"Patient post-rotation payload #{i}: glucose=10{i % 10}"
            env = encryptor.encrypt(plaintext=pt, tenant_id=tid, user_id=uid)
            records.append((env, tid, uid, pt))

        # Simulate backup snapshot
        backup_path = temp_keystore_path.with_suffix(".backup")
        shutil.copy2(temp_keystore_path, backup_path)
        salt_backup = temp_keystore_path.with_suffix(".salt.backup")
        shutil.copy2(temp_keystore_path.with_suffix(".salt"), salt_backup)

        # Destroy primary keystore
        temp_keystore_path.unlink()
        temp_keystore_path.with_suffix(".salt").unlink()

        # Restore from backup
        shutil.copy2(backup_path, temp_keystore_path)
        shutil.copy2(salt_backup, temp_keystore_path.with_suffix(".salt"))

        # Verify all 75 records decrypt cleanly across both KEK versions
        restored_kms = FileBackedKMSProvider(storage_path=temp_keystore_path, master_passphrase="DrRestoreTest123!")
        restored_encryptor = EnterpriseFieldEncryptor(kms_provider=restored_kms)

        for env, tid, uid, pt in records:
            dec = restored_encryptor.decrypt(env, tenant_id=tid, user_id=uid)
            assert dec == pt
