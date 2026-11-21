"""Grounded Knowledge Memory Architecture (Phase 17.2.5).

Implements epistemic memory separation:
1. Working Memory: Transient, unverified hypotheses and query intermediate states.
2. Quarantine Scope: Candidate inferences awaiting verification.
3. Long-Term Verified Knowledge Ledger: Strictly gated immutable facts.

STRICT INVARIANT:
No unverified AI output, unvetted inference, or raw OCR can enter the long-term
verified ledger. Any attempt to write unverified facts raises MemoryQuarantineViolationError.
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
import logging
import threading
from typing import Any, Dict, List, Optional, Set
import uuid
from pydantic import BaseModel, ConfigDict, Field

from packages.schemas.evidence import ReviewStatus

logger = logging.getLogger(__name__)


class MemoryScope(str, Enum):
    WORKING = "working"
    QUARANTINE = "quarantine"
    VERIFIED_LONG_TERM = "verified_long_term"


class MemoryQuarantineViolationError(Exception):
    """Raised when an operation attempts to write unverified content to long-term memory."""
    pass


class MemoryItem(BaseModel):
    """Individual tracked knowledge or working item in memory."""
    model_config = ConfigDict(extra="forbid")

    item_id: str = Field(default_factory=lambda: f"mem_{uuid.uuid4().hex[:10]}")
    scope: MemoryScope = Field(...)
    key: str = Field(..., min_length=1)
    content: Any = Field(...)
    source_evidence_ids: List[str] = Field(default_factory=list)
    review_status: ReviewStatus = Field(default=ReviewStatus.RAW)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    verified_at: Optional[datetime] = Field(default=None)
    metadata: Dict[str, Any] = Field(default_factory=dict)


class GroundedKnowledgeMemory:
    """Thread-safe epistemic memory system with strict quarantine gating."""

    def __init__(self):
        self._working_store: Dict[str, MemoryItem] = {}
        self._quarantine_store: Dict[str, MemoryItem] = {}
        self._verified_ledger: Dict[str, MemoryItem] = {}
        self._audit_log: List[Dict[str, Any]] = []
        self._lock = threading.RLock()

    def write_working_memory(
        self,
        key: str,
        content: Any,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> MemoryItem:
        """Write transient hypotheses or intermediate agent thoughts to working memory."""
        with self._lock:
            item = MemoryItem(
                scope=MemoryScope.WORKING,
                key=key,
                content=content,
                source_evidence_ids=[],
                review_status=ReviewStatus.RAW,
                metadata=metadata or {},
            )
            self._working_store[key] = item
            self._audit_log.append({
                "action": "write_working",
                "key": key,
                "item_id": item.item_id,
                "timestamp": item.created_at.isoformat(),
            })
            return item

    def quarantine_candidate(
        self,
        key: str,
        content: Any,
        source_evidence_ids: List[str],
        review_status: ReviewStatus = ReviewStatus.RAW,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> MemoryItem:
        """Place a candidate finding or synthesized claim into quarantine awaiting verification."""
        with self._lock:
            item = MemoryItem(
                scope=MemoryScope.QUARANTINE,
                key=key,
                content=content,
                source_evidence_ids=source_evidence_ids,
                review_status=review_status,
                metadata=metadata or {},
            )
            self._quarantine_store[key] = item
            self._audit_log.append({
                "action": "quarantine_candidate",
                "key": key,
                "item_id": item.item_id,
                "evidence_count": len(source_evidence_ids),
                "timestamp": item.created_at.isoformat(),
            })
            return item

    def promote_to_verified(
        self,
        key: str,
        review_status: ReviewStatus,
        verification_token: Optional[str] = None,
    ) -> MemoryItem:
        """Promote a quarantined item to long-term verified memory under strict write-gate.
        
        FAIL-CLOSED INVARIANT:
        ReviewStatus must be VERIFIED or PUBLISHED and must possess valid source evidence IDs.
        """
        with self._lock:
            if key not in self._quarantine_store:
                raise KeyError(f"No quarantined memory item found for key '{key}'.")

            candidate = self._quarantine_store[key]

            # Strict Write-Gate Check
            if review_status not in (ReviewStatus.VERIFIED, ReviewStatus.PUBLISHED):
                raise MemoryQuarantineViolationError(
                    f"Cannot promote item '{key}' to long-term memory with unverified status '{review_status.value}'. "
                    f"Only ReviewStatus.VERIFIED or ReviewStatus.PUBLISHED are permitted."
                )

            if not candidate.source_evidence_ids:
                raise MemoryQuarantineViolationError(
                    f"Cannot promote item '{key}' to long-term memory: missing backing evidence IDs."
                )

            # Move from quarantine to verified ledger
            del self._quarantine_store[key]

            now = datetime.now(timezone.utc)
            verified_item = candidate.model_copy(
                update={
                    "scope": MemoryScope.VERIFIED_LONG_TERM,
                    "review_status": review_status,
                    "verified_at": now,
                    "metadata": {
                        **candidate.metadata,
                        "verification_token": verification_token or f"tok_{uuid.uuid4().hex[:8]}",
                    },
                }
            )
            self._verified_ledger[key] = verified_item
            self._audit_log.append({
                "action": "promote_verified",
                "key": key,
                "item_id": verified_item.item_id,
                "status": review_status.value,
                "timestamp": now.isoformat(),
            })
            return verified_item

    def get(self, key: str, scope: Optional[MemoryScope] = None) -> Optional[MemoryItem]:
        """Retrieve memory item by key across specified or all scopes."""
        with self._lock:
            if scope == MemoryScope.VERIFIED_LONG_TERM:
                return self._verified_ledger.get(key)
            elif scope == MemoryScope.QUARANTINE:
                return self._quarantine_store.get(key)
            elif scope == MemoryScope.WORKING:
                return self._working_store.get(key)

            # Default search order: Verified -> Quarantine -> Working
            return (
                self._verified_ledger.get(key)
                or self._quarantine_store.get(key)
                or self._working_store.get(key)
            )

    def list_verified_facts(self) -> List[MemoryItem]:
        """Return all immutable long-term verified facts."""
        with self._lock:
            return list(self._verified_ledger.values())

    def clear_working_memory(self) -> int:
        """Clear transient working memory at the conclusion of a query session."""
        with self._lock:
            count = len(self._working_store)
            self._working_store.clear()
            return count

    def get_audit_log(self) -> List[Dict[str, Any]]:
        with self._lock:
            return list(self._audit_log)
