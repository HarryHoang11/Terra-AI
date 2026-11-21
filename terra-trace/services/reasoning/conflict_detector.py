"""Evidence Conflict Detector for Cross-Domain Intelligence (Phase 12C - Workstream E).

Enforces:
1. Detection and classification of factual, measurement, temporal, and unit discordances.
2. Invariant: Never silently overwrite or artificially resolve conflicts.
3. Preserves contradictory observations in structured EvidenceConflict envelopes.
"""

from __future__ import annotations

import hashlib
from typing import Any, Dict, List, Optional, Tuple

from packages.schemas.cross_domain import ConflictType, EvidenceConflict
from packages.schemas.unified_evidence import UnifiedEvidenceRecord
from services.reasoning.matcher import DeterministicMatcher


class ConflictDetector:
    """Discovers and classifies evidential conflicts across and within domains."""

    def __init__(self):
        self.matcher = DeterministicMatcher()

    def detect_conflicts(
        self,
        records: List[UnifiedEvidenceRecord],
    ) -> List[EvidenceConflict]:
        """Exhaustively inspect pairs of evidence for discrepancies and contradictions."""
        conflicts: List[EvidenceConflict] = []
        n = len(records)

        for i in range(n):
            for j in range(i + 1, n):
                rec_a = records[i]
                rec_b = records[j]

                detected = self._compare_record_pair(rec_a, rec_b)
                conflicts.extend(detected)

        return conflicts

    def _compare_record_pair(
        self,
        rec_a: UnifiedEvidenceRecord,
        rec_b: UnifiedEvidenceRecord,
    ) -> List[EvidenceConflict]:
        """Compare two specific records for contradictions."""
        pair_conflicts: List[EvidenceConflict] = []

        # 1. Product Recall / Safety Disagreement
        if rec_a.domain == rec_b.domain:
            id_match = self.matcher.match_entity_identifiers(rec_a, rec_b)
            if id_match.is_matched:
                # Same product / entity: check for conflicting recall status or claims
                status_a = rec_a.extracted_fields.get("recall_status") or rec_a.extracted_fields.get("status")
                status_b = rec_b.extracted_fields.get("recall_status") or rec_b.extracted_fields.get("status")
                if status_a and status_b and str(status_a).lower() != str(status_b).lower():
                    pair_conflicts.append(
                        self._create_conflict(
                            conflict_type=ConflictType.SOURCE_DISAGREEMENT,
                            rec_a=rec_a,
                            rec_b=rec_b,
                            attribute="recall_status",
                            val_a=status_a,
                            val_b=status_b,
                            explanation=f"Publisher '{rec_a.publisher}' reports status '{status_a}' while "
                                        f"'{rec_b.publisher}' reports status '{status_b}' for entity '{rec_a.entity_id or rec_a.lot_or_barcode}'.",
                        )
                    )

                # Check declared allergen conflict
                allergen_a = rec_a.extracted_fields.get("declared_allergens")
                allergen_b = rec_b.extracted_fields.get("declared_allergens")
                if allergen_a and allergen_b and isinstance(allergen_a, list) and isinstance(allergen_b, list):
                    set_a = set(str(x).lower() for x in allergen_a)
                    set_b = set(str(x).lower() for x in allergen_b)
                    if set_a != set_b and not set_a.issubset(set_b) and not set_b.issubset(set_a):
                        pair_conflicts.append(
                            self._create_conflict(
                                conflict_type=ConflictType.DIRECT_CONTRADICTION,
                                rec_a=rec_a,
                                rec_b=rec_b,
                                attribute="declared_allergens",
                                val_a=sorted(list(set_a)),
                                val_b=sorted(list(set_b)),
                                explanation=f"Conflicting declared allergens reported by '{rec_a.publisher}' vs '{rec_b.publisher}'.",
                            )
                        )

        # 2. Quantitative Measurement Discrepancies
        for m_a in rec_a.measurements:
            for m_b in rec_b.measurements:
                if m_a.metric.lower() == m_b.metric.lower():
                    # Same metric: check unit compatibility
                    is_compat, factor = self.matcher.check_unit_compatibility(m_a.unit, m_b.unit)
                    if not is_compat:
                        pair_conflicts.append(
                            self._create_conflict(
                                conflict_type=ConflictType.UNIT_MISMATCH,
                                rec_a=rec_a,
                                rec_b=rec_b,
                                attribute=f"measurement:{m_a.metric}:unit",
                                val_a=m_a.unit,
                                val_b=m_b.unit,
                                explanation=f"Metric '{m_a.metric}' reported in mutually incompatible unit dimensions: "
                                            f"'{m_a.unit}' vs '{m_b.unit}'.",
                            )
                        )
                    else:
                        # Convert value_a into unit_b standard representation
                        val_a_converted = m_a.value * factor if factor else m_a.value
                        val_b = m_b.value

                        # If both observations are concurrent but values diverge by > 100% (2x)
                        if rec_a.observed_at and rec_b.observed_at:
                            time_match = self.matcher.match_temporal_window(
                                rec_a.observed_at, rec_b.observed_at, max_window_hours=6.0
                            )
                            if time_match.is_matched:
                                # Concurrent window
                                ratio = max(val_a_converted, val_b) / max(min(val_a_converted, val_b), 1e-9)
                                if ratio > 2.5 and abs(val_a_converted - val_b) > 5.0:
                                    pair_conflicts.append(
                                        self._create_conflict(
                                            conflict_type=ConflictType.DIRECT_CONTRADICTION,
                                            rec_a=rec_a,
                                            rec_b=rec_b,
                                            attribute=f"measurement:{m_a.metric}:value",
                                            val_a=f"{m_a.value} {m_a.unit}",
                                            val_b=f"{m_b.value} {m_b.unit}",
                                            explanation=f"Concurrent observations for metric '{m_a.metric}' diverge significantly: "
                                                        f"{m_a.value} {m_a.unit} vs {m_b.value} {m_b.unit} (divergence ratio: {ratio:.1f}x).",
                                        )
                                    )
                            else:
                                # Significant temporal gap explains difference
                                if abs(val_a_converted - val_b) > 10.0:
                                    pair_conflicts.append(
                                        self._create_conflict(
                                            conflict_type=ConflictType.TEMPORAL_DIFFERENCE,
                                            rec_a=rec_a,
                                            rec_b=rec_b,
                                            attribute=f"measurement:{m_a.metric}:temporal_drift",
                                            val_a=f"{m_a.value} {m_a.unit} @ {rec_a.observed_at.isoformat()}",
                                            val_b=f"{m_b.value} {m_b.unit} @ {rec_b.observed_at.isoformat()}",
                                            explanation=f"Readings for '{m_a.metric}' differ due to temporal gap between observation dates.",
                                        )
                                    )

        return pair_conflicts

    @staticmethod
    def _create_conflict(
        conflict_type: ConflictType,
        rec_a: UnifiedEvidenceRecord,
        rec_b: UnifiedEvidenceRecord,
        attribute: str,
        val_a: Any,
        val_b: Any,
        explanation: str,
    ) -> EvidenceConflict:
        raw_id_str = f"{rec_a.evidence_id}:{rec_b.evidence_id}:{attribute}:{conflict_type.value}"
        conf_id = "conf-" + hashlib.sha256(raw_id_str.encode("utf-8")).hexdigest()[:12]
        return EvidenceConflict(
            conflict_id=conf_id,
            conflict_type=conflict_type,
            evidence_id_a=rec_a.evidence_id,
            evidence_id_b=rec_b.evidence_id,
            attribute_or_metric=attribute,
            value_a=val_a,
            value_b=val_b,
            explanation=explanation,
            resolution_status="unresolved",
        )
