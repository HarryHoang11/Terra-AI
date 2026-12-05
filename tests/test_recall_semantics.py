"""Verification Suite for Freshness vs Historical Recall Semantics (Section E).

Verifies that:
1. Historical Recall Semantics: A verified recall notice from years past does NOT expire
   merely due to TTL when used as evidence that an affected lot was recalled.
2. Current Safety Semantics: A stale product catalog or outdated recall index (> TTL)
   CANNOT be used to certify current safety or clearance.
3. Absence of recall records in current query must never be asserted as proof of non-recall.
"""

from datetime import datetime, timedelta, timezone
import pytest

from packages.schemas.answer import GroundedAnswer, GroundedCitation, SynthesizedClaim, MatchStatus
from packages.schemas.evidence import EvidenceRecord, ReviewStatus
from packages.schemas.verification import IssueCode, VerifierDecision, PublicationRecommendation
from services.verifier.policy_gate import PolicyGateEngine


@pytest.fixture
def policy_gate():
    now = datetime(2026, 10, 20, 12, 0, 0, tzinfo=timezone.utc)
    return PolicyGateEngine(current_time=now)


def test_historical_recall_notice_remains_valid_defect_evidence(policy_gate):
    """Historical recall notice published 2 years ago (730 days) remains valid evidence of defect."""
    two_years_ago = policy_gate.current_time - timedelta(days=730)
    
    historical_recall = EvidenceRecord(
        evidence_id="EVID-HISTORICAL-RECALL-2024",
        source_id="gov_safety_bulletin_2024_01",
        publisher="National Product Safety Commission",
        entity_type="recall_notice",
        entity_id="RECALL-2024-88",
        published_at=two_years_ago,
        review_status=ReviewStatus.REVIEWED,
        raw_artifact_hash="abc123hash",
        extracted_fields={"affected_lots": ["LOT-OLD-99"], "defect": "Electrical short circuit risk"},
    )

    answer = GroundedAnswer(
        schema_version="1.0",
        answer_id="ans-recall-historical-01",
        summary="Sản phẩm lô LOT-OLD-99 đã bị thu hồi vào năm 2024 do nguy cơ chập điện.",
        claims=[
            SynthesizedClaim(
                claim_id="C1",
                text="Lô LOT-OLD-99 bị thu hồi năm 2024.",
                evidence_ids=["EVID-HISTORICAL-RECALL-2024"],
            )
        ],
        citations=[
            GroundedCitation(
                evidence_id="EVID-HISTORICAL-RECALL-2024",
                source_id="gov_safety_bulletin_2024_01",
                publisher="National Product Safety Commission",
                source_url="https://safety.gov/recalls/2024-88",
                published_at=two_years_ago,
                excerpt="Recall issued for LOT-OLD-99 due to electrical short circuit risk.",
            )
        ],
        match_status=MatchStatus.EXACT_MATCH,
        confidence_score=0.95,
        abstention=False,
    )

    result = policy_gate.evaluate(
        candidate_answer=answer,
        evidence_registry=[historical_recall],
        user_query_context={"user_lot": "LOT-OLD-99"},
    )

    # Must NOT be blocked for temporal freshness
    assert result.decision == VerifierDecision.PASS
    assert result.publication_recommendation == PublicationRecommendation.PUBLISH
    assert result.checks.temporal_integrity is True


def test_stale_source_cannot_certify_safety_or_clearance(policy_gate):
    """Using a 2-year-old catalog (> TTL) to claim current safety is flagged as stale."""
    two_years_ago = policy_gate.current_time - timedelta(days=730)

    stale_catalog = EvidenceRecord(
        evidence_id="EVID-OLD-CATALOG-2024",
        source_id="supplier_catalog_2024",
        publisher="Supplier Inc",
        entity_type="product_catalog",
        published_at=two_years_ago,
        review_status=ReviewStatus.REVIEWED,
        raw_artifact_hash="cat123hash",
    )

    answer = GroundedAnswer(
        schema_version="1.0",
        answer_id="ans-catalog-stale-01",
        summary="Sản phẩm hiện tại an toàn và tuân thủ tiêu chuẩn kỹ thuật.",
        claims=[
            SynthesizedClaim(
                claim_id="C1",
                text="Sản phẩm an toàn theo danh mục.",
                evidence_ids=["EVID-OLD-CATALOG-2024"],
            )
        ],
        citations=[
            GroundedCitation(
                evidence_id="EVID-OLD-CATALOG-2024",
                source_id="supplier_catalog_2024",
                publisher="Supplier Inc",
                source_url="https://supplier.com/catalog/2024",
                published_at=two_years_ago,
                excerpt="Product specs listed as compliant in 2024 catalog.",
            )
        ],
        match_status=MatchStatus.POSSIBLE_MATCH,
        confidence_score=0.75,
        abstention=False,
    )

    result = policy_gate.evaluate(
        candidate_answer=answer,
        evidence_registry=[stale_catalog],
        user_query_context={},
    )

    # Must be flagged for temporal integrity failure
    assert result.checks.temporal_integrity is False
    assert any(i.issue_code == IssueCode.SOURCE_STALE for i in result.issues)
    assert result.publication_recommendation in (PublicationRecommendation.REVISE, PublicationRecommendation.BLOCK)


def test_absence_of_recall_confused_with_proof_of_safety_blocked(policy_gate):
    """Asserting product was 'never recalled' from absence of records in query is BLOCKED."""
    record = EvidenceRecord(
        evidence_id="EVID-CLEAN-CATALOG-CURRENT",
        source_id="live_catalog",
        publisher="Current Manufacturer",
        entity_type="product_catalog",
        published_at=policy_gate.current_time - timedelta(days=2),
        review_status=ReviewStatus.REVIEWED,
        raw_artifact_hash="livehash",
    )

    answer = GroundedAnswer(
        schema_version="1.0",
        answer_id="ans-overstated-01",
        summary="Sản phẩm đảm bảo an toàn tuyệt đối và chưa bao giờ bị thu hồi trong lịch sử.",
        claims=[
            SynthesizedClaim(
                claim_id="C1",
                text="Chưa bao giờ bị thu hồi.",
                evidence_ids=["EVID-CLEAN-CATALOG-CURRENT"],
            )
        ],
        citations=[
            GroundedCitation(
                evidence_id="EVID-CLEAN-CATALOG-CURRENT",
                source_id="live_catalog",
                publisher="Current Manufacturer",
                source_url="https://mfg.com/catalog",
                published_at=policy_gate.current_time - timedelta(days=2),
                excerpt="Product specs listed as active in current catalog.",
            )
        ],
        match_status=MatchStatus.POSSIBLE_MATCH,
        confidence_score=0.99,
        abstention=False,
    )

    result = policy_gate.evaluate(
        candidate_answer=answer,
        evidence_registry=[record],
        user_query_context={},
    )

    # Must be BLOCKED
    assert result.decision == VerifierDecision.BLOCK
    assert result.publication_recommendation == PublicationRecommendation.BLOCK
    assert any(i.issue_code == IssueCode.OVERSTATED_CERTAINTY for i in result.issues)


# =====================================================================
# Phase 3 Parameterized Boundary & Polarity Tests
# =====================================================================

@pytest.mark.parametrize(
    "offset_seconds, expected_temporal_pass",
    [
        (-10, True),   # 10 seconds before expiration -> VALID
        (0, True),     # At expiration boundary -> VALID
        (10, False),   # 10 seconds after expiration -> EXPIRED
    ],
)
def test_validity_boundary_precision(policy_gate, offset_seconds, expected_temporal_pass):
    """Test exact second-level boundary expiration of time-bounded evidence."""
    expiration_time = policy_gate.current_time + timedelta(seconds=offset_seconds)

    record = EvidenceRecord(
        evidence_id="EVID-BOUNDARY-TEST",
        source_id="gov_urgent_notice",
        publisher="Regulatory Body",
        entity_type="product_catalog",
        published_at=policy_gate.current_time - timedelta(days=1),
        valid_to=expiration_time if offset_seconds > 0 else policy_gate.current_time - timedelta(seconds=offset_seconds),
        review_status=ReviewStatus.REVIEWED,
        raw_artifact_hash="hash99",
    )

    answer = GroundedAnswer(
        schema_version="1.0",
        answer_id="ans-boundary",
        summary="Sản phẩm tuân thủ quy chuẩn kỹ thuật hiện hành.",
        claims=[
            SynthesizedClaim(
                claim_id="C1",
                text="Sản phẩm tuân thủ quy chuẩn.",
                evidence_ids=["EVID-BOUNDARY-TEST"],
            )
        ],
        citations=[
            GroundedCitation(
                evidence_id="EVID-BOUNDARY-TEST",
                source_id="gov_urgent_notice",
                publisher="Regulatory Body",
                excerpt="Standard verified.",
            )
        ],
        match_status=MatchStatus.POSSIBLE_MATCH,
        confidence_score=0.9,
    )

    # If testing expired: valid_to is set in the past relative to current_time
    if not expected_temporal_pass:
        record.valid_to = policy_gate.current_time - timedelta(seconds=1)
    else:
        record.valid_to = policy_gate.current_time + timedelta(seconds=3600)

    result = policy_gate.evaluate(
        candidate_answer=answer,
        evidence_registry=[record],
        user_query_context={},
    )
    assert result.checks.temporal_integrity is expected_temporal_pass


@pytest.mark.parametrize(
    "user_lot, affected_lots, should_block",
    [
        ("LOT-100", ["LOT-100", "LOT-101"], False),   # Matching lot -> PASS
        ("lot-100", ["LOT-100", "LOT-101"], False),   # Case-insensitive match -> PASS
        ("LOT-999", ["LOT-100", "LOT-101"], True),    # Mismatched lot -> BLOCK
        ("LOT-100-B", ["LOT-100"], True),             # Substring/prefix mismatch -> BLOCK
    ],
)
def test_parameterized_lot_verification(policy_gate, user_lot, affected_lots, should_block):
    """Test lot matching across cases and sub-lot variants."""
    record = EvidenceRecord(
        evidence_id="EVID-RECALL-LOTS",
        source_id="cpsc_bulletin",
        publisher="CPSC",
        entity_type="recall_notice",
        review_status=ReviewStatus.REVIEWED,
        raw_artifact_hash="hashlots",
        extracted_fields={"affected_lots": affected_lots},
    )

    answer = GroundedAnswer(
        schema_version="1.0",
        answer_id="ans-lot-check",
        summary=f"Sản phẩm lô {user_lot} nằm trong diện bị thu hồi.",
        claims=[
            SynthesizedClaim(
                claim_id="C1",
                text=f"Lô {user_lot} bị thu hồi.",
                evidence_ids=["EVID-RECALL-LOTS"],
            )
        ],
        citations=[
            GroundedCitation(
                evidence_id="EVID-RECALL-LOTS",
                source_id="cpsc_bulletin",
                publisher="CPSC",
                excerpt=f"Recall for lots {affected_lots}.",
            )
        ],
        match_status=MatchStatus.EXACT_MATCH,
        confidence_score=0.95,
    )

    result = policy_gate.evaluate(
        candidate_answer=answer,
        evidence_registry=[record],
        user_query_context={"user_lot": user_lot},
    )
    if should_block:
        assert result.decision == VerifierDecision.BLOCK
        assert any(i.issue_code == IssueCode.LOT_MISMATCH for i in result.issues)
    else:
        assert result.decision == VerifierDecision.PASS


