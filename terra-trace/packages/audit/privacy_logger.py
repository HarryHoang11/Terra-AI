"""Privacy-Preserving Audit Logger with Cryptographic Hash Chaining for Terra AI.

Provides strict PII sanitization and an append-only, tamper-evident hash-chained audit ledger.
Ensures compliance with privacy standards by stripping sensitive identifiers (phone, email, CCCD, card PAN)
before persistence, while maintaining mathematical auditability and persistent durability (Phase 9C).
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import hmac
from pathlib import Path
import re
import threading
from typing import Any, Dict, List, Optional, Tuple, TYPE_CHECKING
from pydantic import BaseModel, Field

if TYPE_CHECKING:
    from packages.audit.storage_backend import AuditStorageBackend

# Regular expressions for PII detection
REGEX_EMAIL = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b")
REGEX_PHONE = re.compile(r"(\+?\d{1,3}[-.\s]?)?(\(?\d{3}\)?[-.\s]?)?\d{3}[-.\s]?\d{4}\b")
REGEX_VN_PHONE = re.compile(r"\b(0|84|\+84)(3|5|7|8|9)[0-9]{8}\b")
REGEX_CCCD_VN = re.compile(r"\b[0-9]{12}\b|\b[0-9]{9}\b")  # Vietnam National Citizen ID
REGEX_CARD = re.compile(r"\b(?:\d{4}[-\s]?){3}\d{4}\b")  # 16-digit payment card format
REGEX_VN_BHYT = re.compile(r"\b[A-Z]{2}[1-9][0-9]{12}\b")  # Vietnam Health Insurance (BHYT)
REGEX_MRN = re.compile(r"\b(?:MRN|BA|BN)[-:\s]?[0-9]{6,12}\b", re.IGNORECASE)  # Medical Record Number


GENESIS_HASH = "0" * 64


class AuditLogEntry(BaseModel):
    """Immutable audit record sanitized of PII and linked in a cryptographic hash-chain."""
    audit_id: str = Field(..., description="Unique audit event ID.")
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), description="Audit event timestamp (UTC).")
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
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), description="Checkpoint generation timestamp.")
    entry_count: int = Field(..., description="Total number of audit events committed up to this checkpoint.")
    tip_hash: str = Field(..., description="Cryptographic SHA-256 hash of the most recent audit entry (tip).")
    merkle_root: str = Field(..., description="Cryptographic root / integrity digest over all entry hashes.")
    signature: Optional[str] = Field(default=None, description="HMAC-SHA256 signature authenticating the checkpoint anchor.")


class PrivacyAuditLogger:
    """Audit logger with automated PII scrubbers, cryptographic chain verification, and persistent backends."""

    def __init__(
        self,
        log_sink: Optional[List[AuditLogEntry]] = None,
        backend: Optional[Any] = None,
        storage_url: Optional[str] = None,
        storage_file: Optional[Path | str] = None,
        fail_closed_on_storage_error: bool = True,
        auto_load: bool = True,
    ):
        self.fail_closed_on_storage_error = fail_closed_on_storage_error
        self.backend: Optional[Any] = backend
        self._lock = threading.RLock()

        # Pluggable backend resolution if not directly supplied
        if self.backend is None:
            if storage_url is not None:
                from packages.audit.storage_backend import PostgresAuditBackend
                self.backend = PostgresAuditBackend(db_url=storage_url)
            elif storage_file is not None:
                from packages.audit.storage_backend import JsonlAuditBackend
                self.backend = JsonlAuditBackend(file_path=storage_file)

        # Initialize log_sink
        if log_sink is not None:
            self.log_sink: List[AuditLogEntry] = log_sink
        elif self.backend is not None and auto_load:
            # Rehydrate from persistent storage upon startup/restart
            try:
                self.log_sink = self.backend.fetch_all()
            except Exception:
                # If database is offline during constructor, initialize empty sink
                self.log_sink = []
        else:
            self.log_sink = []

    def reload_from_storage(self) -> int:
        """Reload and synchronize in-memory log sink from persistent storage backend."""
        with self._lock:
            if self.backend is not None:
                self.log_sink = self.backend.fetch_all()
            return len(self.log_sink)

    def is_persistent(self) -> bool:
        """Return True if an external durable storage backend is attached."""
        return self.backend is not None

    def close(self) -> None:
        """Release underlying storage backend resources (e.g. database connection pool)."""
        with self._lock:
            if self.backend is not None and hasattr(self.backend, "close"):
                self.backend.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()

    def verify_storage_integrity(self) -> Tuple[bool, str]:
        """Verify the integrity of the underlying storage directly."""
        if self.backend is not None:
            return self.backend.verify_integrity()
        return self.verify_chain_integrity(), f"In-memory sink verified ({len(self.log_sink)} entries)."

    @classmethod
    def sanitize_text(cls, text: str) -> Tuple[str, int]:
        """Scrub PII from input text and return (sanitized_text, count_of_redactions)."""
        if not text:
            return "", 0

        redaction_count = 0

        # Redact Credit Card numbers
        def _sub_card(match):
            nonlocal redaction_count
            redaction_count += 1
            return "[REDACTED_CARD]"
        text = REGEX_CARD.sub(_sub_card, text)

        # Redact Vietnamese National ID (CCCD/CMND)
        def _sub_cccd(match):
            nonlocal redaction_count
            redaction_count += 1
            return "[REDACTED_NATIONAL_ID]"
        text = REGEX_CCCD_VN.sub(_sub_cccd, text)

        # Redact Vietnam Health Insurance Number (BHYT)
        def _sub_bhyt(match):
            nonlocal redaction_count
            redaction_count += 1
            return "[REDACTED_BHYT_ID]"
        text = REGEX_VN_BHYT.sub(_sub_bhyt, text)

        # Redact Medical Record Number (MRN)
        def _sub_mrn(match):
            nonlocal redaction_count
            redaction_count += 1
            return "[REDACTED_MRN]"
        text = REGEX_MRN.sub(_sub_mrn, text)

        # Redact Emails
        def _sub_email(match):
            nonlocal redaction_count
            redaction_count += 1
            return "[REDACTED_EMAIL]"
        text = REGEX_EMAIL.sub(_sub_email, text)

        # Redact Vietnamese & international phone numbers
        def _sub_phone(match):
            nonlocal redaction_count
            redaction_count += 1
            return "[REDACTED_PHONE]"
        text = REGEX_VN_PHONE.sub(_sub_phone, text)
        text = REGEX_PHONE.sub(_sub_phone, text)

        return text, redaction_count

    def record_event(
        self,
        request_id: str,
        component: str,
        raw_text: str,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> AuditLogEntry:
        """Sanitize raw text, bind to preceding log entry hash, persist, and record immutable audit event."""
        sanitized, count = self.sanitize_text(raw_text)

        with self._lock:
            # If backend supports atomic append_event, delegate to guarantee linear hash-chain under concurrency
            if self.backend is not None and hasattr(self.backend, "append_event"):
                try:
                    entry = self.backend.append_event(
                        request_id=request_id,
                        component=component,
                        sanitized_text=sanitized,
                        redaction_count=count,
                        contains_pii=count > 0,
                        metadata=metadata or {},
                    )
                except Exception:
                    if self.fail_closed_on_storage_error:
                        raise
                    # Non fail-closed fallback
                    return AuditLogEntry(
                        audit_id="audit-failed",
                        request_id=request_id,
                        component=component,
                        sanitized_text=sanitized,
                        redaction_count=count,
                        contains_pii=count > 0,
                        prev_hash=GENESIS_HASH,
                        payload_sha256=GENESIS_HASH,
                        metadata=metadata or {},
                    )
            else:
                # Standalone or in-memory hash chain computation
                if self.log_sink:
                    prev_hash = self.log_sink[-1].payload_sha256
                elif self.backend is not None:
                    tip = self.backend.get_tip()
                    prev_hash = tip.payload_sha256 if tip is not None else GENESIS_HASH
                else:
                    prev_hash = GENESIS_HASH

                # Hash chain: H(prev_hash || request_id || component || sanitized_text)
                hash_input = f"{prev_hash}:{request_id}:{component}:{sanitized}"
                payload_hash = hashlib.sha256(hash_input.encode("utf-8")).hexdigest()
                audit_id = hashlib.sha256(f"{request_id}:{component}:{sanitized}".encode("utf-8")).hexdigest()[:16]

                entry = AuditLogEntry(
                    audit_id=f"audit-{audit_id}",
                    request_id=request_id,
                    component=component,
                    sanitized_text=sanitized,
                    redaction_count=count,
                    contains_pii=count > 0,
                    prev_hash=prev_hash,
                    payload_sha256=payload_hash,
                    metadata=metadata or {},
                )

                # Persist to backend if attached
                if self.backend is not None:
                    try:
                        self.backend.append(entry)
                    except Exception:
                        if self.fail_closed_on_storage_error:
                            raise
                        return entry

            self.log_sink.append(entry)
            return entry

    def log_event(
        self,
        event_type: str,
        payload: Dict[str, Any],
        request_id: Optional[str] = None,
        component: str = "orchestrator",
    ) -> AuditLogEntry:
        """Structured event logging convenience wrapper around record_event."""
        import json
        req_id = request_id or str(payload.get("request_id") or payload.get("plan_id") or "global")
        text_repr = f"[{event_type}] {json.dumps(payload, default=str)}"
        return self.record_event(
            request_id=req_id,
            component=component,
            raw_text=text_repr,
            metadata={"event_type": event_type, **payload},
        )

    def get_event_count(self) -> int:
        """Return total count of recorded audit entries."""
        with self._lock:
            return len(self.log_sink)

    def verify_ledger_integrity(self) -> bool:
        """Alias for verify_chain_integrity."""
        return self.verify_chain_integrity()

    def verify_chain_integrity(self) -> bool:
        """Verify mathematical integrity of the audit log chain from genesis to tip."""
        with self._lock:
            # If persistent storage backend is attached, verify storage integrity first
            if self.backend is not None and hasattr(self.backend, "verify_integrity"):
                ok, _ = self.backend.verify_integrity()
                if not ok:
                    return False

            expected_prev = GENESIS_HASH
            for entry in self.log_sink:
                if entry.prev_hash != expected_prev:
                    return False
                hash_input = f"{entry.prev_hash}:{entry.request_id}:{entry.component}:{entry.sanitized_text}"
                recomputed = hashlib.sha256(hash_input.encode("utf-8")).hexdigest()
                if entry.payload_sha256 != recomputed:
                    return False
                expected_prev = entry.payload_sha256
            return True

    def compute_merkle_root(self, up_to_count: Optional[int] = None) -> str:
        """Compute deterministic root digest over payload_sha256 hashes in current ledger."""
        with self._lock:
            entries = self.log_sink[:up_to_count] if up_to_count is not None else self.log_sink
            if not entries:
                return GENESIS_HASH
            combined = ":".join(entry.payload_sha256 for entry in entries)
            return hashlib.sha256(combined.encode("utf-8")).hexdigest()

    @classmethod
    def sign_checkpoint(cls, checkpoint: AuditLedgerCheckpoint, secret_key: str) -> str:
        """Compute HMAC-SHA256 signature for checkpoint authentication."""
        payload = f"{checkpoint.checkpoint_id}:{checkpoint.entry_count}:{checkpoint.tip_hash}:{checkpoint.merkle_root}"
        return hmac.new(secret_key.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()

    def create_checkpoint(
        self,
        checkpoint_id: Optional[str] = None,
        signing_key: Optional[str] = None,
    ) -> AuditLedgerCheckpoint:
        """Generate an external anchor/checkpoint for external verification with optional HMAC signing."""
        with self._lock:
            tip_hash = self.log_sink[-1].payload_sha256 if self.log_sink else GENESIS_HASH
            count = len(self.log_sink)
            root = self.compute_merkle_root()
            cp_id = checkpoint_id or f"cp-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}-{count}"
            cp = AuditLedgerCheckpoint(
                checkpoint_id=cp_id,
                entry_count=count,
                tip_hash=tip_hash,
                merkle_root=root,
                signature=None,
            )
            if signing_key:
                cp.signature = self.sign_checkpoint(cp, signing_key)
            return cp

    def verify_checkpoint(
        self,
        checkpoint: AuditLedgerCheckpoint,
        signing_key: Optional[str] = None,
        last_known_entry_count: Optional[int] = None,
    ) -> Tuple[bool, str]:
        """Verify current ledger against an external anchor/checkpoint.
        
        Detects tail-truncation, rollbacks, forgery, and historical alterations.
        """
        # 1. Authenticate signature if key is provided or checkpoint is signed
        if signing_key:
            if not checkpoint.signature:
                return False, "Checkpoint signature is missing; unauthenticated anchor rejected."
            expected_sig = self.sign_checkpoint(checkpoint, signing_key)
            if not hmac.compare_digest(checkpoint.signature, expected_sig):
                return False, "Checkpoint signature verification failed: forged or altered checkpoint."

        # 2. Check for rollback attacks
        if last_known_entry_count is not None and checkpoint.entry_count < last_known_entry_count:
            return False, (
                f"Rollback attack detected: checkpoint entry count {checkpoint.entry_count} is less than "
                f"last known height {last_known_entry_count}."
            )

        # 3. Verify internal chain integrity
        if not self.verify_chain_integrity():
            return False, "Internal hash-chain is corrupt or tampered."

        # 4. Check length (detects tail-truncation or missing trailing entries)
        with self._lock:
            if len(self.log_sink) < checkpoint.entry_count:
                return False, (
                    f"Tail-truncation detected: ledger has {len(self.log_sink)} entries, "
                    f"but checkpoint requires {checkpoint.entry_count} entries."
                )

            # 5. Check tip hash matching at checkpoint height
            target_entry = self.log_sink[checkpoint.entry_count - 1]
            if target_entry.payload_sha256 != checkpoint.tip_hash:
                return False, (
                    f"Checkpoint tip hash mismatch at index {checkpoint.entry_count - 1}. "
                    f"Expected '{checkpoint.tip_hash}', found '{target_entry.payload_sha256}'."
                )

        # 6. Check root digest matching
        current_root_at_height = self.compute_merkle_root(up_to_count=checkpoint.entry_count)
        if current_root_at_height != checkpoint.merkle_root:
            return False, "Checkpoint root digest mismatch: history was altered and re-chained."

        return True, "Checkpoint verified successfully."
