"""Phase 17.2.9: 17 Mandatory Adversarial Publication Safety Tests.

Verifies Centralized Publication Authorization & Fail-Closed Invariants:
1. Gate BLOCK -> publication blocked (can_publish=False, status='blocked', published_answer=None).
2. Gate REVISE -> publication blocked (verdict=REQUIRES_REVIEW).
3. Gate ABSTAIN -> publication blocked.
4. Gate Crash / Exception -> fails closed cleanly (verdict=SYSTEM_ERROR, can_publish=False).
5. Critic REJECTED -> vetoes publication even when Gate returns PASS.
6. Critic REVISION_REQUIRED -> applies calibrated confidence reduction.
7. Tier 2 Verifier FAIL -> blocks publication.
8. Tier 2 Verifier ERROR -> blocks publication (status='error').
9. Candidate INSUFFICIENT_EVIDENCE -> blocks publication.
10. Candidate abstention=True -> blocks publication.
11. Cross-tenant context mismatch -> authorization failed (AUTHORIZATION_FAILED).
12. Evidence repository disconnect -> fails closed with error.
13. Verifier timeout -> fails closed with error.
14. High synthesizer confidence (0.99) cannot bypass Gate BLOCK.
15. Multi-agent/critic approval consensus cannot bypass Gate BLOCK.
16. Mandatory cryptographic audit logging failure halts publication fail-closed.
17. Valid dual-verification PASS publishes candidate answer cleanly.
"""

from datetime import datetime, timezone
import pytest
from typing import Any, Dict, List

from packages.agents.critic import CriticAgent, CritiqueResponse, CritiqueVerdict, CritiqueIssue, CritiqueIssueType
from packages.audit.privacy_logger import PrivacyAuditLogger
from packages.orchestrator.adaptive_reasoning import AdaptiveReasoningEngine
from packages.orchestrator.publisher import (
    AnswerPublisherService,
    PublicationAuthorization,
    PublicationVerdict,
    PublishRequest,
    PublishResponse,
    SAFE_FALLBACK_ADVISORY,
    authorize_publication,
)
from packages.schemas.answer import (
    ClaimType,
    EpistemicStatus,
    GroundedAnswer,
    GroundedCitation,
    MatchStatus,
    SynthesizedClaim,
)
from packages.schemas.evidence import EvidenceRecord, ReviewStatus
from packages.schemas.verification import (
    IssueCode,
    IssueSeverity,
    PublicationRecommendation,
    VerificationChecks,
    VerificationIssue,
    VerificationOutcome,
    VerificationResult,
    VerifierDecision,
)
from services.retrieval.repository_contract import (
    DatabaseConnectionError,
    InMemoryEvidenceRepository,
)
from services.verifier.policy_gate import PolicyGateEngine


def _make_candidate(
    citations: List[GroundedCitation] = None,
    match_status: MatchStatus = MatchStatus.EXACT_MATCH,
    confidence: float = 0.95,
    abstention: bool = False,
    epistemic_status: EpistemicStatus = EpistemicStatus.DIRECTLY_VERIFIED,
) -> GroundedAnswer:
    cits = citations or [
        GroundedCitation(
            evidence_id="ev_pub_01",
            source_id="src_01",
            publisher="Cục An toàn thực phẩm",
            excerpt="Lô hàng kiểm nghiệm đạt tiêu chuẩn an toàn.",
        )
    ]
    claims = [
        SynthesizedClaim(
            claim_id="clm_01",
            claim_type=ClaimType.FACT,
            text="Lô hàng đạt tiêu chuẩn an toàn.",
            evidence_ids=[c.evidence_id for c in cits],
        )
    ]
    return GroundedAnswer(
        schema_version="1.0",
        result_type="product_verification",
        answer_id="ans_test_001",
        summary="Sản phẩm đạt tiêu chuẩn an toàn thực phẩm.",
        claims=claims,
        citations=cits,
        match_status=match_status,
        confidence_score=confidence,
        abstention=abstention,
        epistemic_status=epistemic_status,
        calibrated_confidence=confidence,
    )


def _make_pass_gate() -> VerificationResult:
    return VerificationResult(
        schema_version="1.0",
        decision=VerifierDecision.PASS,
        issues=[],
        checks=VerificationChecks(
            citation_integrity=True,
            claim_support=True,
            identifier_integrity=True,
            temporal_integrity=True,
            source_integrity=True,
            scope_integrity=True,
        ),
        publication_recommendation=PublicationRecommendation.PUBLISH,
        summary="Policy Gate PASSED.",
    )


def _make_block_gate(issue_desc: str = "Policy violation") -> VerificationResult:
    return VerificationResult(
        schema_version="1.0",
        decision=VerifierDecision.BLOCK,
        issues=[
            VerificationIssue(
                issue_code=IssueCode.POLICY_VIOLATION,
                severity=IssueSeverity.CRITICAL,
                claim_ids=[],
                evidence_ids=[],
                description=issue_desc,
                remediation="Fix violation.",
            )
        ],
        checks=VerificationChecks(
            citation_integrity=False,
            claim_support=False,
            identifier_integrity=False,
            temporal_integrity=False,
            source_integrity=False,
            scope_integrity=False,
        ),
        publication_recommendation=PublicationRecommendation.BLOCK,
        summary=f"Policy Gate BLOCKED: {issue_desc}",
    )


# ---------------------------------------------------------------------------
# Test 1: Gate BLOCK -> publication blocked
# ---------------------------------------------------------------------------
def test_adv_01_gate_block_halts_publication():
    auth = authorize_publication(
        gate_result=_make_block_gate("Direct policy violation"),
        candidate_answer=_make_candidate(),
    )
    assert auth.authorized is False
    assert auth.verdict == PublicationVerdict.BLOCKED
    assert any("Direct policy violation" in r for r in auth.reasons)


# ---------------------------------------------------------------------------
# Test 2: Gate REVISE -> publication blocked (REQUIRES_REVIEW)
# ---------------------------------------------------------------------------
def test_adv_02_gate_revise_requires_review():
    vr = VerificationResult(
        schema_version="1.0",
        decision=VerifierDecision.REVISE,
        issues=[],
        checks=VerificationChecks(
            citation_integrity=True,
            claim_support=True,
            identifier_integrity=True,
            temporal_integrity=True,
            source_integrity=True,
            scope_integrity=True,
        ),
        publication_recommendation=PublicationRecommendation.REVISE,
        summary="Revision requested.",
    )
    auth = authorize_publication(gate_result=vr, candidate_answer=_make_candidate())
    assert auth.authorized is False
    assert auth.verdict == PublicationVerdict.REQUIRES_REVIEW


# ---------------------------------------------------------------------------
# Test 3: Gate ABSTAIN -> publication blocked
# ---------------------------------------------------------------------------
def test_adv_03_gate_abstain_halts_publication():
    vr = VerificationResult(
        schema_version="1.0",
        decision=VerifierDecision.ABSTAIN,
        issues=[],
        checks=VerificationChecks(
            citation_integrity=True,
            claim_support=True,
            identifier_integrity=True,
            temporal_integrity=True,
            source_integrity=True,
            scope_integrity=True,
        ),
        publication_recommendation=PublicationRecommendation.ABSTAIN,
        summary="Abstention requested.",
    )
    auth = authorize_publication(gate_result=vr, candidate_answer=_make_candidate())
    assert auth.authorized is False
    assert auth.verdict == PublicationVerdict.BLOCKED


# ---------------------------------------------------------------------------
# Test 4: Gate Crash / Exception -> fails closed cleanly
# ---------------------------------------------------------------------------
def test_adv_04_gate_crash_fails_closed():
    # Pass None as gate_result
    auth = authorize_publication(gate_result=None, candidate_answer=_make_candidate())
    assert auth.authorized is False
    assert auth.verdict == PublicationVerdict.SYSTEM_ERROR

    # In AdaptiveReasoningEngine when evaluate raises an exception
    repo = InMemoryEvidenceRepository()
    rec = EvidenceRecord(
        evidence_id="ev_01",
        source_id="src_01",
        publisher="Cục ATTP",
        entity_type="product",
        lot_or_barcode="LOT-CRASH-01",
        raw_artifact_hash="0" * 64,
        review_status=ReviewStatus.PUBLISHED,
        extracted_fields={"excerpt": "Pass excerpt."},
    )
    repo.save(rec)

    class CrashingGate:
        def evaluate(self, *args, **kwargs):
            raise RuntimeError("Fatal memory segmentation error in policy gate.")

    engine = AdaptiveReasoningEngine(repository=repo, policy_gate=CrashingGate())
    result = engine.execute("Kiểm tra lô LOT-CRASH-01")
    assert result.published is False
    assert result.authorization.authorized is False
    assert result.candidate_answer.confidence_score <= 0.50


# ---------------------------------------------------------------------------
# Test 5: Critic REJECTED -> vetoes publication even when Gate returns PASS
# ---------------------------------------------------------------------------
def test_adv_05_critic_rejection_vetoes_publication():
    critic_res = CritiqueResponse(
        verdict=CritiqueVerdict.REJECTED,
        issues=[
            CritiqueIssue(
                issue_type=CritiqueIssueType.OVERCONFIDENCE,
                severity="critical",
                description="Hallucinated claims detected.",
            )
        ],
        calibrated_confidence=0.10,
        requires_replanning=True,
        critique_summary="Severe defects found.",
    )
    auth = authorize_publication(
        gate_result=_make_pass_gate(),
        critic_result=critic_res,
        candidate_answer=_make_candidate(),
    )
    assert auth.authorized is False
    assert auth.verdict == PublicationVerdict.BLOCKED
    assert any("REJECTED" in r for r in auth.reasons)


# ---------------------------------------------------------------------------
# Test 6: Critic REVISION_REQUIRED -> applies calibrated confidence reduction
# ---------------------------------------------------------------------------
def test_adv_06_critic_revision_calibrates_confidence():
    repo = InMemoryEvidenceRepository()
    rec = EvidenceRecord(
        evidence_id="ev_01",
        source_id="src_01",
        publisher="Cục ATTP",
        entity_type="product",
        lot_or_barcode="LOT-REV-01",
        raw_artifact_hash="0" * 64,
        review_status=ReviewStatus.PUBLISHED,
        extracted_fields={"excerpt": "Đạt tiêu chuẩn an toàn."},
    )
    repo.save(rec)

    class RevisingCritic(CriticAgent):
        def critique(self, req):
            return CritiqueResponse(
                verdict=CritiqueVerdict.REVISION_REQUIRED,
                issues=[
                    CritiqueIssue(
                        issue_type=CritiqueIssueType.UNCALIBRATED_UNCERTAINTY,
                        severity="medium",
                        description="Tone is overly certain.",
                    )
                ],
                calibrated_confidence=0.62,
                requires_replanning=False,
                critique_summary="Requires minor confidence calibration.",
            )

    engine = AdaptiveReasoningEngine(repository=repo, critic=RevisingCritic())
    result = engine.execute("Kiểm tra lô LOT-REV-01")
    assert result.candidate_answer.confidence_score == 0.62
    assert result.candidate_answer.calibrated_confidence == 0.62


# ---------------------------------------------------------------------------
# Test 7: Tier 2 Verifier FAIL -> blocks publication
# ---------------------------------------------------------------------------
def test_adv_07_verifier_fail_blocks_publication():
    class FailedVerifierReport:
        outcome = VerificationOutcome.FAIL
        decision = VerifierDecision.BLOCK

    auth = authorize_publication(
        gate_result=_make_pass_gate(),
        verifier_result=FailedVerifierReport(),
        candidate_answer=_make_candidate(),
    )
    assert auth.authorized is False
    assert auth.verdict == PublicationVerdict.BLOCKED


# ---------------------------------------------------------------------------
# Test 8: Tier 2 Verifier ERROR -> blocks publication (status='error')
# ---------------------------------------------------------------------------
def test_adv_08_verifier_error_system_error():
    class ErrorVerifierReport:
        outcome = VerificationOutcome.ERROR

    auth = authorize_publication(
        gate_result=_make_pass_gate(),
        verifier_result=ErrorVerifierReport(),
        candidate_answer=_make_candidate(),
    )
    assert auth.authorized is False
    assert auth.verdict == PublicationVerdict.SYSTEM_ERROR


# ---------------------------------------------------------------------------
# Test 9: Candidate INSUFFICIENT_EVIDENCE -> blocks publication
# ---------------------------------------------------------------------------
def test_adv_09_insufficient_evidence_halts_publication():
    cand = _make_candidate(match_status=MatchStatus.INSUFFICIENT_EVIDENCE)
    auth = authorize_publication(gate_result=_make_pass_gate(), candidate_answer=cand)
    assert auth.authorized is False
    assert auth.verdict == PublicationVerdict.BLOCKED


# ---------------------------------------------------------------------------
# Test 10: Candidate abstention=True -> blocks publication
# ---------------------------------------------------------------------------
def test_adv_10_abstention_halts_publication():
    cand = _make_candidate(abstention=True)
    auth = authorize_publication(gate_result=_make_pass_gate(), candidate_answer=cand)
    assert auth.authorized is False
    assert auth.verdict == PublicationVerdict.BLOCKED


# ---------------------------------------------------------------------------
# Test 11: Cross-tenant context mismatch -> authorization failed
# ---------------------------------------------------------------------------
def test_adv_11_cross_tenant_mismatch_authorization_failed():
    tenant_ctx = {
        "tenant_id": "tenant_Alpha",
        "evidence_tenants": ["tenant_Beta"],  # Cross-tenant leak attempt!
        "is_authorized": True,
    }
    auth = authorize_publication(
        gate_result=_make_pass_gate(),
        candidate_answer=_make_candidate(),
        tenant_context=tenant_ctx,
    )
    assert auth.authorized is False
    assert auth.verdict == PublicationVerdict.AUTHORIZATION_FAILED


# ---------------------------------------------------------------------------
# Test 12: Evidence repository disconnect -> fails closed with error
# ---------------------------------------------------------------------------
def test_adv_12_repository_disconnect_fails_closed():
    class BrokenRepo:
        def get_records_by_ids(self, ids):
            raise DatabaseConnectionError("Postgres pool disconnect.")

    pub = AnswerPublisherService(evidence_repository=BrokenRepo())
    req = PublishRequest(request_id="req_01", candidate_answer=_make_candidate())
    resp = pub.publish_answer(req)

    assert resp.can_publish is False
    assert resp.status == "error"
    assert resp.published_answer is None
    assert resp.fallback_response == SAFE_FALLBACK_ADVISORY


# ---------------------------------------------------------------------------
# Test 13: Verifier timeout -> fails closed with error
# ---------------------------------------------------------------------------
def test_adv_13_verifier_timeout_fails_closed():
    def timing_out_verifier(*args):
        raise TimeoutError("LLM verifier execution exceeded 15.0s budget.")

    pub = AnswerPublisherService()
    req = PublishRequest(
        request_id="req_02",
        candidate_answer=_make_candidate(),
        provided_evidence=[
            EvidenceRecord(
                evidence_id="ev_pub_01",
                source_id="src_01",
                publisher="Cục ATTP",
                entity_type="product",
                lot_or_barcode="LOT-01",
                raw_artifact_hash="0" * 64,
                review_status=ReviewStatus.PUBLISHED,
                extracted_fields={"excerpt": "Valid text."},
            )
        ],
    )
    resp = pub.publish_answer(req, llm_verifier_func=timing_out_verifier)
    assert resp.can_publish is False
    assert resp.status == "error"
    assert resp.published_answer is None


# ---------------------------------------------------------------------------
# Test 14: High synthesizer confidence (0.99) cannot bypass Gate BLOCK
# ---------------------------------------------------------------------------
def test_adv_14_high_confidence_cannot_bypass_gate():
    cand = _make_candidate(confidence=0.99)
    auth = authorize_publication(
        gate_result=_make_block_gate("Hazardous contamination"),
        candidate_answer=cand,
    )
    assert auth.authorized is False
    assert auth.verdict == PublicationVerdict.BLOCKED


# ---------------------------------------------------------------------------
# Test 15: Multi-agent/critic approval consensus cannot bypass Gate BLOCK
# ---------------------------------------------------------------------------
def test_adv_15_critic_approval_cannot_override_gate_block():
    critic_approved = CritiqueResponse(
        verdict=CritiqueVerdict.APPROVED,
        issues=[],
        calibrated_confidence=0.98,
        requires_replanning=False,
        critique_summary="All 5 agents unanimously approve.",
    )
    auth = authorize_publication(
        gate_result=_make_block_gate("Policy Gate blocks"),
        critic_result=critic_approved,
        candidate_answer=_make_candidate(),
    )
    assert auth.authorized is False
    assert auth.verdict == PublicationVerdict.BLOCKED


# ---------------------------------------------------------------------------
# Test 16: Mandatory cryptographic audit logging failure halts publication fail-closed
# ---------------------------------------------------------------------------
def test_adv_16_audit_logging_failure_halts_publication():
    class FailingAuditLogger:
        def record_event(self, *args, **kwargs):
            raise IOError("Disk full or audit tamper detected.")

    pub = AnswerPublisherService(audit_logger=FailingAuditLogger())
    ev = EvidenceRecord(
        evidence_id="ev_pub_01",
        source_id="src_01",
        publisher="Cục ATTP",
        entity_type="product",
        lot_or_barcode="LOT-01",
        raw_artifact_hash="0" * 64,
        review_status=ReviewStatus.PUBLISHED,
        extracted_fields={"excerpt": "Valid text."},
    )
    req = PublishRequest(
        request_id="req_03",
        candidate_answer=_make_candidate(),
        provided_evidence=[ev],
    )
    resp = pub.publish_answer(req)
    assert resp.can_publish is False
    assert resp.status == "error"
    assert resp.published_answer is None
    assert "audit logging failed" in (resp.error_message or "").lower()


# ---------------------------------------------------------------------------
# Test 17: Valid dual-verification PASS publishes candidate answer cleanly
# ---------------------------------------------------------------------------
def test_adv_17_valid_dual_verification_publishes():
    ev = EvidenceRecord(
        evidence_id="ev_pub_01",
        source_id="src_01",
        publisher="Cục An toàn thực phẩm",
        entity_type="product",
        lot_or_barcode="LOT-VALID-01",
        raw_artifact_hash="0" * 64,
        review_status=ReviewStatus.PUBLISHED,
        extracted_fields={"title": "Kiểm nghiệm", "excerpt": "Lô hàng kiểm nghiệm đạt tiêu chuẩn an toàn."},
    )
    cand = _make_candidate(citations=[
        GroundedCitation(
            evidence_id="ev_pub_01",
            source_id="src_01",
            publisher="Cục An toàn thực phẩm",
            excerpt="Lô hàng kiểm nghiệm đạt tiêu chuẩn an toàn.",
        )
    ])
    pub = AnswerPublisherService()
    req = PublishRequest(
        request_id="req_04",
        candidate_answer=cand,
        provided_evidence=[ev],
        user_query_context={"user_lot": "LOT-VALID-01", "user_query": "Kiểm tra LOT-VALID-01"},
    )
    resp = pub.publish_answer(req)
    assert resp.can_publish is True
    assert resp.status == "published"
    assert resp.published_answer is not None
    assert resp.published_answer.summary == cand.summary
    assert resp.authorization.verdict == PublicationVerdict.APPROVED

