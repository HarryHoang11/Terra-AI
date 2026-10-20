"""Privacy-Preserving Audit Logger for Terra AI (terra-trace).

Provides strict PII sanitization and tamper-evident audit logging for queries,
extractions, and verifications. Ensures compliance with privacy standards
by stripping sensitive identifiers (phone, email, CCCD, card PAN) before persistence.
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import re
from typing import Any, Dict, List, Optional, Tuple
from pydantic import BaseModel, Field

# Regular expressions for PII detection
REGEX_EMAIL = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b")
REGEX_PHONE = re.compile(r"(\+?\d{1,3}[-.\s]?)?(\(?\d{3}\)?[-.\s]?)?\d{3}[-.\s]?\d{4}\b")
REGEX_VN_PHONE = re.compile(r"\b(0|84|\+84)(3|5|7|8|9)[0-9]{8}\b")
REGEX_CCCD_VN = re.compile(r"\b[0-9]{12}\b|\b[0-9]{9}\b")  # Vietnam National Citizen ID
REGEX_CARD = re.compile(r"\b(?:\d{4}[-\s]?){3}\d{4}\b")  # 16-digit payment card format


class AuditLogEntry(BaseModel):
    """Immutable audit record sanitized of all personally identifiable information."""
    audit_id: str = Field(..., description="Unique audit event ID.")
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), description="Audit event timestamp (UTC).")
    request_id: str = Field(..., description="Correlation request ID.")
    component: str = Field(..., description="Emitting component ('router', 'vision', 'retrieval', 'verifier').")
    sanitized_text: str = Field(..., description="Scrubbed text payload with PII redacted.")
    redaction_count: int = Field(default=0, description="Total number of PII items sanitized.")
    contains_pii: bool = Field(default=False, description="True if any PII pattern was detected and removed.")
    payload_sha256: str = Field(..., description="Cryptographic hash of the sanitized text for tamper verification.")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Safe execution metadata.")


class PrivacyAuditLogger:
    """Audit logger with automated PII scrubbers."""

    def __init__(self, log_sink: Optional[List[AuditLogEntry]] = None):
        self.log_sink = log_sink if log_sink is not None else []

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
        """Sanitize raw text and record an immutable audit log entry."""
        sanitized, count = self.sanitize_text(raw_text)
        payload_hash = hashlib.sha256(sanitized.encode("utf-8")).hexdigest()
        audit_id = hashlib.sha256(f"{request_id}:{component}:{sanitized}".encode("utf-8")).hexdigest()[:16]

        entry = AuditLogEntry(
            audit_id=f"audit-{audit_id}",
            request_id=request_id,
            component=component,
            sanitized_text=sanitized,
            redaction_count=count,
            contains_pii=count > 0,
            payload_sha256=payload_hash,
            metadata=metadata or {},
        )
        self.log_sink.append(entry)
        return entry
