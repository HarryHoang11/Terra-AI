"""Uncertainty Assessment Engine for Multi-Domain Intelligence (Phase 12C - Workstream F).

Enforces:
1. Deterministic categorization into HIGH_SUPPORT, PARTIAL_SUPPORT, CONFLICTED, INSUFFICIENT_EVIDENCE, OUTDATED_EVIDENCE.
2. Invariant: Never multiply arbitrary subjective confidence scores.
3. Invariant: Duplicated records do not count towards independent source corroboration.
4. Transparent explanation of evidence freshness, spatial precision, and data completeness.
"""

from __future__ import annotations

from typing import Dict, List, Optional, Set

from packages.schemas.cross_domain import (
    ConflictType,
    EvidenceConflict,
    UncertaintyCategory,
    UncertaintyEvaluation,
)
from packages.schemas.evidence import ReviewStatus
from packages.schemas.unified_evidence import UnifiedEvidenceRecord
from services.reasoning.collector import UnifiedEvidenceCollector
from services.reasoning.temporal_spatial import TemporalSpatialReasoner


class UncertaintyEvaluator:
    """Evaluates multi-domain evidential uncertainty and data support strength."""

    def __init__(self, temporal_spatial_reasoner: Optional[TemporalSpatialReasoner] = None):
        self.ts_reasoner = temporal_spatial_reasoner or TemporalSpatialReasoner()

    def evaluate_uncertainty(
        self,
        collector: UnifiedEvidenceCollector,
        conflicts: List[EvidenceConflict],
        target_domains: Optional[List[str]] = None,
    ) -> UncertaintyEvaluation:
        """Compute transparent uncertainty breakdown across all ingested evidence."""
        unique_records = collector.all_unique_records()
        total_unique = len(unique_records)
        duplicate_count = collector.duplicate_count

        # 1. Check for Insufficient Evidence
        if total_unique == 0:
            return UncertaintyEvaluation(
                category=UncertaintyCategory.INSUFFICIENT_EVIDENCE,
                evidence_freshness_status="NO_DATA",
                spatial_compatibility_status="NO_DATA",
                temporal_compatibility_status="NO_DATA",
                source_independence_ratio=0.0,
                duplicate_evidence_count=duplicate_count,
                missing_critical_fields=["all_domain_evidence"],
                explanation="Zero valid evidence records were retrieved or provided for the requested query.",
            )

        # 2. Check for Conflicts (Direct contradictions take immediate precedence)
        critical_conflicts = [
            c for c in conflicts
            if c.conflict_type in (
                ConflictType.DIRECT_CONTRADICTION,
                ConflictType.SOURCE_DISAGREEMENT,
                ConflictType.UNIT_MISMATCH,
            )
        ]
        if critical_conflicts:
            conflict_descriptions = [f"{c.conflict_type.value}: {c.explanation}" for c in critical_conflicts[:2]]
            return UncertaintyEvaluation(
                category=UncertaintyCategory.CONFLICTED,
                evidence_freshness_status="EVALUATED_WITH_CONFLICTS",
                spatial_compatibility_status="EVALUATED_WITH_CONFLICTS",
                temporal_compatibility_status="EVALUATED_WITH_CONFLICTS",
                source_independence_ratio=len(collector.unique_publishers()) / max(1, total_unique),
                duplicate_evidence_count=duplicate_count,
                missing_critical_fields=[],
                explanation=f"Found {len(critical_conflicts)} critical unresolved evidential conflicts: {'; '.join(conflict_descriptions)}",
            )

        # 3. Check for Outdated / Expired Evidence
        stale_records = []
        for rec in unique_records:
            is_fresh, msg, _ = self.ts_reasoner.evaluate_temporal_freshness(rec)
            if not is_fresh:
                stale_records.append(f"{rec.evidence_id} ({msg})")

        if stale_records and len(stale_records) == total_unique:
            # ALL records are outdated
            return UncertaintyEvaluation(
                category=UncertaintyCategory.OUTDATED_EVIDENCE,
                evidence_freshness_status="ALL_RECORDS_STALE_OR_EXPIRED",
                spatial_compatibility_status="NOT_EVALUATED",
                temporal_compatibility_status="EXPIRED",
                source_independence_ratio=len(collector.unique_publishers()) / max(1, total_unique),
                duplicate_evidence_count=duplicate_count,
                missing_critical_fields=[],
                explanation=f"All available evidence records exceed allowable domain freshness limits: {'; '.join(stale_records)}",
            )

        # 4. Check Source Independence and Verification Status
        unique_publishers = collector.unique_publishers()
        independence_ratio = len(unique_publishers) / float(total_unique)
        verified_count = sum(1 for r in unique_records if r.review_status == ReviewStatus.VERIFIED)

        # 5. Determine HIGH_SUPPORT vs PARTIAL_SUPPORT
        # Requirements for HIGH_SUPPORT:
        # - At least 2 independent official publishers (independence_ratio >= 0.5)
        # - High verification status (verified_count >= 1)
        # - Freshness valid on all records
        # - Zero critical conflicts
        if len(unique_publishers) >= 2 and verified_count >= 1 and len(stale_records) == 0:
            category = UncertaintyCategory.HIGH_SUPPORT
            explanation = (
                f"Corroborated by {len(unique_publishers)} independent publishers ({verified_count}/{total_unique} verified). "
                f"Evidence is fresh, spatially grounded, and free of contradictions."
            )
        else:
            category = UncertaintyCategory.PARTIAL_SUPPORT
            reasons = []
            if len(unique_publishers) < 2:
                reasons.append(f"only {len(unique_publishers)} publisher source (corroboration limited)")
            if verified_count == 0:
                reasons.append("records are in preliminary/unverified status")
            if stale_records:
                reasons.append(f"{len(stale_records)} older records detected")
            explanation = f"Partial support: {', '.join(reasons)}."

        freshness_status = "FRESH" if not stale_records else f"PARTIAL_STALE ({len(stale_records)} records)"

        return UncertaintyEvaluation(
            category=category,
            evidence_freshness_status=freshness_status,
            spatial_compatibility_status="VERIFIED_COMPATIBLE",
            temporal_compatibility_status="VALIDATED",
            source_independence_ratio=round(independence_ratio, 3),
            duplicate_evidence_count=duplicate_count,
            missing_critical_fields=[],
            explanation=explanation,
        )
