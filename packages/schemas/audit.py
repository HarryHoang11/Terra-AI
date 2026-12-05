"""Pydantic V2 Contracts for the Cryptographic Hash-Chained Audit Ledger."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, Optional
from pydantic import BaseModel, Field


GENESIS_HASH = "0" * 64


class AuditLogEntry(BaseModel):
    """Immutable audit record sanitized of PII and linked in a cryptographic hash-chain."""

    audit_id: str = Field(..., description="Unique audit event ID.")
    timestamp: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="Audit event timestamp (UTC).",
    )
    request_id: str = Field(..., description="Correlation request ID.")
    component: str = Field(..., description="Emitting component ('router', 'vision', 'retrieval', 'verifier').")
    sanitized_text: str = Field(..., description="Scrubbed text payload with PII redacted.")
    redaction_count: int = Field(default=0, description="Total number of PII items sanitized.")
    contains_pii: bool = Field(default=False, description="True if any PII pattern was detected and removed.")
    prev_hash: str = Field(default=GENESIS_HASH, description="Cryptographic hash of the preceding audit entry.")
    payload_sha256: str = Field(..., description="SHA-256 hash chaining prev_hash and sanitized text.")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Safe execution metadata.")


class AuditLedgerCheckpoint(BaseModel):
    """External cryptographic anchor representing an authenticated snapshot of the ledger."""

    checkpoint_id: str = Field(..., description="Unique checkpoint sequence identifier.")
    timestamp: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="Checkpoint generation timestamp.",
    )
    entry_count: int = Field(..., description="Total number of audit events committed up to this checkpoint.")
    tip_hash: str = Field(..., description="Cryptographic SHA-256 hash of the most recent audit entry (tip).")
    merkle_root: str = Field(..., description="Cryptographic root / integrity digest over all entry hashes.")
    signature: Optional[str] = Field(default=None, description="HMAC-SHA256 signature authenticating the checkpoint anchor.")
