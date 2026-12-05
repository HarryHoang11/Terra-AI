"""Cross-Domain Multi-Evidence Reasoning Schemas for Terra AI (Phase 12C).

Defines structured data contracts for:
1. Evidence collection envelopes and provenance form classifications.
2. Typed cross-domain relationships between Product, Health, Environment, and Substance.
3. Conflict classification and preservation envelopes.
4. Multi-factor uncertainty assessments.
5. End-to-end CrossDomainAssessment outcome containers.

Enforces extra="forbid" and fail-closed validation invariants across all models.
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Literal, Optional, Tuple
from pydantic import BaseModel, ConfigDict, Field

from packages.schemas.domain import DomainID
from packages.schemas.evidence import ReviewStatus
from packages.schemas.unified_evidence import UnifiedEvidenceRecord


class EvidenceForm(str, Enum):
    """Classification of how the evidence was produced or acquired."""
    ORIGINAL = "original"
    TRANSFORMED = "transformed"
    DERIVED = "derived"
    INDEPENDENTLY_VERIFIED = "independently_verified"


class RelationshipType(str, Enum):
    """Typed scientific and structural relationships between evidence units."""
    SAME_ENTITY = "same_entity"
    CONTAINS = "contains"
    ASSOCIATED_WITH = "associated_with"
    MEASURED_AT = "measured_at"
    OBSERVED_DURING = "observed_during"
    DERIVED_FROM = "derived_from"
    SUPPORTS = "supports"
    CONTRADICTS = "contradicts"
    RELEVANT_TO = "relevant_to"
    UNKNOWN = "unknown"


class ConflictType(str, Enum):
    """Taxonomy of evidence discordance and observational conflicts."""
    DIRECT_CONTRADICTION = "direct_contradiction"
    TEMPORAL_DIFFERENCE = "temporal_difference"
    SOURCE_DISAGREEMENT = "source_disagreement"
    UNIT_MISMATCH = "unit_mismatch"
    ENTITY_MISMATCH = "entity_mismatch"
    INSUFFICIENT_CONTEXT = "insufficient_context"


class UncertaintyCategory(str, Enum):
    """Categorical classification of overall evidential certainty."""
    HIGH_SUPPORT = "high_support"
    PARTIAL_SUPPORT = "partial_support"
    CONFLICTED = "conflicted"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"
    OUTDATED_EVIDENCE = "outdated_evidence"


class AssessmentStatus(str, Enum):
    """Lifecycle and safety status of cross-domain assessment."""
    VALIDATED = "validated"
    CONFLICTED = "conflicted"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"
    REJECTED_PRIVACY = "rejected_privacy"
    REJECTED_SAFETY = "rejected_safety"


class EvidenceRelationship(BaseModel):
    """Explicit, verifiable connection between two evidence records across domains."""
    model_config = ConfigDict(extra="forbid")

    relationship_id: str = Field(..., description="Unique deterministic identifier for this relationship.")
    source_evidence_id: str = Field(..., description="ID of origin evidence record.")
    target_evidence_id: str = Field(..., description="ID of destination evidence record.")
    relationship_type: RelationshipType = Field(..., description="Type of semantic or scientific linkage.")
    domain_pair: Tuple[DomainID, DomainID] = Field(..., description="(source_domain, target_domain) tuple.")
    supporting_sources: List[str] = Field(
        default_factory=list,
        description="List of publisher or source identifiers establishing this link.",
    )
    verification_status: ReviewStatus = Field(
        default=ReviewStatus.RAW,
        description="Review lifecycle tier of this relationship.",
    )
    explanation: str = Field(..., min_length=1, description="Factual justification for this relationship.")
    limitations: List[str] = Field(default_factory=list, description="Known constraints or qualifying remarks.")
    is_inferred: bool = Field(
        default=False,
        description="True if derived through heuristic or model inference; False if directly stated in evidence.",
    )
    confidence_score: float = Field(
        default=1.0,
        ge=0.0,
        le=1.0,
        description="Uncalibrated matching or extraction confidence.",
    )


class EvidenceConflict(BaseModel):
    """Preserved factual or temporal disagreement between evidence records."""
    model_config = ConfigDict(extra="forbid")

    conflict_id: str = Field(..., description="Unique conflict identifier.")
    conflict_type: ConflictType = Field(..., description="Classification of the discrepancy.")
    evidence_id_a: str = Field(..., description="First evidence ID involved in conflict.")
    evidence_id_b: str = Field(..., description="Second evidence ID involved in conflict.")
    attribute_or_metric: str = Field(..., description="Field, entity property, or reading where values diverge.")
    value_a: Any = Field(..., description="Observed value from first source.")
    value_b: Any = Field(..., description="Observed value from second source.")
    explanation: str = Field(..., min_length=1, description="Analytical explanation of divergence.")
    resolution_status: str = Field(
        default="unresolved",
        description="Status of resolution: 'unresolved' (preserved), 'superseded', or 'contextualized'.",
    )


class UncertaintyEvaluation(BaseModel):
    """Deterministic, transparent breakdown of evidential uncertainty."""
    model_config = ConfigDict(extra="forbid")

    category: UncertaintyCategory = Field(..., description="Aggregated uncertainty category.")
    evidence_freshness_status: str = Field(..., description="Assessment of temporal freshness vs policy.")
    spatial_compatibility_status: str = Field(..., description="Assessment of geographic precision and proximity.")
    temporal_compatibility_status: str = Field(..., description="Assessment of observation time windows.")
    source_independence_ratio: float = Field(
        ...,
        ge=0.0,
        le=1.0,
        description="Ratio of distinct publishers to total evidence records.",
    )
    duplicate_evidence_count: int = Field(
        default=0,
        ge=0,
        description="Number of redundant or duplicated records detected.",
    )
    missing_critical_fields: List[str] = Field(
        default_factory=list,
        description="Names of required domain fields that were absent.",
    )
    explanation: str = Field(..., min_length=1, description="Reasoning narrative explaining uncertainty rating.")


class SupportedClaim(BaseModel):
    """Specific assertion with direct provenance links to supporting evidence."""
    model_config = ConfigDict(extra="forbid")

    claim_id: str = Field(..., description="Unique claim identifier.")
    claim_text: str = Field(..., min_length=1, description="Verifiable factual statement.")
    evidence_ids: List[str] = Field(
        ...,
        min_length=1,
        description="Evidence IDs directly supporting this claim.",
    )
    domains: List[DomainID] = Field(
        ...,
        min_length=1,
        description="Domains contributing evidence to this claim.",
    )
    is_inferred: bool = Field(
        default=False,
        description="True if inferred rather than directly quoted from an official source.",
    )


class ContradictedClaim(BaseModel):
    """Statement identified as refuted or contested by available evidence."""
    model_config = ConfigDict(extra="forbid")

    claim_id: str = Field(..., description="Unique claim identifier.")
    claim_text: str = Field(..., min_length=1, description="Contradicted statement.")
    conflicting_evidence_pairs: List[Tuple[str, str]] = Field(
        ...,
        min_length=1,
        description="Pairs of [evidence_a, evidence_b] illustrating contradiction.",
    )
    conflict_type: ConflictType = Field(..., description="Taxonomy code for conflict.")
    explanation: str = Field(..., min_length=1, description="Detailed explanation of the contradiction.")


class CrossDomainAssessment(BaseModel):
    """Top-level structured synthesis generated by the Cross-Domain Reasoning Engine."""
    model_config = ConfigDict(extra="forbid")

    assessment_id: str = Field(..., description="Unique deterministic assessment identifier.")
    query_id: str = Field(..., description="Originating user query or task correlation ID.")
    domains_involved: List[DomainID] = Field(
        default_factory=list,
        description="All domains evaluated during this reasoning session.",
    )
    evidence_ids: List[str] = Field(
        default_factory=list,
        description="All evidence record IDs referenced in this assessment.",
    )
    relationships: List[EvidenceRelationship] = Field(
        default_factory=list,
        description="Discovered and validated cross-domain linkages.",
    )
    supported_claims: List[SupportedClaim] = Field(
        default_factory=list,
        description="Claims grounded by sufficient verifiable evidence.",
    )
    contradicted_claims: List[ContradictedClaim] = Field(
        default_factory=list,
        description="Claims disputed or directly contradicted by evidence.",
    )
    unresolved_questions: List[str] = Field(
        default_factory=list,
        description="Questions left unanswered due to data gaps or conflicts.",
    )
    uncertainty: UncertaintyEvaluation = Field(
        ...,
        description="Rigorous multi-factor uncertainty evaluation.",
    )
    conflicts: List[EvidenceConflict] = Field(
        default_factory=list,
        description="Preserved conflicting observations without arbitrary reconciliation.",
    )
    limitations: List[str] = Field(
        default_factory=list,
        description="Known scientific, measurement, or sensor limits.",
    )
    disclaimer: str = Field(
        ...,
        description="Mandatory medical and environmental informational disclaimer.",
    )
    assessment_status: AssessmentStatus = Field(
        ...,
        description="Overall publication readiness verdict.",
    )
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="Timestamp of assessment generation in UTC.",
    )
