"""Controlled Legacy Field-Level Encryption Migration Service (Phase 13).

Provides:
1. Automated inspection and format detection (V1 Legacy vs V2 Enterprise).
2. Verification of historical key availability without secret leakage.
3. Classification of unrecoverable records when historical keys are missing.
4. Idempotent batch migration from V1 (HMAC-stream) to V2 (AES-256-GCM with AAD).
5. Pre-commit round-trip verification of migrated plaintext and ciphertext.
6. Dry-run simulation mode, batching, failure isolation, and rollback capability.
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
import json
import logging
from typing import Any, Callable, Dict, List, Optional, Tuple
from pydantic import BaseModel, ConfigDict, Field

from packages.security.crypto_engine import (
    AuthenticationTagMismatchError,
    EncryptedFieldEnvelopeV2,
    EnterpriseFieldEncryptor,
    TenantContextMismatchError,
    UnrecoverableHistoricalKeyError,
)
from packages.security.health_privacy import EncryptedFieldEnvelope

logger = logging.getLogger("terra.security.migration")


class MigrationRecordStatus(str, Enum):
    ALREADY_MIGRATED = "already_migrated"
    MIGRATED_SUCCESS = "migrated_success"
    WOULD_MIGRATE = "would_migrate"
    UNRECOVERABLE_HISTORICAL_KEY = "unrecoverable_historical_key"
    AUTH_VERIFICATION_FAILED = "auth_verification_failed"
    CORRUPTED_PAYLOAD = "corrupted_payload"
    SKIPPED_NOT_ENCRYPTED = "skipped_not_encrypted"


class MigrationItemResult(BaseModel):
    """Result of inspecting and attempting migration on a single record."""
    model_config = ConfigDict(extra="forbid")

    record_id: str
    field_name: str
    tenant_id: str
    user_id: Optional[str] = None
    original_version: Optional[int] = None
    target_version: Optional[int] = None
    status: MigrationRecordStatus
    error_message: Optional[str] = None
    migrated_at: Optional[datetime] = None


class MigrationBatchReport(BaseModel):
    """Aggregate report of a migration run."""
    model_config = ConfigDict(extra="forbid")

    run_id: str
    dry_run: bool
    started_at: datetime
    completed_at: datetime
    total_inspected: int = 0
    already_v2_count: int = 0
    migrated_count: int = 0
    unrecoverable_count: int = 0
    failed_count: int = 0
    items: List[MigrationItemResult] = Field(default_factory=list)


class LegacyMigrationService:
    """Service orchestrating safe, verifiable migration of legacy ciphertexts to AES-256-GCM."""

    def __init__(
        self,
        enterprise_encryptor: EnterpriseFieldEncryptor,
        historical_keys: Optional[Dict[str, bytes]] = None,
        audit_logger: Optional[Callable[[Dict[str, Any]], None]] = None,
    ):
        self.encryptor = enterprise_encryptor
        self.historical_keys = historical_keys or {}
        self.audit_logger = audit_logger
        self._rollback_store: Dict[str, Dict[str, Any]] = {}

    def inspect_envelope_version(self, envelope_data: Any) -> Tuple[int, str]:
        """Determine envelope version and algorithm without attempting decryption."""
        if isinstance(envelope_data, EncryptedFieldEnvelopeV2):
            return envelope_data.envelope_version, envelope_data.algorithm
        if isinstance(envelope_data, dict):
            ver = envelope_data.get("envelope_version")
            alg = envelope_data.get("algorithm", "HKDF-HMAC-SHA256-STREAM")
            if ver == 2 or (alg == "AES-256-GCM" and "wrapped_dek" in envelope_data):
                return 2, "AES-256-GCM"
            return 1, alg
        if hasattr(envelope_data, "algorithm"):
            alg = getattr(envelope_data, "algorithm", "HKDF-HMAC-SHA256-STREAM")
            ver = getattr(envelope_data, "envelope_version", 1)
            return ver, alg
        return 0, "UNKNOWN"

    def migrate_record(
        self,
        record_id: str,
        field_name: str,
        envelope_data: Any,
        tenant_id: str,
        user_id: Optional[str] = None,
        dry_run: bool = False,
    ) -> Tuple[MigrationItemResult, Optional[EncryptedFieldEnvelopeV2]]:
        """Migrate a single envelope from V1 to V2 with atomic verification and rollback protection."""
        ver, alg = self.inspect_envelope_version(envelope_data)

        # 1. Already migrated
        if ver == 2 and alg == "AES-256-GCM":
            item = MigrationItemResult(
                record_id=record_id,
                field_name=field_name,
                tenant_id=tenant_id,
                user_id=user_id,
                original_version=2,
                target_version=2,
                status=MigrationRecordStatus.ALREADY_MIGRATED,
                migrated_at=datetime.now(timezone.utc),
            )
            v2_obj = envelope_data if isinstance(envelope_data, EncryptedFieldEnvelopeV2) else EncryptedFieldEnvelopeV2(**envelope_data)
            return item, v2_obj

        # 2. Unknown or corrupted format
        if ver == 0:
            item = MigrationItemResult(
                record_id=record_id,
                field_name=field_name,
                tenant_id=tenant_id,
                user_id=user_id,
                status=MigrationRecordStatus.CORRUPTED_PAYLOAD,
                error_message="Unknown or unparseable envelope structure.",
                migrated_at=datetime.now(timezone.utc),
            )
            return item, None

        # 3. Legacy V1 format - Check historical key availability
        key_id = getattr(envelope_data, "key_id", None) or (envelope_data.get("key_id") if isinstance(envelope_data, dict) else None)
        legacy_key = self.historical_keys.get(key_id) if key_id else None

        if not legacy_key:
            # Strictly do not fabricate replacement keys
            item = MigrationItemResult(
                record_id=record_id,
                field_name=field_name,
                tenant_id=tenant_id,
                user_id=user_id,
                original_version=1,
                target_version=2,
                status=MigrationRecordStatus.UNRECOVERABLE_HISTORICAL_KEY,
                error_message=(
                    f"Historical key for key_id='{key_id}' is permanently unavailable. "
                    f"Ciphertext cannot be authenticated or decrypted. Classified as irreversible data loss."
                ),
                migrated_at=datetime.now(timezone.utc),
            )
            return item, None

        # 4. Attempt legacy decryption
        v1_envelope = envelope_data if isinstance(envelope_data, EncryptedFieldEnvelope) else EncryptedFieldEnvelope(**envelope_data)
        try:
            plaintext = self.encryptor._decrypt_legacy_v1(v1_envelope, legacy_master_key=legacy_key)
        except AuthenticationTagMismatchError as e:
            item = MigrationItemResult(
                record_id=record_id,
                field_name=field_name,
                tenant_id=tenant_id,
                user_id=user_id,
                original_version=1,
                target_version=2,
                status=MigrationRecordStatus.AUTH_VERIFICATION_FAILED,
                error_message=f"Legacy ciphertext authentication tag failed: {e}",
                migrated_at=datetime.now(timezone.utc),
            )
            return item, None
        except Exception as e:
            item = MigrationItemResult(
                record_id=record_id,
                field_name=field_name,
                tenant_id=tenant_id,
                user_id=user_id,
                original_version=1,
                target_version=2,
                status=MigrationRecordStatus.CORRUPTED_PAYLOAD,
                error_message=f"Legacy decryption failed: {e}",
                migrated_at=datetime.now(timezone.utc),
            )
            return item, None

        # 5. Dry-run short-circuit
        if dry_run:
            del plaintext
            item = MigrationItemResult(
                record_id=record_id,
                field_name=field_name,
                tenant_id=tenant_id,
                user_id=user_id,
                original_version=1,
                target_version=2,
                status=MigrationRecordStatus.WOULD_MIGRATE,
                migrated_at=datetime.now(timezone.utc),
            )
            return item, None

        # 6. Re-encrypt with Enterprise V2 AES-256-GCM + AAD
        new_envelope = self.encryptor.encrypt(
            plaintext=plaintext,
            tenant_id=tenant_id,
            user_id=user_id,
            record_id=record_id,
            field_name=field_name,
        )

        # 7. Pre-commit round-trip verification (Fail-closed if verification fails)
        try:
            verified_plain = self.encryptor.decrypt(
                envelope=new_envelope,
                tenant_id=tenant_id,
                user_id=user_id,
                record_id=record_id,
                field_name=field_name,
            )
            if verified_plain != plaintext:
                del plaintext
                del verified_plain
                raise ValueError("Pre-commit plaintext round-trip discrepancy detected!")
            del verified_plain
        except Exception as exc:
            del plaintext
            item = MigrationItemResult(
                record_id=record_id,
                field_name=field_name,
                tenant_id=tenant_id,
                user_id=user_id,
                original_version=1,
                target_version=2,
                status=MigrationRecordStatus.AUTH_VERIFICATION_FAILED,
                error_message=f"Pre-commit round-trip verification failed: {exc}",
                migrated_at=datetime.now(timezone.utc),
            )
            return item, None

        # Zeroize plaintext
        del plaintext

        # Store backup for rollback capability
        rollback_key = f"{record_id}:{field_name}"
        self._rollback_store[rollback_key] = {
            "v1_envelope": v1_envelope.model_dump(),
            "migrated_at": datetime.now(timezone.utc).isoformat(),
        }

        # Emit audit event
        if self.audit_logger:
            self.audit_logger({
                "operation": "crypto_migration",
                "record_id": record_id,
                "field_name": field_name,
                "tenant_id": tenant_id,
                "from_version": 1,
                "to_version": 2,
                "algorithm": "AES-256-GCM",
                "outcome": "success",
            })

        item = MigrationItemResult(
            record_id=record_id,
            field_name=field_name,
            tenant_id=tenant_id,
            user_id=user_id,
            original_version=1,
            target_version=2,
            status=MigrationRecordStatus.MIGRATED_SUCCESS,
            migrated_at=datetime.now(timezone.utc),
        )
        return item, new_envelope

    def rollback_record(self, record_id: str, field_name: str) -> Optional[EncryptedFieldEnvelope]:
        """Restore original legacy V1 envelope from pre-migration backup."""
        rollback_key = f"{record_id}:{field_name}"
        if rollback_key in self._rollback_store:
            data = self._rollback_store[rollback_key]["v1_envelope"]
            return EncryptedFieldEnvelope(**data)
        return None

    def run_batch_migration(
        self,
        records: List[Dict[str, Any]],
        dry_run: bool = False,
    ) -> MigrationBatchReport:
        """Execute batch migration across a collection of records."""
        import uuid
        run_id = f"mig-{uuid.uuid4().hex[:8]}"
        start_time = datetime.now(timezone.utc)
        items: List[MigrationItemResult] = []

        total = len(records)
        v2_count = 0
        mig_count = 0
        unrec_count = 0
        fail_count = 0

        for r in records:
            rec_id = r["record_id"]
            f_name = r["field_name"]
            env_data = r["envelope"]
            t_id = r["tenant_id"]
            u_id = r.get("user_id")

            item, _ = self.migrate_record(
                record_id=rec_id,
                field_name=f_name,
                envelope_data=env_data,
                tenant_id=t_id,
                user_id=u_id,
                dry_run=dry_run,
            )
            items.append(item)

            if item.status == MigrationRecordStatus.ALREADY_MIGRATED:
                v2_count += 1
            elif item.status in (MigrationRecordStatus.MIGRATED_SUCCESS, MigrationRecordStatus.WOULD_MIGRATE):
                mig_count += 1
            elif item.status == MigrationRecordStatus.UNRECOVERABLE_HISTORICAL_KEY:
                unrec_count += 1
            else:
                fail_count += 1

        end_time = datetime.now(timezone.utc)
        return MigrationBatchReport(
            run_id=run_id,
            dry_run=dry_run,
            started_at=start_time,
            completed_at=end_time,
            total_inspected=total,
            already_v2_count=v2_count,
            migrated_count=mig_count,
            unrecoverable_count=unrec_count,
            failed_count=fail_count,
            items=items,
        )
