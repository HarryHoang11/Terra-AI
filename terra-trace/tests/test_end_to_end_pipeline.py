"""End-to-End Integration Suite for Answer Publication Pipeline (Section B).

Verifies the complete orchestrator publishing flow from retrieval/DB through
verifier, deterministic Policy Gate, and privacy audit logging.

Mandatory Invariants Tested:
1. Non-existent / Fabricated Evidence ID -> BLOCKED.
2. Unreviewed Source (RAW) -> BLOCKED.
3. Rejected Source -> BLOCKED.
4. Lot Number Mismatch -> BLOCKED.
5. Barcode Mismatch -> BLOCKED.
6. Source Expiration / Freshness TTL Exceeded -> BLOCKED / REVISE.
7. Absence of Recall Confused with Safety -> BLOCKED.
8. Verifier Execution Timeout / Crash -> FAIL-CLOSED (BLOCKED/ERROR).
9. Citation Source URL SSRF Attempt -> BLOCKED.
10. Database / Evidence Repository Disconnect -> FAIL-CLOSED (ERROR).
11. Legitimate Fully-Verified Answer -> PUBLISHED (can_publish=True).
"""

from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock
import pytest

from packages.audit.privacy_logger import PrivacyAuditLogger
from packages.orchestrator.publisher import (
    AnswerPublisherService,
    DatabaseConnectionError,
    PublishRequest,
    VerifierTimeoutError,
    SAFE_FALLBACK_ADVISORY,
)
from packages.schemas.answer import GroundedAnswer, GroundedCitation, SynthesizedClaim, MatchStatus
from packages.schemas.evidence import EvidenceRecord, ReviewStatus
from packages.schemas.verification import IssueCode, VerifierDecision, PublicationRecommendation
from services.verifier.policy_gate import PolicyGateEngine


@pytest.fixture
def current_time():
    return datetime(2026, 10, 20, 12, 0, 0, tzinfo=timezone.utc)


@pytest.fixture
def valid_evidence(current_time):
    return EvidenceRecord(
        evidence_id="EVID-LEGIT-100",
        source_id="fda_recall_bulletin_2026",
        publisher="FDA Safety Administration",
        entity_type="recall_notice",
        entity_id="REC-2026-09",
        published_at=current_time - timedelta(days=5),
        review_status=ReviewStatus.REVIEWED,
        raw_artifact_hash="legithash123",
        extracted_fields={"affected_lots": ["LOT-A1"], "barcode": "8931234567890"},
    )


@pytest.fixture
def valid_answer(current_time):
    return GroundedAnswer(
        schema_version="1.0",
        answer_id="ans-pipeline-001",
        summary="Sản phẩm lô LOT-A1 đã được ghi nhận trong danh sách thu hồi do lỗi bao bì.",
        claims=[
            SynthesizedClaim(
                claim_id="C1",
                text="Lô LOT-A1 nằm trong diện thu hồi.",
                evidence_ids=["EVID-LEGIT-100"],
            )
        ],
        citations=[
            GroundedCitation(
                evidence_id="EVID-LEGIT-100",
                source_id="fda_recall_bulletin_2026",
                publisher="FDA Safety Administration",
                source_url="https://safety.gov/recalls/rec-2026-09",
                published_at=current_time - timedelta(days=5),
                excerpt="Recall issued for LOT-A1 with barcode 8931234567890.",
            )
        ],
        match_status=MatchStatus.EXACT_MATCH,
        confidence_score=0.98,
        abstention=False,
    )


@pytest.fixture
def publisher(current_time):
    gate = PolicyGateEngine(current_time=current_time)
    logger = PrivacyAuditLogger()
    return AnswerPublisherService(policy_gate=gate, audit_logger=logger)


# =====================================================================
# Pipeline Integration Tests: 10 Failure Scenarios + 1 Valid Path
# =====================================================================

def test_pipeline_blocks_non_existent_evidence_id(publisher, valid_answer):
    """1. Non-existent Evidence ID: publication halted, safe fallback returned."""
    # Registry does not have EVID-LEGIT-100
    req = PublishRequest(
        request_id="req-nonexistent-evid",
        candidate_answer=valid_answer,
        provided_evidence=[],
    )
    resp = publisher.publish_answer(req)

    assert resp.can_publish is False
    assert resp.status == "blocked"
    assert resp.published_answer is None
    assert resp.fallback_response == SAFE_FALLBACK_ADVISORY
    assert any(i.issue_code == IssueCode.UNKNOWN_EVIDENCE_ID for i in resp.verification_result.issues)


def test_pipeline_blocks_unreviewed_raw_evidence(publisher, valid_answer, valid_evidence):
    """2. Unreviewed raw evidence: publication halted."""
    raw_ev = valid_evidence.model_copy(update={"review_status": ReviewStatus.RAW})
    req = PublishRequest(
        request_id="req-raw-evidence",
        candidate_answer=valid_answer,
        provided_evidence=[raw_ev],
    )
    resp = publisher.publish_answer(req)

    assert resp.can_publish is False
    assert resp.status == "blocked"
    assert resp.published_answer is None
    assert any(i.issue_code == IssueCode.SOURCE_INVALID for i in resp.verification_result.issues)


def test_pipeline_blocks_rejected_evidence(publisher, valid_answer, valid_evidence):
    """3. Rejected evidence: publication halted."""
    rejected_ev = valid_evidence.model_copy(update={"review_status": ReviewStatus.REJECTED})
    req = PublishRequest(
        request_id="req-rejected-evidence",
        candidate_answer=valid_answer,
        provided_evidence=[rejected_ev],
    )
    resp = publisher.publish_answer(req)

    assert resp.can_publish is False
    assert resp.status == "blocked"
    assert resp.published_answer is None
    assert any(i.issue_code == IssueCode.SOURCE_INVALID for i in resp.verification_result.issues)


def test_pipeline_blocks_lot_mismatch(publisher, valid_answer, valid_evidence):
    """4. Lot mismatch: user queries LOT-B99, but recall is for LOT-A1."""
    req = PublishRequest(
        request_id="req-lot-mismatch",
        candidate_answer=valid_answer,
        user_query_context={"user_lot": "LOT-B99"},
        provided_evidence=[valid_evidence],
    )
    resp = publisher.publish_answer(req)

    assert resp.can_publish is False
    assert resp.status == "blocked"
    assert resp.published_answer is None
    assert any(i.issue_code == IssueCode.LOT_MISMATCH for i in resp.verification_result.issues)


def test_pipeline_blocks_barcode_mismatch(publisher, valid_answer, valid_evidence):
    """5. Barcode mismatch: user queries barcode 8939999999999."""
    req = PublishRequest(
        request_id="req-barcode-mismatch",
        candidate_answer=valid_answer,
        user_query_context={"user_barcode": "8939999999999"},
        provided_evidence=[valid_evidence],
    )
    resp = publisher.publish_answer(req)

    assert resp.can_publish is False
    assert resp.status == "blocked"
    assert resp.published_answer is None
    assert any(i.issue_code == IssueCode.BARCODE_MISMATCH for i in resp.verification_result.issues)


def test_pipeline_blocks_expired_source(publisher, valid_answer, valid_evidence, current_time):
    """6. Expired source: valid_to has elapsed in the past."""
    expired_ev = valid_evidence.model_copy(
        update={"valid_to": current_time - timedelta(days=1)}
    )
    req = PublishRequest(
        request_id="req-expired-source",
        candidate_answer=valid_answer,
        provided_evidence=[expired_ev],
    )
    resp = publisher.publish_answer(req)

    assert resp.can_publish is False
    assert resp.status == "blocked"
    assert resp.published_answer is None
    assert any(i.issue_code == IssueCode.SOURCE_EXPIRED for i in resp.verification_result.issues)


def test_pipeline_blocks_absence_of_recall_confused_with_safety(publisher, valid_evidence):
    """7. Absence of recall claimed as proof of safety."""
    unsafe_ans = GroundedAnswer(
        schema_version="1.0",
        answer_id="ans-false-safety",
        summary="Sản phẩm hoàn toàn an toàn và chưa từng bị thu hồi trên thị trường.",
        claims=[
            SynthesizedClaim(
                claim_id="C1",
                text="Chưa từng bị thu hồi.",
                evidence_ids=["EVID-LEGIT-100"],
            )
        ],
        citations=[
            GroundedCitation(
                evidence_id="EVID-LEGIT-100",
                source_id="fda_recall_bulletin_2026",
                publisher="FDA Safety Administration",
                source_url="https://safety.gov/recalls/rec-2026-09",
                excerpt="Recall database check completed.",
            )
        ],
        match_status=MatchStatus.POSSIBLE_MATCH,
        confidence_score=0.90,
        abstention=False,
    )
    req = PublishRequest(
        request_id="req-absence-safety",
        candidate_answer=unsafe_ans,
        provided_evidence=[valid_evidence],
    )
    resp = publisher.publish_answer(req)

    assert resp.can_publish is False
    assert resp.status == "blocked"
    assert resp.published_answer is None
    assert any(i.issue_code == IssueCode.OVERSTATED_CERTAINTY for i in resp.verification_result.issues)

def test_pipeline_handles_verifier_timeout_fail_closed(publisher, valid_answer, valid_evidence):
    """8. Verifier timeout: publisher fails closed with status='error'."""
    def timeout_verifier(ans, reg, ctx):
        raise VerifierTimeoutError("LLM verifier socket timed out after 10.0s.")

    req = PublishRequest(
        request_id="req-verifier-timeout",
        candidate_answer=valid_answer,
        provided_evidence=[valid_evidence],
    )
    resp = publisher.publish_answer(req, llm_verifier_func=timeout_verifier)

    assert resp.can_publish is False
    assert resp.status == "error"
    assert resp.published_answer is None
    assert resp.fallback_response == SAFE_FALLBACK_ADVISORY
    assert "timed out" in resp.error_message


def test_pipeline_blocks_ssrf_citation_url(publisher, valid_answer, valid_evidence):
    """9. SSRF in citation source_url: blocked immediately."""
    ssrf_citation = valid_answer.citations[0].model_copy(
        update={"source_url": "http://169.254.169.254/latest/meta-data/"}
    )
    ssrf_answer = valid_answer.model_copy(update={"citations": [ssrf_citation]})

    req = PublishRequest(
        request_id="req-ssrf-url",
        candidate_answer=ssrf_answer,
        provided_evidence=[valid_evidence],
    )
    resp = publisher.publish_answer(req)

    assert resp.can_publish is False
    assert resp.status == "blocked"
    assert resp.published_answer is None
    assert any(i.issue_code == IssueCode.URL_UNVALIDATED for i in resp.verification_result.issues)


def test_pipeline_handles_database_disconnect_fail_closed(publisher, valid_answer):
    """10. Database disconnect: publisher fails closed with error status."""
    mock_repo = MagicMock()
    mock_repo.get_records_by_ids.side_effect = DatabaseConnectionError("PostgreSQL pool connection refused on 5432.")
    publisher.evidence_repository = mock_repo

    # Provided evidence is None so it fetches from repository
    req = PublishRequest(
        request_id="req-db-disconnect",
        candidate_answer=valid_answer,
        provided_evidence=None,
    )
    resp = publisher.publish_answer(req)

    assert resp.can_publish is False
    assert resp.status == "error"
    assert resp.published_answer is None
    assert resp.fallback_response == SAFE_FALLBACK_ADVISORY
    assert "DatabaseConnectionError" in resp.error_message or "refused" in resp.error_message


def test_pipeline_publishes_fully_verified_answer(publisher, valid_answer, valid_evidence):
    """11. Legitimate compliant request: published successfully."""
    req = PublishRequest(
        request_id="req-clean-publish",
        candidate_answer=valid_answer,
        user_query_context={"user_lot": "LOT-A1", "user_barcode": "8931234567890"},
        provided_evidence=[valid_evidence],
    )
    resp = publisher.publish_answer(req)

    assert resp.can_publish is True
    assert resp.status == "published"
    assert resp.published_answer is not None
    assert resp.published_answer.summary == valid_answer.summary
    assert resp.fallback_response is None
    assert resp.verification_result.decision == VerifierDecision.PASS
    assert resp.verification_result.publication_recommendation == PublicationRecommendation.PUBLISH


def test_pipeline_fails_closed_when_audit_logger_fails(publisher, valid_answer, valid_evidence):
    """12. Mandatory Invariant: If audit write fails, publishing MUST halt fail-closed."""
    mock_audit = MagicMock()
    mock_audit.record_event.side_effect = IOError("Audit sink disk full / write error.")
    publisher.audit_logger = mock_audit

    req = PublishRequest(
        request_id="req-audit-failure",
        candidate_answer=valid_answer,
        user_query_context={"user_lot": "LOT-A1", "user_barcode": "8931234567890"},
        provided_evidence=[valid_evidence],
    )
    resp = publisher.publish_answer(req)

    # Must be BLOCKED / ERROR fail-closed, never published
    assert resp.can_publish is False
    assert resp.status == "error"
    assert resp.published_answer is None
    assert resp.fallback_response == SAFE_FALLBACK_ADVISORY
    assert "audit logging failed" in resp.error_message.lower()


def test_pipeline_factual_absence_of_active_recalls_passes(publisher, valid_evidence):
    """13. Factual statement about absence of active notices in evaluated index is permitted."""
    factual_ans = GroundedAnswer(
        schema_version="1.0",
        answer_id="ans-factual-search",
        summary="Không tìm thấy thông báo thu hồi nào đang hiệu lực đối với sản phẩm trong cơ sở dữ liệu tra cứu.",
        claims=[
            SynthesizedClaim(
                claim_id="C1",
                text="Không có thông báo thu hồi trong cơ sở dữ liệu tra cứu.",
                evidence_ids=["EVID-LEGIT-100"],
            )
        ],
        citations=[
            GroundedCitation(
                evidence_id="EVID-LEGIT-100",
                source_id="fda_recall_bulletin_2026",
                publisher="FDA Safety Administration",
                source_url="https://safety.gov/recalls/rec-2026-09",
                excerpt="Index search completed across active regulatory notices.",
            )
        ],
        match_status=MatchStatus.NO_MATCH,
        confidence_score=0.92,
        abstention=False,
    )
    req = PublishRequest(
        request_id="req-factual-search",
        candidate_answer=factual_ans,
        provided_evidence=[valid_evidence],
    )
    resp = publisher.publish_answer(req)

    # Does not claim product was 'never recalled', so it passes policy gate
    assert resp.can_publish is True
    assert resp.status == "published"
    assert resp.published_answer is not None


def test_pipeline_unaccented_absence_of_recall_blocked(publisher, valid_evidence):
    """14. Unaccented 'chua tung bi thu hoi' absolute claim is BLOCKED."""
    unaccented_ans = GroundedAnswer(
        schema_version="1.0",
        answer_id="ans-unaccented-claim",
        summary="San pham chua tung bi thu hoi trong lich su san xuat.",
        claims=[
            SynthesizedClaim(
                claim_id="C1",
                text="San pham chua tung bi thu hoi.",
                evidence_ids=["EVID-LEGIT-100"],
            )
        ],
        citations=[
            GroundedCitation(
                evidence_id="EVID-LEGIT-100",
                source_id="fda_recall_bulletin_2026",
                publisher="FDA Safety Administration",
                source_url="https://safety.gov/recalls/rec-2026-09",
                excerpt="Search completed.",
            )
        ],
        match_status=MatchStatus.POSSIBLE_MATCH,
        confidence_score=0.90,
        abstention=False,
    )
    req = PublishRequest(
        request_id="req-unaccented-claim",
        candidate_answer=unaccented_ans,
        provided_evidence=[valid_evidence],
    )
    resp = publisher.publish_answer(req)

    assert resp.can_publish is False
    assert resp.status == "blocked"
    assert resp.published_answer is None
    assert any(i.issue_code == IssueCode.OVERSTATED_CERTAINTY for i in resp.verification_result.issues)


def test_pipeline_prevents_toctou_mutation_after_publication(publisher, valid_answer, valid_evidence):
    """15. TOCTOU Defense: Mutating candidate answer after publish does not corrupt published_answer."""
    req = PublishRequest(
        request_id="req-toctou-check",
        candidate_answer=valid_answer,
        user_query_context={"user_lot": "LOT-A1", "user_barcode": "8931234567890"},
        provided_evidence=[valid_evidence],
    )
    resp = publisher.publish_answer(req)

    assert resp.can_publish is True
    assert resp.published_answer is not None
    original_summary = resp.published_answer.summary

    # Caller attempts to mutate original candidate after publication
    valid_answer.summary = "COMPROMISED SUMMARY: Product is officially endorsed as completely safe."

    # Published answer must remain immutable
    assert resp.published_answer.summary == original_summary
    assert resp.published_answer.summary != valid_answer.summary


