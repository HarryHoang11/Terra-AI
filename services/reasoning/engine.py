"""Master Cross-Domain Multi-Evidence Reasoning Engine for Terra AI (Phase 12C).

Coordinates:
1. UnifiedEvidenceCollector: Ingestion, domain validation, and deduplication.
2. DeterministicMatcher: Precise identifier, geospatial, and temporal matching.
3. ConflictDetector: Explicit discovery and preservation of factual and temporal disagreements.
4. UncertaintyEvaluator: Multi-factor uncertainty assessment and categorization.
5. CrossDomainAccessGuard: Multi-tenant user isolation for restricted health data.
6. AIMedicalDisclaimerEnforcer: Clinical boundary enforcement and medical disclaimer injection.

Generates structured, verifiable CrossDomainAssessment outputs without ungrounded causal claims.
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
from typing import Any, Dict, List, Optional, Set, Tuple

from packages.schemas.cross_domain import (
    AssessmentStatus,
    ConflictType,
    ContradictedClaim,
    CrossDomainAssessment,
    EvidenceConflict,
    EvidenceRelationship,
    RelationshipType,
    SupportedClaim,
    UncertaintyCategory,
    UncertaintyEvaluation,
)
from packages.schemas.domain import DataSensitivityLevel, DomainID, DomainRegistry, create_default_domain_registry
from packages.schemas.evidence import ReviewStatus
from packages.schemas.unified_evidence import UnifiedEvidenceRecord
from packages.security.health_privacy import (
    AIMedicalDisclaimerEnforcer,
    CrossDomainAccessGuard,
    MANDATORY_MEDICAL_DISCLAIMER,
    MedicalSafetyViolationError,
    UnauthorizedHealthDataAccessError,
)
from services.reasoning.collector import UnifiedEvidenceCollector
from services.reasoning.conflict_detector import ConflictDetector
from services.reasoning.matcher import DeterministicMatcher
from services.reasoning.temporal_spatial import TemporalSpatialReasoner
from services.reasoning.uncertainty import UncertaintyEvaluator


class CrossDomainReasoningEngine:
    """Master engine orchestrating cross-domain correlation, conflict analysis, and grounded assessment."""

    def __init__(
        self,
        domain_registry: Optional[DomainRegistry] = None,
        temporal_spatial_reasoner: Optional[TemporalSpatialReasoner] = None,
        conflict_detector: Optional[ConflictDetector] = None,
        uncertainty_evaluator: Optional[UncertaintyEvaluator] = None,
    ):
        self.domain_registry = domain_registry or create_default_domain_registry()
        self.ts_reasoner = temporal_spatial_reasoner or TemporalSpatialReasoner(domain_registry=self.domain_registry)
        self.conflict_detector = conflict_detector or ConflictDetector()
        self.uncertainty_evaluator = uncertainty_evaluator or UncertaintyEvaluator(temporal_spatial_reasoner=self.ts_reasoner)
        self.matcher = DeterministicMatcher()

    def assess(
        self,
        query_id: str,
        target_domains: List[DomainID | str],
        evidence_records: List[UnifiedEvidenceRecord],
        requester_user_id: Optional[str] = None,
        requester_role: str = "user",
        candidate_claims: Optional[List[str]] = None,
    ) -> CrossDomainAssessment:
        """Execute end-to-end multi-domain reasoning and return a structured CrossDomainAssessment."""
        now = datetime.now(timezone.utc)
        normalized_domains: List[DomainID] = []
        for d in target_domains:
            try:
                dom = d if isinstance(d, DomainID) else DomainID(str(d).lower())
                if not self.domain_registry.has_domain(dom):
                    raise ValueError(f"Domain '{dom.value}' is not registered.")
                normalized_domains.append(dom)
            except (ValueError, KeyError) as err:
                return CrossDomainAssessment(
                    assessment_id=f"assess-domain-err-{query_id}",
                    query_id=query_id,
                    domains_involved=[],
                    evidence_ids=[r.evidence_id for r in evidence_records],
                    relationships=[],
                    supported_claims=[],
                    contradicted_claims=[],
                    unresolved_questions=[f"Target domain '{d}' is invalid or unregistered."],
                    uncertainty=UncertaintyEvaluation(
                        category=UncertaintyCategory.INSUFFICIENT_EVIDENCE,
                        evidence_freshness_status="INVALID_DOMAIN",
                        spatial_compatibility_status="NOT_EVALUATED",
                        temporal_compatibility_status="NOT_EVALUATED",
                        source_independence_ratio=0.0,
                        duplicate_evidence_count=0,
                        missing_critical_fields=[f"domain:{d}"],
                        explanation=f"Target domain '{d}' is not registered in DomainRegistry: {err}",
                    ),
                    conflicts=[],
                    limitations=[f"Unregistered domain '{d}' rejected fail-closed."],
                    disclaimer=MANDATORY_MEDICAL_DISCLAIMER,
                    assessment_status=AssessmentStatus.INSUFFICIENT_EVIDENCE,
                    created_at=now,
                )

        # ====================================================================
        # Step 1: Security & Multi-Tenant Privacy Enforcement (Fail-Closed)
        # ====================================================================
        for rec in evidence_records:
            try:
                CrossDomainAccessGuard.check_access(
                    evidence=rec,
                    requester_user_id=requester_user_id,
                    requester_role=requester_role,
                )
            except UnauthorizedHealthDataAccessError as priv_err:
                # Immediate fail-closed assessment
                return CrossDomainAssessment(
                    assessment_id=f"assess-priv-reject-{query_id}",
                    query_id=query_id,
                    domains_involved=normalized_domains,
                    evidence_ids=[rec.evidence_id],
                    relationships=[],
                    supported_claims=[],
                    contradicted_claims=[],
                    unresolved_questions=["Unauthorized access attempt to restricted health data."],
                    uncertainty=UncertaintyEvaluation(
                        category=UncertaintyCategory.INSUFFICIENT_EVIDENCE,
                        evidence_freshness_status="REJECTED_PRIVACY",
                        spatial_compatibility_status="NOT_EVALUATED",
                        temporal_compatibility_status="NOT_EVALUATED",
                        source_independence_ratio=0.0,
                        duplicate_evidence_count=0,
                        missing_critical_fields=["user_authorization"],
                        explanation=str(priv_err),
                    ),
                    conflicts=[],
                    limitations=["Access blocked by CrossDomainAccessGuard."],
                    disclaimer=MANDATORY_MEDICAL_DISCLAIMER,
                    assessment_status=AssessmentStatus.REJECTED_PRIVACY,
                    created_at=now,
                )

        # ====================================================================
        # Step 2: Evidence Collection and Deduplication
        # ====================================================================
        collector = UnifiedEvidenceCollector(domain_registry=self.domain_registry)
        for rec in evidence_records:
            collector.ingest(rec)

        unique_records = collector.all_unique_records()

        # Handle zero evidence case
        if not unique_records:
            return CrossDomainAssessment(
                assessment_id=f"assess-empty-{query_id}",
                query_id=query_id,
                domains_involved=normalized_domains,
                evidence_ids=[],
                relationships=[],
                supported_claims=[],
                contradicted_claims=[],
                unresolved_questions=["No valid evidence available for evaluation."],
                uncertainty=UncertaintyEvaluation(
                    category=UncertaintyCategory.INSUFFICIENT_EVIDENCE,
                    evidence_freshness_status="NO_DATA",
                    spatial_compatibility_status="NO_DATA",
                    temporal_compatibility_status="NO_DATA",
                    source_independence_ratio=0.0,
                    duplicate_evidence_count=0,
                    missing_critical_fields=["evidence_records"],
                    explanation="No evidence records available to perform cross-domain correlation.",
                ),
                conflicts=[],
                limitations=["Zero input evidence."],
                disclaimer=MANDATORY_MEDICAL_DISCLAIMER,
                assessment_status=AssessmentStatus.INSUFFICIENT_EVIDENCE,
                created_at=now,
            )

        # ====================================================================
        # Step 3: Conflict Detection & Preservation
        # ====================================================================
        conflicts = self.conflict_detector.detect_conflicts(unique_records)

        # ====================================================================
        # Step 4: Uncertainty Evaluation
        # ====================================================================
        uncertainty = self.uncertainty_evaluator.evaluate_uncertainty(
            collector=collector,
            conflicts=conflicts,
            target_domains=[d.value for d in normalized_domains],
        )

        # ====================================================================
        # Step 5: Relationship Discovery & Linkage
        # ====================================================================
        relationships = self._discover_relationships(unique_records)

        # ====================================================================
        # Step 6: Grounded Claims Formulation
        # ====================================================================
        supported_claims: List[SupportedClaim] = []
        contradicted_claims: List[ContradictedClaim] = []
        unresolved_questions: List[str] = []

        if uncertainty.category == UncertaintyCategory.INSUFFICIENT_EVIDENCE:
            unresolved_questions.append("Additional evidence required to substantiate cross-domain conclusions.")
        else:
            # Generate supported claims from verified relationships and evidence
            for rel in relationships:
                claim_text = (
                    f"Evidence {rel.source_evidence_id} is linked to {rel.target_evidence_id} "
                    f"via relationship '{rel.relationship_type.value}': {rel.explanation}"
                )
                supported_claims.append(
                    SupportedClaim(
                        claim_id=f"claim-rel-{rel.relationship_id}",
                        claim_text=claim_text,
                        evidence_ids=[rel.source_evidence_id, rel.target_evidence_id],
                        domains=list(rel.domain_pair),
                        is_inferred=rel.is_inferred,
                    )
                )

            # Generate individual grounded factual claims for records
            for rec in unique_records:
                if rec.measurements:
                    for m in rec.measurements:
                        metric_claim = f"Observed {m.metric} = {m.value} {m.unit} reported by {rec.publisher}."
                        supported_claims.append(
                            SupportedClaim(
                                claim_id=f"claim-m-{rec.evidence_id}-{m.metric}",
                                claim_text=metric_claim,
                                evidence_ids=[rec.evidence_id],
                                domains=[rec.domain],
                                is_inferred=False,
                            )
                        )

            # Generate contradicted claims from preserved conflicts
            for conf in conflicts:
                contradicted_claims.append(
                    ContradictedClaim(
                        claim_id=f"contra-{conf.conflict_id}",
                        claim_text=f"Discrepancy in '{conf.attribute_or_metric}': {conf.explanation}",
                        conflicting_evidence_pairs=[(conf.evidence_id_a, conf.evidence_id_b)],
                        conflict_type=conf.conflict_type,
                        explanation=conf.explanation,
                    )
                )
                unresolved_questions.append(
                    f"Conflict unresolved: '{conf.attribute_or_metric}' differs between {conf.evidence_id_a} and {conf.evidence_id_b}."
                )

        # ====================================================================
        # Step 7: Clinical Safety & Disclaimer Guardrails
        # ====================================================================
        # Verify candidate claims or generated claims do not violate medical safety
        all_claim_texts = [c.claim_text for c in supported_claims] + (candidate_claims or [])
        combined_text = " ".join(all_claim_texts)
        safety_violations = AIMedicalDisclaimerEnforcer.check_safety_violations(combined_text)

        if safety_violations:
            return CrossDomainAssessment(
                assessment_id=f"assess-safety-reject-{query_id}",
                query_id=query_id,
                domains_involved=normalized_domains,
                evidence_ids=[r.evidence_id for r in unique_records],
                relationships=[],
                supported_claims=[],
                contradicted_claims=[],
                unresolved_questions=[f"Violations detected: {safety_violations}"],
                uncertainty=UncertaintyEvaluation(
                    category=UncertaintyCategory.INSUFFICIENT_EVIDENCE,
                    evidence_freshness_status="REJECTED_SAFETY",
                    spatial_compatibility_status="NOT_EVALUATED",
                    temporal_compatibility_status="NOT_EVALUATED",
                    source_independence_ratio=0.0,
                    duplicate_evidence_count=0,
                    missing_critical_fields=["clinical_safety_compliance"],
                    explanation=f"Claims violate clinical safety boundaries: {safety_violations}",
                ),
                conflicts=conflicts,
                limitations=["Claims contained prohibited diagnosis, prescription, or ungrounded guarantees."],
                disclaimer=MANDATORY_MEDICAL_DISCLAIMER,
                assessment_status=AssessmentStatus.REJECTED_SAFETY,
                created_at=now,
            )

        # ====================================================================
        # Step 8: Final Assessment Status Determination
        # ====================================================================
        if conflicts:
            final_status = AssessmentStatus.CONFLICTED
        elif uncertainty.category in (UncertaintyCategory.HIGH_SUPPORT, UncertaintyCategory.PARTIAL_SUPPORT):
            final_status = AssessmentStatus.VALIDATED
        else:
            final_status = AssessmentStatus.INSUFFICIENT_EVIDENCE

        # Collect all active domains involved
        active_domains = list(set([r.domain for r in unique_records] + normalized_domains))

        # Aggregate top-level and relationship limitations
        aggregated_limitations = [
            "Cross-domain associations do not prove clinical etiology or direct causation.",
            "Assessment is strictly informational and grounded in available evidence.",
        ]
        for r in relationships:
            for lim in r.limitations:
                if lim not in aggregated_limitations:
                    aggregated_limitations.append(lim)

        return CrossDomainAssessment(
            assessment_id=f"assess-{query_id}-{now.strftime('%Y%m%d%H%M%S')}",
            query_id=query_id,
            domains_involved=active_domains,
            evidence_ids=[r.evidence_id for r in unique_records],
            relationships=relationships,
            supported_claims=supported_claims,
            contradicted_claims=contradicted_claims,
            unresolved_questions=unresolved_questions,
            uncertainty=uncertainty,
            conflicts=conflicts,
            limitations=aggregated_limitations,
            disclaimer=MANDATORY_MEDICAL_DISCLAIMER,
            assessment_status=final_status,
            created_at=now,
        )

    def _discover_relationships(
        self,
        records: List[UnifiedEvidenceRecord],
    ) -> List[EvidenceRelationship]:
        """Discover typed scientific and observational linkages between evidence records."""
        relationships: List[EvidenceRelationship] = []
        n = len(records)

        for i in range(n):
            for j in range(i + 1, n):
                rec_a = records[i]
                rec_b = records[j]

                # 1. Product + Substance Linkage (CONTAINS)
                if (rec_a.domain == DomainID.PRODUCT and rec_b.domain == DomainID.SUBSTANCE) or (
                    rec_b.domain == DomainID.PRODUCT and rec_a.domain == DomainID.SUBSTANCE
                ):
                    prod = rec_a if rec_a.domain == DomainID.PRODUCT else rec_b
                    sub = rec_a if rec_a.domain == DomainID.SUBSTANCE else rec_b

                    # Check match on substance_id or CAS/INS
                    matched = False
                    if prod.substance_id and sub.substance_id and prod.substance_id == sub.substance_id:
                        matched = True
                    elif "cas" in prod.extracted_fields and sub.substance_id and prod.extracted_fields["cas"] in sub.substance_id:
                        matched = True

                    if matched:
                        rel_id = f"rel-sub-{prod.evidence_id}-{sub.evidence_id}"
                        relationships.append(
                            EvidenceRelationship(
                                relationship_id=rel_id,
                                source_evidence_id=prod.evidence_id,
                                target_evidence_id=sub.evidence_id,
                                relationship_type=RelationshipType.CONTAINS,
                                domain_pair=(prod.domain, sub.domain),
                                supporting_sources=[prod.publisher, sub.publisher],
                                verification_status=min(prod.review_status, sub.review_status, key=lambda s: s.value),
                                explanation=f"Product '{prod.entity_id or prod.evidence_id}' contains constituent substance '{sub.substance_id}'.",
                                is_inferred=False,
                            )
                        )

                # 2. Product + Health Linkage (RELEVANT_TO)
                elif (rec_a.domain == DomainID.PRODUCT and rec_b.domain == DomainID.HEALTH) or (
                    rec_b.domain == DomainID.PRODUCT and rec_a.domain == DomainID.HEALTH
                ):
                    prod = rec_a if rec_a.domain == DomainID.PRODUCT else rec_b
                    health = rec_a if rec_a.domain == DomainID.HEALTH else rec_b

                    # Check declared allergen matching user allergy
                    user_allergy = health.extracted_fields.get("allergy") or health.extracted_fields.get("intolerance")
                    prod_allergens = prod.extracted_fields.get("declared_allergens", [])
                    if user_allergy and prod_allergens and isinstance(prod_allergens, list):
                        if any(str(user_allergy).lower() in str(a).lower() for a in prod_allergens):
                            rel_id = f"rel-ph-{prod.evidence_id}-{health.evidence_id}"
                            relationships.append(
                                EvidenceRelationship(
                                    relationship_id=rel_id,
                                    source_evidence_id=health.evidence_id,
                                    target_evidence_id=prod.evidence_id,
                                    relationship_type=RelationshipType.RELEVANT_TO,
                                    domain_pair=(health.domain, prod.domain),
                                    supporting_sources=[health.publisher, prod.publisher],
                                    verification_status=health.review_status,
                                    explanation=f"User sensitivity '{user_allergy}' corresponds to declared allergen in product '{prod.entity_id}'.",
                                    is_inferred=True,
                                )
                            )

                # 3. Environment + Health Linkage (ASSOCIATED_WITH, Non-Causal)
                elif (rec_a.domain == DomainID.ENVIRONMENT and rec_b.domain == DomainID.HEALTH) or (
                    rec_b.domain == DomainID.ENVIRONMENT and rec_a.domain == DomainID.HEALTH
                ):
                    env = rec_a if rec_a.domain == DomainID.ENVIRONMENT else rec_b
                    health = rec_a if rec_a.domain == DomainID.HEALTH else rec_b

                    # Check spatial & temporal concurrency
                    is_concurrent = False
                    if env.observed_at and health.observed_at:
                        time_match = self.matcher.match_temporal_window(env.observed_at, health.observed_at, max_window_hours=48.0)
                        is_concurrent = time_match.is_matched

                    if is_concurrent:
                        rel_id = f"rel-eh-{env.evidence_id}-{health.evidence_id}"
                        relationships.append(
                            EvidenceRelationship(
                                relationship_id=rel_id,
                                source_evidence_id=env.evidence_id,
                                target_evidence_id=health.evidence_id,
                                relationship_type=RelationshipType.ASSOCIATED_WITH,
                                domain_pair=(env.domain, health.domain),
                                supporting_sources=[env.publisher, health.publisher],
                                verification_status=min(env.review_status, health.review_status, key=lambda s: s.value),
                                explanation=f"Environmental exposure reading coincides temporally with patient observation. "
                                            f"(Association only; no direct causal claim inferred).",
                                limitations=["Observational association; correlation does not imply direct clinical causality."],
                                is_inferred=True,
                            )
                        )

                # 4. Same Entity Linkage within domain (SAME_ENTITY)
                elif rec_a.domain == rec_b.domain:
                    match_res = self.matcher.match_entity_identifiers(rec_a, rec_b)
                    if match_res.is_matched:
                        rel_id = f"rel-same-{rec_a.evidence_id}-{rec_b.evidence_id}"
                        relationships.append(
                            EvidenceRelationship(
                                relationship_id=rel_id,
                                source_evidence_id=rec_a.evidence_id,
                                target_evidence_id=rec_b.evidence_id,
                                relationship_type=RelationshipType.SAME_ENTITY,
                                domain_pair=(rec_a.domain, rec_b.domain),
                                supporting_sources=[rec_a.publisher, rec_b.publisher],
                                verification_status=min(rec_a.review_status, rec_b.review_status, key=lambda s: s.value),
                                explanation=match_res.explanation,
                                is_inferred=False,
                            )
                        )

        return relationships
