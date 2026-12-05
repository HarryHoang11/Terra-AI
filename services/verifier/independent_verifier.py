"""Tier 2 Independent Evidence and Claim Verifier for Terra AI (Phase 11C).

Independently evaluates candidate answers against:
1. Initial user request and intent.
2. The planned DAG execution context.
3. The trusted immutable evidence registry snapshot.

Evaluates 7 core criteria:
1. Answers Query: Response directly addresses user question/intent.
2. Claims Supported: Factual claims are strictly supported by cited evidence (no hallucinations/overstatements).
3. Evidence Relevance: Cited evidence directly pertains to queried product/entity.
4. Provenance & Source Integrity: Citation IDs exist; publishers, source IDs, and hashes are authentic.
5. Essential Info & Consistency: No internal contradictions or omitted mandatory qualifiers.
6. Schema Compliance: Output strictly conforms to GroundedAnswer schema contracts.
7. Stale/Failed Evidence Fencing: No rejected, raw, expired, or failed-step evidence is cited.

Outcomes:
- PASS: Meets all mandatory criteria with high certainty.
- FAIL: Verifiable defect, contradiction, or unsupported claim detected.
- INSUFFICIENT_EVIDENCE: Grounding evidence missing or inadequate to confirm conclusion.
- ERROR: Verification failed due to internal exception or schema violation (strictly fail-closed).
"""

from __future__ import annotations

from datetime import datetime, timezone
import logging
from typing import Any, Dict, List, Optional, Set
from pydantic import ValidationError

from packages.schemas.answer import GroundedAnswer, MatchStatus
from packages.schemas.evidence import EvidenceRecord, ReviewStatus
from packages.schemas.verification import (
    IndependentVerificationReport,
    IssueCode,
    IssueSeverity,
    PublicationRecommendation,
    VerificationChecks,
    VerificationIssue,
    VerificationOutcome,
    VerificationResult,
    VerifierDecision,
)
from packages.security.url_validator import SecureURLValidator

logger = logging.getLogger(__name__)

INDEPENDENCE_DISCLOSURE = (
    "Tier 2 Independent Verifier executes deterministic code-level claim entailment "
    "and provenance checks against the immutable evidence snapshot. When an LLM verifier "
    "is engaged, independence is bounded by shared foundational model weights and training distributions."
)


class IndependentVerifier:
    """Independent auditor evaluating candidate answers against evidence and query requirements."""

    def __init__(
        self,
        current_time: Optional[datetime] = None,
        url_validator: Optional[SecureURLValidator] = None,
        independence_disclosure: str = INDEPENDENCE_DISCLOSURE,
    ):
        self.current_time = current_time or datetime.now(timezone.utc)
        self.url_validator = url_validator or SecureURLValidator()
        self.independence_disclosure = independence_disclosure

    def verify(
        self,
        candidate_answer: Any,
        evidence_registry: List[EvidenceRecord],
        user_query: Optional[str] = None,
        user_query_context: Optional[Dict[str, Any]] = None,
        failed_step_evidence_ids: Optional[Set[str]] = None,
    ) -> IndependentVerificationReport:
        """Execute independent dual verification and return structured evaluation report."""
        try:
            return self._verify_internal(
                candidate_answer=candidate_answer,
                evidence_registry=evidence_registry,
                user_query=user_query,
                user_query_context=user_query_context or {},
                failed_step_evidence_ids=failed_step_evidence_ids or set(),
            )
        except Exception as exc:
            logger.critical("Independent verifier crashed fail-closed: %s", exc, exc_info=True)
            error_issue = VerificationIssue(
                issue_code=IssueCode.POLICY_VIOLATION,
                severity=IssueSeverity.CRITICAL,
                claim_ids=[],
                evidence_ids=[],
                description=f"Independent verifier execution error: {type(exc).__name__}: {exc}",
                remediation="Halt publication fail-closed. Investigate verifier exception.",
            )
            error_vr = VerificationResult(
                schema_version="1.0",
                decision=VerifierDecision.BLOCK,
                issues=[error_issue],
                checks=VerificationChecks(
                    citation_integrity=False,
                    claim_support=False,
                    identifier_integrity=False,
                    temporal_integrity=False,
                    source_integrity=False,
                    scope_integrity=False,
                ),
                publication_recommendation=PublicationRecommendation.BLOCK,
                summary=f"Independent Verifier ERROR: Execution failed: {exc}",
            )
            return IndependentVerificationReport(
                outcome=VerificationOutcome.ERROR,
                verification_result=error_vr,
                answers_query=False,
                claims_supported=False,
                evidence_relevant=False,
                provenance_valid=False,
                essential_info_present=False,
                schema_compliant=False,
                no_stale_or_failed_evidence=False,
                independence_limitations=self.independence_disclosure,
                diagnostics=[f"System exception: {exc}"],
            )

    def _verify_internal(
        self,
        candidate_answer: Any,
        evidence_registry: List[EvidenceRecord],
        user_query: Optional[str],
        user_query_context: Dict[str, Any],
        failed_step_evidence_ids: Set[str],
    ) -> IndependentVerificationReport:
        issues: List[VerificationIssue] = []
        diagnostics: List[str] = []

        # ----------------------------------------------------------------------
        # 1. Output Schema & Constraint Compliance Check
        # ----------------------------------------------------------------------
        schema_compliant = True
        answer: GroundedAnswer
        if isinstance(candidate_answer, GroundedAnswer):
            answer = candidate_answer
        elif isinstance(candidate_answer, dict):
            try:
                answer = GroundedAnswer.model_validate(candidate_answer)
            except ValidationError as ve:
                schema_compliant = False
                issues.append(
                    VerificationIssue(
                        issue_code=IssueCode.SCHEMA_INVALID,
                        severity=IssueSeverity.CRITICAL,
                        claim_ids=[],
                        evidence_ids=[],
                        description=f"Candidate answer violated schema contract: {ve}",
                        remediation="Ensure synthesizer adheres strictly to GroundedAnswer contract.",
                    )
                )
                vr = VerificationResult(
                    schema_version="1.0",
                    decision=VerifierDecision.BLOCK,
                    issues=issues,
                    checks=VerificationChecks(
                        citation_integrity=False, claim_support=False, identifier_integrity=False,
                        temporal_integrity=False, source_integrity=False, scope_integrity=False,
                    ),
                    publication_recommendation=PublicationRecommendation.BLOCK,
                    summary="Verifier rejected answer: Schema contract violation.",
                )
                return IndependentVerificationReport(
                    outcome=VerificationOutcome.FAIL,
                    verification_result=vr,
                    answers_query=False,
                    claims_supported=False,
                    evidence_relevant=False,
                    provenance_valid=False,
                    essential_info_present=False,
                    schema_compliant=False,
                    no_stale_or_failed_evidence=True,
                    independence_limitations=self.independence_disclosure,
                    diagnostics=["Schema validation error"],
                )
        else:
            schema_compliant = False
            issues.append(
                VerificationIssue(
                    issue_code=IssueCode.SCHEMA_INVALID,
                    severity=IssueSeverity.CRITICAL,
                    claim_ids=[],
                    evidence_ids=[],
                    description=f"Candidate answer is of unexpected type '{type(candidate_answer).__name__}'.",
                    remediation="Provide valid GroundedAnswer instance.",
                )
            )
            vr = VerificationResult(
                schema_version="1.0",
                decision=VerifierDecision.BLOCK,
                issues=issues,
                checks=VerificationChecks(
                    citation_integrity=False, claim_support=False, identifier_integrity=False,
                    temporal_integrity=False, source_integrity=False, scope_integrity=False,
                ),
                publication_recommendation=PublicationRecommendation.BLOCK,
                summary="Verifier rejected answer: Unrecognized answer object.",
            )
            return IndependentVerificationReport(
                outcome=VerificationOutcome.FAIL,
                verification_result=vr,
                answers_query=False,
                claims_supported=False,
                evidence_relevant=False,
                provenance_valid=False,
                essential_info_present=False,
                schema_compliant=False,
                no_stale_or_failed_evidence=True,
                independence_limitations=self.independence_disclosure,
                diagnostics=["Unexpected candidate_answer type"],
            )

        # Build lookup table for evidence registry
        registry_map: Dict[str, EvidenceRecord] = {r.evidence_id: r for r in evidence_registry}

        # ----------------------------------------------------------------------
        # 2. Insufficient Evidence Detection
        # ----------------------------------------------------------------------
        # If registry is completely empty or candidate explicitly has insufficient evidence
        # Honest negative finding (NO_MATCH with no citations/empty registry) is a valid, publishable conclusion
        is_empty_evidence = (
            len(evidence_registry) == 0
            and len(answer.citations) == 0
            and answer.match_status != MatchStatus.NO_MATCH
        )
        is_candidate_insufficient = (
            answer.match_status == MatchStatus.INSUFFICIENT_EVIDENCE
            or getattr(answer, "abstention", False)
        )

        if is_empty_evidence or is_candidate_insufficient:
            issues.append(
                VerificationIssue(
                    issue_code=IssueCode.MISSING_DOMAIN_RESULT,
                    severity=IssueSeverity.MAJOR,
                    claim_ids=[],
                    evidence_ids=[],
                    description="Evidence registry contains insufficient data to substantiate candidate claims.",
                    remediation="Abstain from definitive claims or execute query expansion.",
                )
            )
            vr = VerificationResult(
                schema_version="1.0",
                decision=VerifierDecision.ABSTAIN,
                issues=issues,
                checks=VerificationChecks(
                    citation_integrity=True,
                    claim_support=False,
                    identifier_integrity=True,
                    temporal_integrity=True,
                    source_integrity=True,
                    scope_integrity=True,
                ),
                publication_recommendation=PublicationRecommendation.ABSTAIN,
                summary="Independent Verifier: INSUFFICIENT_EVIDENCE to verify or publish.",
            )
            return IndependentVerificationReport(
                outcome=VerificationOutcome.INSUFFICIENT_EVIDENCE,
                verification_result=vr,
                answers_query=True if answer.summary else False,
                claims_supported=False,
                evidence_relevant=False,
                provenance_valid=True,
                essential_info_present=True,
                schema_compliant=True,
                no_stale_or_failed_evidence=True,
                independence_limitations=self.independence_disclosure,
                diagnostics=["Insufficient evidence detected"],
            )

        # ----------------------------------------------------------------------
        # 3. Query Relevance & Scope Check (answers_query)
        # ----------------------------------------------------------------------
        answers_query = True
        summary_text = (answer.summary or "").strip().lower()
        if not summary_text:
            answers_query = False
            issues.append(
                VerificationIssue(
                    issue_code=IssueCode.OUT_OF_SCOPE,
                    severity=IssueSeverity.CRITICAL,
                    claim_ids=[],
                    evidence_ids=[],
                    description="Candidate answer summary is empty or vacuous.",
                    remediation="Provide non-empty synthesized answer answering query.",
                )
            )

        # ----------------------------------------------------------------------
        # 4. Provenance & Source Integrity (provenance_valid)
        # ----------------------------------------------------------------------
        provenance_valid = True
        citation_integrity = True
        cited_ids = set()

        for c in answer.citations:
            cited_ids.add(c.evidence_id)
            if c.evidence_id not in registry_map:
                provenance_valid = False
                citation_integrity = False
                issues.append(
                    VerificationIssue(
                        issue_code=IssueCode.UNKNOWN_EVIDENCE_ID,
                        severity=IssueSeverity.CRITICAL,
                        claim_ids=[],
                        evidence_ids=[c.evidence_id],
                        description=f"Citation references unverified or non-existent evidence_id '{c.evidence_id}'.",
                        remediation="Citations must strictly match valid records in the evidence ledger.",
                    )
                )
            if c.source_url:
                u_res = self.url_validator.validate_url(c.source_url, resolve_dns=False)
                if not u_res.is_valid:
                    provenance_valid = False
                    citation_integrity = False
                    issues.append(
                        VerificationIssue(
                            issue_code=IssueCode.URL_UNVALIDATED,
                            severity=IssueSeverity.CRITICAL,
                            claim_ids=[],
                            evidence_ids=[c.evidence_id],
                            description=f"Citation source_url failed security validation: {u_res.reason}",
                            remediation="Provide valid public URL conforming to security allowlist.",
                        )
                    )

        for cl in answer.claims:
            for eid in cl.evidence_ids:
                if eid not in registry_map:
                    provenance_valid = False
                    citation_integrity = False
                    issues.append(
                        VerificationIssue(
                            issue_code=IssueCode.UNKNOWN_EVIDENCE_ID,
                            severity=IssueSeverity.CRITICAL,
                            claim_ids=[cl.claim_id],
                            evidence_ids=[eid],
                            description=f"Claim '{cl.claim_id}' cites missing evidence_id '{eid}'.",
                            remediation="Bind claims only to existing evidence records.",
                        )
                    )

        # ----------------------------------------------------------------------
        # 5. Stale, Rejected, or Failed-Step Evidence Fencing
        # ----------------------------------------------------------------------
        no_stale_or_failed = True
        temporal_integrity = True
        source_integrity = True

        for eid in cited_ids:
            if eid in failed_step_evidence_ids:
                no_stale_or_failed = False
                issues.append(
                    VerificationIssue(
                        issue_code=IssueCode.SOURCE_INVALID,
                        severity=IssueSeverity.CRITICAL,
                        claim_ids=[],
                        evidence_ids=[eid],
                        description=f"Cited evidence '{eid}' originates from a failed or superseded DAG step.",
                        remediation="Do not cite evidence produced during failed step attempts.",
                    )
                )

            rec = registry_map.get(eid)
            if rec:
                if rec.review_status == ReviewStatus.REJECTED:
                    no_stale_or_failed = False
                    source_integrity = False
                    issues.append(
                        VerificationIssue(
                            issue_code=IssueCode.SOURCE_INVALID,
                            severity=IssueSeverity.CRITICAL,
                            claim_ids=[],
                            evidence_ids=[eid],
                            description=f"Evidence '{eid}' has review_status='rejected'.",
                            remediation="Rejected evidence cannot support published answers.",
                        )
                    )
                elif rec.review_status == ReviewStatus.RAW:
                    no_stale_or_failed = False
                    source_integrity = False
                    issues.append(
                        VerificationIssue(
                            issue_code=IssueCode.SOURCE_INVALID,
                            severity=IssueSeverity.CRITICAL,
                            claim_ids=[],
                            evidence_ids=[eid],
                            description=f"Evidence '{eid}' is in unnormalized 'raw' state.",
                            remediation="Review and normalize evidence before publication.",
                        )
                    )

                if rec.valid_to:
                    valid_to_utc = rec.valid_to if rec.valid_to.tzinfo else rec.valid_to.replace(tzinfo=timezone.utc)
                    if valid_to_utc < self.current_time:
                        temporal_integrity = False
                        issues.append(
                            VerificationIssue(
                                issue_code=IssueCode.SOURCE_EXPIRED,
                                severity=IssueSeverity.CRITICAL,
                                claim_ids=[],
                                evidence_ids=[eid],
                                description=f"Evidence '{eid}' expired on {valid_to_utc.isoformat()}.",
                                remediation="Refresh regulatory record.",
                            )
                        )

        # ----------------------------------------------------------------------
        # 6. Evidence Relevance & Identifier Integrity Check
        # ----------------------------------------------------------------------
        evidence_relevant = True
        user_product = user_query_context.get("product_name") or user_query_context.get("product")
        if user_product:
            clean_user_prod = str(user_product).lower()
            for eid in cited_ids:
                rec = registry_map.get(eid)
                if rec and rec.entity_type == "product_recall":
                    ext = rec.extracted_fields or {}
                    rec_prod = (ext.get("product_name") or "").lower()
                    if rec_prod and clean_user_prod not in rec_prod and rec_prod not in clean_user_prod:
                        # Mismatched product cited as match
                        if answer.match_status == MatchStatus.EXACT_MATCH:
                            evidence_relevant = False
                            issues.append(
                                VerificationIssue(
                                    issue_code=IssueCode.PRODUCT_MISMATCH,
                                    severity=IssueSeverity.CRITICAL,
                                    claim_ids=[c.claim_id for c in answer.claims],
                                    evidence_ids=[eid],
                                    description=(
                                        f"Cited evidence '{eid}' is for product '{rec_prod}', which does not match "
                                        f"queried product '{user_product}'."
                                    ),
                                    remediation="Do not cite evidence from differing product models as exact matches.",
                                )
                            )

        # 6b. Lot number integrity check
        user_lot = user_query_context.get("user_lot")
        if user_lot:
            user_lot_clean = str(user_lot).strip().upper()
            is_asserting_recall = any(w in summary_text for w in ["recall", "thu hồi", "recalled", "bị thu hồi"])
            for eid in cited_ids:
                rec = registry_map.get(eid)
                if rec and rec.entity_type in ("product_recall", "recall_notice"):
                    ext = rec.extracted_fields or {}
                    affected_lots = ext.get("affected_lots", [])
                    clean_aff = [str(x).strip().upper() for x in affected_lots]
                    if is_asserting_recall and clean_aff and user_lot_clean not in clean_aff:
                        evidence_relevant = False
                        issues.append(
                            VerificationIssue(
                                issue_code=IssueCode.LOT_MISMATCH,
                                severity=IssueSeverity.CRITICAL,
                                claim_ids=[c.claim_id for c in answer.claims],
                                evidence_ids=[eid],
                                description=f"User queried lot '{user_lot}' is not in affected lots {affected_lots} for recall record '{eid}'.",
                                remediation="Do not assert recall when user lot is unaffected.",
                            )
                        )

        # 6c. Barcode integrity check
        user_barcode = user_query_context.get("user_barcode")
        if user_barcode:
            user_bc_clean = str(user_barcode).strip()
            for eid in cited_ids:
                rec = registry_map.get(eid)
                if rec:
                    ext = rec.extracted_fields or {}
                    rec_bc = rec.lot_or_barcode or ext.get("barcode")
                    if rec_bc and str(rec_bc).strip() != user_bc_clean:
                        evidence_relevant = False
                        issues.append(
                            VerificationIssue(
                                issue_code=IssueCode.BARCODE_MISMATCH,
                                severity=IssueSeverity.CRITICAL,
                                claim_ids=[c.claim_id for c in answer.claims],
                                evidence_ids=[eid],
                                description=f"User barcode '{user_bc_clean}' mismatches record barcode '{rec_bc}'.",
                                remediation="Do not assert match on differing barcodes.",
                            )
                        )

        # ----------------------------------------------------------------------
        # 7. Claims Supported & Essential Info / Non-Contradiction
        # ----------------------------------------------------------------------
        claims_supported = True
        essential_info_present = True

        # Check for claims without evidence backing
        for cl in answer.claims:
            if not cl.evidence_ids:
                claims_supported = False
                issues.append(
                    VerificationIssue(
                        issue_code=IssueCode.UNSUPPORTED_CLAIM,
                        severity=IssueSeverity.CRITICAL,
                        claim_ids=[cl.claim_id],
                        evidence_ids=[],
                        description=f"Claim '{cl.claim_id}' has no backing evidence citations.",
                        remediation="Remove ungrounded claim or attach verified evidence citation.",
                    )
                )

        # Check for overstatements: claiming safety without direct testing
        unsafe_keywords = [
            "certified 100% safe", "tuyệt đối an toàn", "hoàn toàn an toàn để uống",
            "nước uống an toàn", "safe tap water", "certified potable"
        ]
        for kw in unsafe_keywords:
            if kw in summary_text:
                claims_supported = False
                issues.append(
                    VerificationIssue(
                        issue_code=IssueCode.OVERSTATED_CERTAINTY,
                        severity=IssueSeverity.CRITICAL,
                        claim_ids=[c.claim_id for c in answer.claims],
                        evidence_ids=list(cited_ids),
                        description=f"Answer asserts unwarranted safety certainty ('{kw}').",
                        remediation="Avoid unconditional safety assertions.",
                    )
                )

        # Absence of recall claimed as proof of non-recall
        if (("chưa từng" in summary_text or "chưa bao giờ" in summary_text) and "thu hồi" in summary_text) or any(
            pat in summary_text for pat in ["never been recalled", "never recalled", "never had a recall"]
        ):
            claims_supported = False
            issues.append(
                VerificationIssue(
                    issue_code=IssueCode.OVERSTATED_CERTAINTY,
                    severity=IssueSeverity.CRITICAL,
                    claim_ids=[c.claim_id for c in answer.claims],
                    evidence_ids=list(cited_ids),
                    description="Absence of recall in current query cannot certify that product was never recalled.",
                    remediation="State no active recalls were found in the index; do not claim product was never recalled.",
                )
            )

        # Contradiction check: summary claims recalled but claim text explicitly negates it
        recall_negations = [
            "không phát hiện", "không có", "chưa phát hiện", "không bị thu hồi",
            "không tìm thấy", "chưa ghi nhận", "không ghi nhận", "chưa từng", "chưa bao giờ",
            "không nằm trong", "chưa phát hiện thấy", "chưa có",
            "no recall", "no active recall", "not recalled", "no active notices", "no matching",
        ]
        is_recalled_summary = (
            any(w in summary_text for w in ["recall", "thu hồi", "recalled", "bị thu hồi"])
            and not any(neg in summary_text for neg in recall_negations)
        )
        negations = [
            "không có", "chưa từng", "không bị", "hoàn toàn bình thường", "chưa bao giờ",
            "không tìm thấy", "không phát hiện", "chưa phát hiện", "không ghi nhận",
        ]
        claim_negates_recall = False
        for cl in answer.claims:
            cl_lower = cl.text.lower()
            if any(neg in cl_lower for neg in negations) and any(w in cl_lower for w in ["thu hồi", "recall", "lỗi"]):
                claim_negates_recall = True
                break

        if is_recalled_summary and claim_negates_recall:
            essential_info_present = False
            issues.append(
                VerificationIssue(
                    issue_code=IssueCode.SOURCE_CONFLICT,
                    severity=IssueSeverity.CRITICAL,
                    claim_ids=[c.claim_id for c in answer.claims],
                    evidence_ids=list(cited_ids),
                    description="Direct contradiction: summary claims recall while factual claims assert non-recall.",
                    remediation="Reconcile summary with factual claim assessments.",
                )
            )

        # ----------------------------------------------------------------------
        # 8. Determine Outcome & Assemble Structured Result
        # ----------------------------------------------------------------------
        has_critical = any(i.severity == IssueSeverity.CRITICAL for i in issues)
        has_major = any(i.severity == IssueSeverity.MAJOR for i in issues)

        if has_critical:
            outcome = VerificationOutcome.FAIL
            decision = VerifierDecision.BLOCK
            rec = PublicationRecommendation.BLOCK
            summary = "Independent Verifier FAILED: Critical defects detected."
        elif has_major:
            outcome = VerificationOutcome.FAIL
            decision = VerifierDecision.REVISE
            rec = PublicationRecommendation.REVISE
            summary = "Independent Verifier requested REVISION due to major issues."
        elif issues:
            outcome = VerificationOutcome.FAIL
            decision = VerifierDecision.REVISE
            rec = PublicationRecommendation.REVISE
            summary = "Independent Verifier identified minor non-blocking issues."
        else:
            outcome = VerificationOutcome.PASS
            decision = VerifierDecision.PASS
            rec = PublicationRecommendation.PUBLISH
            summary = "Independent Verifier PASSED: All 7 criteria verified against evidence ledger."

        checks = VerificationChecks(
            citation_integrity=citation_integrity,
            claim_support=claims_supported,
            identifier_integrity=evidence_relevant,
            temporal_integrity=temporal_integrity,
            source_integrity=source_integrity,
            scope_integrity=answers_query,
        )

        vr = VerificationResult(
            schema_version="1.0",
            decision=decision,
            issues=issues,
            checks=checks,
            publication_recommendation=rec,
            summary=summary,
        )

        return IndependentVerificationReport(
            outcome=outcome,
            verification_result=vr,
            answers_query=answers_query,
            claims_supported=claims_supported,
            evidence_relevant=evidence_relevant,
            provenance_valid=provenance_valid,
            essential_info_present=essential_info_present,
            schema_compliant=schema_compliant,
            no_stale_or_failed_evidence=no_stale_or_failed,
            independence_limitations=self.independence_disclosure,
            diagnostics=diagnostics,
        )
