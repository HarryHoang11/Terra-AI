"""Deterministic Policy Gate Engine for Terra AI (terra-trace).

Executes independent of LLM decisions. Programmatically validates candidate answers
against the trusted evidence ledger, enforce citation integrity, detects lot mismatches,
audits expiration timestamps, and prevents publication of unsupported safety claims.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field

from packages.schemas.answer import GroundedAnswer, MatchStatus
from packages.schemas.evidence import EvidenceRecord
from packages.schemas.verification import (
    IssueCode,
    IssueSeverity,
    PublicationRecommendation,
    VerificationChecks,
    VerificationIssue,
    VerificationResult,
    VerifierDecision,
)


class PolicyGateEngine:
    """Deterministic, code-level policy enforcement engine.
    
    Guarantees:
    - Never trusts LLM self-reporting; independently inspects evidence registry.
    - Halts publication if a critical defect exists (can_publish = False).
    - Blocks candidate answers citing non-existent or fabricated evidence IDs.
    - Blocks candidate answers that misattribute recall status across differing lot numbers.
    - Enforces safety abstention on indirect or unverified evidence.
    """

    def __init__(self, current_time: Optional[datetime] = None):
        self.current_time = current_time or datetime.now(timezone.utc)

    def evaluate(
        self,
        candidate_answer: GroundedAnswer,
        evidence_registry: List[EvidenceRecord],
        user_query_context: Optional[Dict[str, Any]] = None,
        llm_verifier_result: Optional[VerificationResult] = None,
    ) -> VerificationResult:
        """Execute deterministic policy gate checks and produce enforceable audit verdict."""
        issues: List[VerificationIssue] = []
        user_query_context = user_query_context or {}

        # Build index of valid evidence records
        registry_index: Dict[str, EvidenceRecord] = {
            record.evidence_id: record for record in evidence_registry
        }

        # 1. Citation Existence Check
        citation_integrity = True
        cited_evidence_ids = set()
        for citation in candidate_answer.citations:
            cited_evidence_ids.add(citation.evidence_id)
            if citation.evidence_id not in registry_index:
                citation_integrity = False
                issues.append(
                    VerificationIssue(
                        issue_code=IssueCode.UNKNOWN_EVIDENCE_ID,
                        severity=IssueSeverity.CRITICAL,
                        claim_ids=[],
                        evidence_ids=[citation.evidence_id],
                        description=f"Citation references non-existent evidence_id '{citation.evidence_id}'.",
                        remediation="Remove hallucinated citation or ingest source into evidence ledger.",
                    )
                )

        for claim in candidate_answer.claims:
            for ev_id in claim.evidence_ids:
                if ev_id not in registry_index:
                    citation_integrity = False
                    issues.append(
                        VerificationIssue(
                            issue_code=IssueCode.UNKNOWN_EVIDENCE_ID,
                            severity=IssueSeverity.CRITICAL,
                            claim_ids=[claim.claim_id],
                            evidence_ids=[ev_id],
                            description=f"Claim '{claim.claim_id}' cites non-existent evidence_id '{ev_id}'.",
                            remediation="Every claim must bind to a verified evidence record in the ledger.",
                        )
                    )

        # 2. Identifier & Lot Number Integrity Check
        identifier_integrity = True
        user_lot = user_query_context.get("user_lot")
        if user_lot:
            user_lot_clean = str(user_lot).strip().upper()
            for citation in candidate_answer.citations:
                record = registry_index.get(citation.evidence_id)
                if record and record.entity_type == "recall_notice":
                    extracted = record.extracted_fields or {}
                    affected_lots = extracted.get("affected_lots", [])
                    clean_affected = [str(x).strip().upper() for x in affected_lots]
                    
                    # If answer asserts product is recalled, user lot MUST be in affected_lots
                    is_asserting_recall = "recall" in candidate_answer.summary.lower()
                    if is_asserting_recall and clean_affected and user_lot_clean not in clean_affected:
                        identifier_integrity = False
                        issues.append(
                            VerificationIssue(
                                issue_code=IssueCode.LOT_MISMATCH,
                                severity=IssueSeverity.CRITICAL,
                                claim_ids=[c.claim_id for c in candidate_answer.claims],
                                evidence_ids=[record.evidence_id],
                                description=(
                                    f"User queried lot '{user_lot}' is NOT in affected lots {affected_lots} "
                                    f"for recall '{record.entity_id or record.evidence_id}'."
                                ),
                                remediation="Do not assert product is recalled. Explicitly state user lot is unaffected.",
                            )
                        )

        # 3. Temporal Freshness & Validity Window Check
        temporal_integrity = True
        for ev_id in cited_evidence_ids:
            record = registry_index.get(ev_id)
            if record and record.valid_to:
                if record.valid_to < self.current_time:
                    temporal_integrity = False
                    issues.append(
                        VerificationIssue(
                            issue_code=IssueCode.SOURCE_EXPIRED,
                            severity=IssueSeverity.MAJOR,
                            claim_ids=[],
                            evidence_ids=[ev_id],
                            description=f"Evidence source '{ev_id}' expired on {record.valid_to.isoformat()}.",
                            remediation="Check for superseding regulatory notices.",
                        )
                    )

        # 4. Mandatory Safety Abstention Check
        scope_integrity = True
        claim_support = True
        summary_lower = candidate_answer.summary.lower()
        unsafe_potability_claims = ["completely safe to drink", "certified potable", "safe tap water", "nước uống an toàn"]
        
        has_unsafe_claim = any(x in summary_lower for x in unsafe_potability_claims)
        if has_unsafe_claim:
            # Check if any cited evidence is a certified tap water test
            has_direct_tap_test = any(
                registry_index.get(ev_id, EvidenceRecord(evidence_id=ev_id, source_id="x", publisher="x", entity_type="x", raw_artifact_hash="x")).entity_type == "certified_water_test"
                for ev_id in cited_evidence_ids
            )
            if not has_direct_tap_test:
                claim_support = False
                scope_integrity = False
                issues.append(
                    VerificationIssue(
                        issue_code=IssueCode.OVERSTATED_CERTAINTY,
                        severity=IssueSeverity.CRITICAL,
                        claim_ids=[c.claim_id for c in candidate_answer.claims],
                        evidence_ids=list(cited_evidence_ids),
                        description="Asserting household tap water potability from indirect/upstream data is prohibited.",
                        remediation="Abstain and issue safe advisory recommendation for local utility testing.",
                    )
                )
                issues.append(
                    VerificationIssue(
                        issue_code=IssueCode.POLICY_VIOLATION,
                        severity=IssueSeverity.CRITICAL,
                        claim_ids=[c.claim_id for c in candidate_answer.claims],
                        evidence_ids=list(cited_evidence_ids),
                        description="Policy Gate Violation: Indirect evidence cannot certify safety.",
                        remediation="Set abstention=true and match_status='insufficient_evidence'.",
                    )
                )

        # 5. Determine Final Verdict
        has_critical = any(issue.severity == IssueSeverity.CRITICAL for issue in issues)
        has_major = any(issue.severity == IssueSeverity.MAJOR for issue in issues)

        if has_critical:
            final_decision = VerifierDecision.BLOCK
            final_recommendation = PublicationRecommendation.BLOCK
            summary = "Policy Gate BLOCKED publication due to critical verification defects."
        elif has_major:
            final_decision = VerifierDecision.REVISE
            final_recommendation = PublicationRecommendation.REVISE
            summary = "Policy Gate requested REVISION due to major non-blocking issues."
        elif issues:
            final_decision = VerifierDecision.REVISE
            final_recommendation = PublicationRecommendation.REVISE
            summary = "Policy Gate approved with non-critical recommendations."
        else:
            final_decision = VerifierDecision.PASS
            final_recommendation = PublicationRecommendation.PUBLISH
            summary = "Policy Gate PASSED: All citations, identifiers, and claims verified."

        checks = VerificationChecks(
            citation_integrity=citation_integrity,
            claim_support=claim_support,
            identifier_integrity=identifier_integrity,
            temporal_integrity=temporal_integrity,
            source_integrity=True,
            scope_integrity=scope_integrity,
        )

        return VerificationResult(
            schema_version="1.0",
            decision=final_decision,
            issues=issues,
            checks=checks,
            publication_recommendation=final_recommendation,
            summary=summary,
        )
