"""Unified Evidence Collector for Cross-Domain Intelligence (Phase 12C - Workstream A).

Enforces:
1. Domain registration validation against DomainRegistry.
2. Ingestion taxonomy: ORIGINAL, TRANSFORMED, DERIVED, INDEPENDENTLY_VERIFIED.
3. Cryptographic and structural deduplication without inflating evidential confidence.
4. Strict preservation of provenance, timestamps, review status, and uncertainty.
5. Invariant: Never silently elevate unverified evidence into verified evidence.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Dict, List, Optional, Set, Tuple

from packages.schemas.cross_domain import EvidenceForm
from packages.schemas.domain import DomainID, DomainRegistry, create_default_domain_registry
from packages.schemas.evidence import ReviewStatus
from packages.schemas.unified_evidence import UnifiedEvidenceRecord


class MalformedEvidenceError(ValueError):
    """Raised when an ingested evidence record fails schema, domain, or structural validation."""
    pass


class IngestedEvidenceItem:
    """Internal container tracking metadata, ingestion order, and deduplication frequency."""

    def __init__(
        self,
        record: UnifiedEvidenceRecord,
        evidence_form: EvidenceForm,
        ingested_order: int,
    ):
        self.record = record
        self.evidence_form = evidence_form
        self.ingested_order = ingested_order
        self.duplicate_count: int = 0
        self.content_fingerprint: str = self._compute_content_fingerprint(record)

    @staticmethod
    def _compute_content_fingerprint(rec: UnifiedEvidenceRecord) -> str:
        """Compute structural hash of key evidential payload to identify duplicate contents."""
        components = [
            str(rec.domain.value),
            str(rec.entity_type),
            str(rec.entity_id or ""),
            str(rec.lot_or_barcode or ""),
            str(rec.substance_id or ""),
            str(rec.raw_artifact_hash),
        ]
        if rec.observed_at:
            components.append(rec.observed_at.isoformat())
        for m in rec.measurements:
            components.append(f"{m.metric}:{m.value}:{m.unit}")
        return hashlib.sha256(":".join(components).encode("utf-8")).hexdigest()


class UnifiedEvidenceCollector:
    """Centralized multi-domain evidence ingestion and deduplication buffer."""

    def __init__(
        self,
        domain_registry: Optional[DomainRegistry] = None,
        strict_fail_closed: bool = True,
    ):
        self.domain_registry = domain_registry or create_default_domain_registry()
        self.strict_fail_closed = strict_fail_closed
        self._items: List[IngestedEvidenceItem] = []
        self._by_evidence_id: Dict[str, IngestedEvidenceItem] = {}
        self._fingerprints: Dict[str, IngestedEvidenceItem] = {}
        self._duplicate_record_count: int = 0

    def ingest(
        self,
        evidence: UnifiedEvidenceRecord,
        evidence_form: EvidenceForm = EvidenceForm.ORIGINAL,
    ) -> IngestedEvidenceItem:
        """Validate and ingest a single UnifiedEvidenceRecord."""
        # 1. Domain Registration & Schema Validation
        is_valid, issues = self.domain_registry.validate_evidence(evidence)
        if not is_valid:
            err_msg = f"Evidence '{evidence.evidence_id}' rejected by DomainRegistry: {'; '.join(issues)}"
            if self.strict_fail_closed:
                raise MalformedEvidenceError(err_msg)

        # 2. Invariant: Never elevate review status based on ingestion form
        # An evidence item can only be INDEPENDENTLY_VERIFIED if its record status is already VERIFIED
        actual_form = evidence_form
        if actual_form == EvidenceForm.INDEPENDENTLY_VERIFIED and evidence.review_status != ReviewStatus.VERIFIED:
            actual_form = EvidenceForm.TRANSFORMED

        # 3. Deduplication and Frequency Tracking
        fingerprint = IngestedEvidenceItem._compute_content_fingerprint(evidence)

        # Check existing by ID
        if evidence.evidence_id in self._by_evidence_id:
            existing = self._by_evidence_id[evidence.evidence_id]
            existing.duplicate_count += 1
            self._duplicate_record_count += 1
            return existing

        # Check existing by content fingerprint
        if fingerprint in self._fingerprints:
            existing = self._fingerprints[fingerprint]
            existing.duplicate_count += 1
            self._duplicate_record_count += 1
            return existing

        # New unique item
        item = IngestedEvidenceItem(
            record=evidence,
            evidence_form=actual_form,
            ingested_order=len(self._items),
        )
        self._items.append(item)
        self._by_evidence_id[evidence.evidence_id] = item
        self._fingerprints[fingerprint] = item
        return item

    def ingest_many(
        self,
        records: List[UnifiedEvidenceRecord],
        evidence_form: EvidenceForm = EvidenceForm.ORIGINAL,
    ) -> List[IngestedEvidenceItem]:
        """Ingest an iterable of records sequentially."""
        return [self.ingest(rec, evidence_form=evidence_form) for rec in records]

    def get_by_id(self, evidence_id: str) -> Optional[UnifiedEvidenceRecord]:
        """Look up unique record by evidence_id."""
        item = self._by_evidence_id.get(evidence_id)
        return item.record if item else None

    def get_by_domain(self, domain: DomainID | str) -> List[UnifiedEvidenceRecord]:
        """Filter unique records by domain."""
        dom = domain if isinstance(domain, DomainID) else DomainID(str(domain).lower())
        return [item.record for item in self._items if item.record.domain == dom]

    def get_by_entity(self, entity_type: str, entity_id: str) -> List[UnifiedEvidenceRecord]:
        """Filter unique records by entity_type and entity_id."""
        return [
            item.record
            for item in self._items
            if item.record.entity_type == entity_type and item.record.entity_id == entity_id
        ]

    def all_unique_records(self) -> List[UnifiedEvidenceRecord]:
        """Return list of deduplicated unique evidence records."""
        return [item.record for item in self._items]

    def unique_publishers(self) -> Set[str]:
        """Return set of distinct publishers among unique ingested evidence."""
        return {item.record.publisher for item in self._items if item.record.publisher}

    @property
    def total_unique_count(self) -> int:
        return len(self._items)

    @property
    def duplicate_count(self) -> int:
        return self._duplicate_record_count

    @property
    def total_ingestion_attempts(self) -> int:
        return len(self._items) + self._duplicate_record_count
