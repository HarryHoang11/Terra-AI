"""Cross-Domain Multi-Evidence Reasoning Service Package for Terra AI."""

from services.reasoning.collector import (
    MalformedEvidenceError,
    IngestedEvidenceItem,
    UnifiedEvidenceCollector,
)
from services.reasoning.matcher import (
    MatchOutcome,
    DeterministicMatcher,
    normalize_cas_number,
    normalize_ins_number,
    haversine_distance_km,
)
from services.reasoning.temporal_spatial import (
    TemporalSpatialReasoner,
    parse_freshness_policy,
)
from services.reasoning.conflict_detector import ConflictDetector
from services.reasoning.uncertainty import UncertaintyEvaluator
from services.reasoning.engine import CrossDomainReasoningEngine

__all__ = [
    "MalformedEvidenceError",
    "IngestedEvidenceItem",
    "UnifiedEvidenceCollector",
    "MatchOutcome",
    "DeterministicMatcher",
    "normalize_cas_number",
    "normalize_ins_number",
    "haversine_distance_km",
    "TemporalSpatialReasoner",
    "parse_freshness_policy",
    "ConflictDetector",
    "UncertaintyEvaluator",
    "CrossDomainReasoningEngine",
]
