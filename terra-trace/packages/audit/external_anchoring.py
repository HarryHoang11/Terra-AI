"""
Phase 17.6 - External Cryptographic Audit Anchoring Subsystem.
Implements independent checkpointing, tamper-evident external anchoring,
chained checkpoint linkage, and multi-key rotation strategies.

Supports selected data-integrity controls relevant to US FDA 21 CFR Part 11 and EU GMP Annex 11.
"""

import hmac
import hashlib
import json
from datetime import datetime, timezone
from typing import List, Dict, Optional, Tuple, Any
from pydantic import BaseModel, Field

from packages.audit.privacy_logger import GENESIS_HASH


class ExternalCheckpoint(BaseModel):
    """Immutable external cryptographic checkpoint anchoring the audit ledger."""
    checkpoint_id: str = Field(..., description="Unique checkpoint sequence identifier.")
    sequence_number: int = Field(..., description="Monotonically increasing checkpoint index.")
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), description="Generation timestamp (UTC).")
    entry_count: int = Field(..., description="Audit ledger height at time of checkpoint.")
    tip_hash: str = Field(..., description="SHA-256 hash of the most recent audit entry at height.")
    merkle_root: str = Field(..., description="Deterministic root digest over all payload_sha256 entries.")
    prev_checkpoint_hash: str = Field(default=GENESIS_HASH, description="SHA-256 digest of previous checkpoint.")
    key_id: str = Field(default="v1", description="Identifier of the cryptographic signing key.")
    signature: Optional[str] = Field(default=None, description="HMAC-SHA256 signature authenticating the checkpoint.")

    def compute_checkpoint_hash(self) -> str:
        """Compute SHA-256 digest over the canonical checkpoint representation."""
        payload = (
            f"{self.checkpoint_id}:{self.sequence_number}:{self.timestamp.isoformat()}:"
            f"{self.entry_count}:{self.tip_hash}:{self.merkle_root}:{self.prev_checkpoint_hash}:{self.key_id}"
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class ExternalAnchorManager:
    """Manages periodic cryptographic checkpoint generation, anchoring, and verification."""

    def __init__(self, key_ring: Optional[Dict[str, str]] = None):
        """Initialize with a key ring mapping key_id -> secret_key string."""
        self.key_ring: Dict[str, str] = key_ring or {}
        self.checkpoints: List[ExternalCheckpoint] = []

    def register_key(self, key_id: str, secret_key: str) -> None:
        """Register or rotate a signing key."""
        self.key_ring[key_id] = secret_key

    def sign_checkpoint(self, checkpoint: ExternalCheckpoint, key_id: str) -> str:
        """Compute HMAC-SHA256 signature using the specified active key."""
        if key_id not in self.key_ring:
            raise ValueError(f"Signing key '{key_id}' not found in key ring.")
        secret = self.key_ring[key_id]
        payload = (
            f"{checkpoint.checkpoint_id}:{checkpoint.sequence_number}:{checkpoint.timestamp.isoformat()}:"
            f"{checkpoint.entry_count}:{checkpoint.tip_hash}:{checkpoint.merkle_root}:"
            f"{checkpoint.prev_checkpoint_hash}:{key_id}"
        )
        return hmac.new(secret.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()

    def create_checkpoint(
        self,
        audit_backend: Any,
        key_id: str = "v1",
        checkpoint_id: Optional[str] = None,
    ) -> ExternalCheckpoint:
        """Generate an external anchor for the current state of the audit backend."""
        entries = audit_backend.fetch_all()
        entry_count = len(entries)
        tip_hash = entries[-1].payload_sha256 if entries else GENESIS_HASH

        # Compute Merkle / deterministic root
        if entries:
            combined = ":".join(e.payload_sha256 for e in entries)
            merkle_root = hashlib.sha256(combined.encode("utf-8")).hexdigest()
        else:
            merkle_root = GENESIS_HASH

        # Compute previous checkpoint linkage
        prev_cp_hash = self.checkpoints[-1].compute_checkpoint_hash() if self.checkpoints else GENESIS_HASH
        seq_num = len(self.checkpoints) + 1
        cp_id = checkpoint_id or f"anchor-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}-{seq_num}"

        cp = ExternalCheckpoint(
            checkpoint_id=cp_id,
            sequence_number=seq_num,
            timestamp=datetime.now(timezone.utc),
            entry_count=entry_count,
            tip_hash=tip_hash,
            merkle_root=merkle_root,
            prev_checkpoint_hash=prev_cp_hash,
            key_id=key_id,
        )
        cp.signature = self.sign_checkpoint(cp, key_id)
        self.checkpoints.append(cp)
        return cp

    def verify_checkpoint(
        self,
        checkpoint: ExternalCheckpoint,
        audit_backend: Any,
    ) -> Tuple[bool, str]:
        """Verify the audit backend records against an anchored checkpoint."""
        # 1. Authenticate signature
        key_id = checkpoint.key_id
        if key_id not in self.key_ring:
            return False, f"Key '{key_id}' unknown: cannot authenticate checkpoint signature."
        expected_sig = self.sign_checkpoint(checkpoint, key_id)
        if not hmac.compare_digest(checkpoint.signature or "", expected_sig):
            return False, "Checkpoint signature verification failed: forged or tampered anchor."

        # 2. Verify underlying audit ledger integrity (payload content & hash linkage)
        if hasattr(audit_backend, "verify_integrity"):
            try:
                ledger_valid, ledger_msg = audit_backend.verify_integrity()
                if not ledger_valid:
                    return False, f"Audit ledger integrity check failed: {ledger_msg}"
            except Exception as exc:
                return False, f"Audit ledger integrity check error: {exc}"

        # 3. Fetch backend entries
        try:
            entries = audit_backend.fetch_all()
        except Exception as exc:
            return False, f"Failed to fetch audit entries: {exc}"

        # 4. Check for tail-truncation or rollback
        if len(entries) < checkpoint.entry_count:
            return False, (
                f"Tail-truncation / rollback detected: database has {len(entries)} entries, "
                f"but anchored checkpoint requires {checkpoint.entry_count} entries."
            )

        # 5. Check tip hash matching at checkpoint height
        if checkpoint.entry_count > 0:
            target_entry = entries[checkpoint.entry_count - 1]
            if target_entry.payload_sha256 != checkpoint.tip_hash:
                return False, (
                    f"Historical rewrite detected! Tip hash mismatch at height {checkpoint.entry_count}: "
                    f"anchored '{checkpoint.tip_hash}', but database contains '{target_entry.payload_sha256}'."
                )

        # 6. Check root digest matching (detects full historical rewrite)
        sub_entries = entries[:checkpoint.entry_count]
        if sub_entries:
            combined = ":".join(e.payload_sha256 for e in sub_entries)
            current_root = hashlib.sha256(combined.encode("utf-8")).hexdigest()
        else:
            current_root = GENESIS_HASH

        if current_root != checkpoint.merkle_root:
            return False, (
                "Historical rewrite detected! An attacker recomputed the hash chain: "
                f"anchored root '{checkpoint.merkle_root}', computed root '{current_root}'."
            )

        return True, f"Checkpoint '{checkpoint.checkpoint_id}' successfully verified against ledger."

    def verify_checkpoint_chain(self) -> Tuple[bool, str]:
        """Verify the unbroken continuity of the external checkpoint hash-chain."""
        if not self.checkpoints:
            return True, "No checkpoints to verify."

        expected_prev = GENESIS_HASH
        for idx, cp in enumerate(self.checkpoints):
            # Verify signature
            if cp.key_id not in self.key_ring:
                return False, f"Checkpoint {idx} has unknown key_id '{cp.key_id}'"
            expected_sig = self.sign_checkpoint(cp, cp.key_id)
            if not hmac.compare_digest(cp.signature or "", expected_sig):
                return False, f"Checkpoint {idx} signature invalid."

            # Verify previous checkpoint linkage
            if cp.prev_checkpoint_hash != expected_prev:
                return False, (
                    f"Checkpoint chain broken at index {idx} ({cp.checkpoint_id}): "
                    f"expected prev '{expected_prev}', found '{cp.prev_checkpoint_hash}'."
                )
            expected_prev = cp.compute_checkpoint_hash()

        return True, f"Checkpoint chain verified ({len(self.checkpoints)} anchors)."
