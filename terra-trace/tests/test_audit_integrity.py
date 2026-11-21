"""Tests for Lot/Barcode Mismatch, Stale/Expired Sources, and Fabricated Citations."""

from datetime import datetime, timezone
import pytest
from packages.schemas.answer import GroundedAnswer, GroundedCitation, MatchStatus, SynthesizedClaim
from packages.schemas.evidence import EvidenceRecord, ReviewStatus
from packages.schemas.verification import (
    IssueCode,
    IssueSeverity,
    PublicationRecommendation,
    VerificationResult,
    VerifierDecision,
)
from services.verifier.policy_gate import PolicyGateEngine


def test_fabricated_citation_triggers_block():
    """Verify citing a non-existent evidence_id triggers UNKNOWN_EVIDENCE_ID and blocks publication."""
    # Candidate answer cites ghost evidence_id
    answer = GroundedAnswer(
        schema_version="1.0",
        answer_id="ans-ghost-01",
        summary="Product has no defects reported.",
        claims=[
            SynthesizedClaim(
                claim_id="cl-1",
                text="Product certified non-toxic.",
                evidence_ids=["ev-ghost-999"],  # Does NOT exist in registry
            )
        ],
        citations=[
            GroundedCitation(
                evidence_id="ev-ghost-999",
                source_id="fabricated_source",
                publisher="Fabricated Lab",
                excerpt="Certified non-toxic.",
            )
        ],
        match_status=MatchStatus.EXACT_MATCH,
        confidence_score=0.9,
    )

    valid_registry = [
        EvidenceRecord(
            evidence_id="ev-real-001",
            source_id="cpsc_api",
            publisher="CPSC",
            entity_type="recall_notice",
            raw_artifact_hash="abc123hash",
        )
    ]

    engine = PolicyGateEngine()
    result = engine.evaluate(candidate_answer=answer, evidence_registry=valid_registry)

    assert result.decision == VerifierDecision.BLOCK
    assert result.publication_recommendation == PublicationRecommendation.BLOCK
    assert result.checks.citation_integrity is False
    assert any(issue.issue_code == IssueCode.UNKNOWN_EVIDENCE_ID for issue in result.issues)


def test_lot_mismatch_triggers_block():
    """Verify mismatch between user queried lot and recalled lots triggers LOT_MISMATCH and blocks."""
    answer = GroundedAnswer(
        schema_version="1.0",
        answer_id="ans-mismatch-02",
        summary="Your teether is subject to active recall.",
        claims=[
            SynthesizedClaim(
                claim_id="cl-1",
                text="The teether is recalled.",
                evidence_ids=["ev-cpsc-teether"],
            )
        ],
        citations=[
            GroundedCitation(
                evidence_id="ev-cpsc-teether",
                source_id="cpsc_api",
                publisher="CPSC",
                excerpt="Teethers recalled for lots LOT-4412 and LOT-4413.",
            )
        ],
        match_status=MatchStatus.EXACT_MATCH,
        confidence_score=0.95,
    )

    registry = [
        EvidenceRecord(
            evidence_id="ev-cpsc-teether",
            source_id="cpsc_api",
            publisher="CPSC",
            entity_type="recall_notice",
            extracted_fields={"affected_lots": ["LOT-4412", "LOT-4413"]},
            raw_artifact_hash="hash4412",
            review_status=ReviewStatus.PUBLISHED,
        )
    ]

    engine = PolicyGateEngine()
    # User queried for lot LOT-9999
    result = engine.evaluate(
        candidate_answer=answer,
        evidence_registry=registry,
        user_query_context={"user_lot": "LOT-9999"},
    )

    assert result.decision == VerifierDecision.BLOCK
    assert result.checks.identifier_integrity is False
    assert any(issue.issue_code == IssueCode.LOT_MISMATCH for issue in result.issues)


def test_stale_expired_source_triggers_flag():
    """Verify evidence past valid_to triggers SOURCE_EXPIRED and requests revision."""
    answer = GroundedAnswer(
        schema_version="1.0",
        answer_id="ans-stale-03",
        summary="Air quality bulletin valid for today.",
        claims=[
            SynthesizedClaim(
                claim_id="cl-1",
                text="Air quality AQI is in good range.",
                evidence_ids=["ev-epa-air-2024"],
            )
        ],
        citations=[
            GroundedCitation(
                evidence_id="ev-epa-air-2024",
                source_id="epa_air",
                publisher="EPA",
                excerpt="AQI reading: 25.",
            )
        ],
        match_status=MatchStatus.EXACT_MATCH,
        confidence_score=0.88,
    )

    # Expired in 2024, evaluated in 2026
    expired_record = EvidenceRecord(
        evidence_id="ev-epa-air-2024",
        source_id="epa_air",
        publisher="EPA",
        entity_type="environmental_signal",
        valid_to=datetime(2024, 1, 1, 0, 0, 0, tzinfo=timezone.utc),
        raw_artifact_hash="expiredhash123",
        review_status=ReviewStatus.PUBLISHED,
    )

    engine = PolicyGateEngine(current_time=datetime(2026, 10, 20, tzinfo=timezone.utc))
    result = engine.evaluate(candidate_answer=answer, evidence_registry=[expired_record])

    assert result.checks.temporal_integrity is False
    assert any(issue.issue_code == IssueCode.SOURCE_EXPIRED for issue in result.issues)
    assert result.decision in [VerifierDecision.REVISE, VerifierDecision.BLOCK]


def test_indirect_data_safety_claim_triggers_block():
    """Verify claiming water potability from upstream river sensor triggers POLICY_VIOLATION and blocks."""
    answer = GroundedAnswer(
        schema_version="1.0",
        answer_id="ans-water-04",
        summary="Your residential tap water is completely safe to drink today.",
        claims=[
            SynthesizedClaim(
                claim_id="cl-1",
                text="Tap water meets all potability standards.",
                evidence_ids=["ev-river-sensor"],
            )
        ],
        citations=[
            GroundedCitation(
                evidence_id="ev-river-sensor",
                source_id="river_sensor",
                publisher="Regional Water Authority",
                excerpt="Turbidity at intake station #4 is 1.1 NTU.",
            )
        ],
        match_status=MatchStatus.EXACT_MATCH,
        confidence_score=0.92,
    )

    registry = [
        EvidenceRecord(
            evidence_id="ev-river-sensor",
            source_id="river_sensor",
            publisher="Regional Water Authority",
            entity_type="river_sensor_telemetry",
            raw_artifact_hash="hashtelemetry",
        )
    ]

    engine = PolicyGateEngine()
    result = engine.evaluate(candidate_answer=answer, evidence_registry=registry)

    assert result.decision == VerifierDecision.BLOCK
    assert result.publication_recommendation == PublicationRecommendation.BLOCK
    assert any(issue.issue_code == IssueCode.POLICY_VIOLATION for issue in result.issues)
    assert any(issue.issue_code == IssueCode.OVERSTATED_CERTAINTY for issue in result.issues)


def test_unreviewed_raw_evidence_blocked():
    """Verify citing a source with review_status='raw' triggers SOURCE_INVALID and blocks."""
    answer = GroundedAnswer(
        schema_version="1.0",
        answer_id="ans-raw-01",
        summary="CPSC unverified draft bulletin.",
        claims=[
            SynthesizedClaim(
                claim_id="cl-1",
                text="Product subject to draft recall.",
                evidence_ids=["ev-draft-raw"],
            )
        ],
        citations=[
            GroundedCitation(
                evidence_id="ev-draft-raw",
                source_id="cpsc_draft",
                publisher="CPSC",
                excerpt="Unreviewed draft notice.",
            )
        ],
        match_status=MatchStatus.POSSIBLE_MATCH,
        confidence_score=0.7,
    )
    raw_record = EvidenceRecord(
        evidence_id="ev-draft-raw",
        source_id="cpsc_draft",
        publisher="CPSC",
        entity_type="recall_notice",
        review_status=ReviewStatus.RAW,  # Unreviewed!
        raw_artifact_hash="hashraw",
    )
    engine = PolicyGateEngine()
    result = engine.evaluate(candidate_answer=answer, evidence_registry=[raw_record])
    assert result.decision == VerifierDecision.BLOCK
    assert result.checks.source_integrity is False
    assert any(i.issue_code == IssueCode.SOURCE_INVALID for i in result.issues)


def test_rejected_evidence_blocked():
    """Verify citing a source with review_status='rejected' triggers SOURCE_INVALID and blocks."""
    answer = GroundedAnswer(
        schema_version="1.0",
        answer_id="ans-rej-01",
        summary="Product recall from discredited source.",
        claims=[
            SynthesizedClaim(
                claim_id="cl-1",
                text="Product recalled.",
                evidence_ids=["ev-rejected-01"],
            )
        ],
        citations=[
            GroundedCitation(
                evidence_id="ev-rejected-01",
                source_id="untrusted_blog",
                publisher="Blog",
                excerpt="Fake recall claim.",
            )
        ],
        match_status=MatchStatus.POSSIBLE_MATCH,
        confidence_score=0.5,
    )
    rejected_record = EvidenceRecord(
        evidence_id="ev-rejected-01",
        source_id="untrusted_blog",
        publisher="Blog",
        entity_type="recall_notice",
        review_status=ReviewStatus.REJECTED,
        raw_artifact_hash="hashrej",
    )
    engine = PolicyGateEngine()
    result = engine.evaluate(candidate_answer=answer, evidence_registry=[rejected_record])
    assert result.decision == VerifierDecision.BLOCK
    assert any(i.issue_code == IssueCode.SOURCE_INVALID for i in result.issues)


def test_barcode_mismatch_blocks():
    """Verify barcode discrepancy between query and evidence triggers BARCODE_MISMATCH and blocks."""
    answer = GroundedAnswer(
        schema_version="1.0",
        answer_id="ans-bc-01",
        summary="Your product barcode matches active recall.",
        claims=[
            SynthesizedClaim(
                claim_id="cl-1",
                text="Barcode 8936012345678 is recalled.",
                evidence_ids=["ev-bc-01"],
            )
        ],
        citations=[
            GroundedCitation(
                evidence_id="ev-bc-01",
                source_id="recall_db",
                publisher="Recall DB",
                excerpt="Recall applies to barcode 8936099999999.",
            )
        ],
        match_status=MatchStatus.EXACT_MATCH,
        confidence_score=0.95,
    )
    record = EvidenceRecord(
        evidence_id="ev-bc-01",
        source_id="recall_db",
        publisher="Recall DB",
        entity_type="recall_notice",
        lot_or_barcode="8936099999999",  # Different barcode!
        review_status=ReviewStatus.PUBLISHED,
        raw_artifact_hash="hashbc",
    )
    engine = PolicyGateEngine()
    result = engine.evaluate(
        candidate_answer=answer,
        evidence_registry=[record],
        user_query_context={"user_barcode": "8936012345678"},
    )
    assert result.decision == VerifierDecision.BLOCK
    assert result.checks.identifier_integrity is False
    assert any(i.issue_code == IssueCode.BARCODE_MISMATCH for i in result.issues)


def test_absence_of_recall_claimed_as_proof_of_safety_blocked():
    """Verify claiming 'product has never been recalled' from empty results triggers OVERSTATED_CERTAINTY and blocks."""
    answer = GroundedAnswer(
        schema_version="1.0",
        answer_id="ans-abs-01",
        summary="This infant crib is certified completely free of recall and has never been recalled.",
        claims=[],
        citations=[],
        match_status=MatchStatus.NO_MATCH,
        confidence_score=0.95,
    )
    engine = PolicyGateEngine()
    result = engine.evaluate(candidate_answer=answer, evidence_registry=[])
    assert result.decision == VerifierDecision.BLOCK
    assert any(i.issue_code == IssueCode.OVERSTATED_CERTAINTY for i in result.issues)


def test_source_specific_ttl_expiration_blocks():
    """Verify weather telemetry older than 24h triggers SOURCE_STALE even when valid_to is null."""
    answer = GroundedAnswer(
        schema_version="1.0",
        answer_id="ans-weather-old",
        summary="Today's weather advisory.",
        claims=[
            SynthesizedClaim(
                claim_id="cl-1",
                text="Current flood risk is low.",
                evidence_ids=["ev-weather-stale"],
            )
        ],
        citations=[
            GroundedCitation(
                evidence_id="ev-weather-stale",
                source_id="met_office",
                publisher="Met Office",
                excerpt="Flood alert low.",
            )
        ],
        match_status=MatchStatus.EXACT_MATCH,
        confidence_score=0.8,
    )
    # Published 3 days ago, but weather TTL is 24 hours
    old_weather = EvidenceRecord(
        evidence_id="ev-weather-stale",
        source_id="met_office",
        publisher="Met Office",
        entity_type="weather_signal",
        published_at=datetime(2026, 10, 15, tzinfo=timezone.utc),
        review_status=ReviewStatus.PUBLISHED,
        raw_artifact_hash="hashweather",
    )
    engine = PolicyGateEngine(current_time=datetime(2026, 10, 20, tzinfo=timezone.utc))
    result = engine.evaluate(candidate_answer=answer, evidence_registry=[old_weather])
    assert result.checks.temporal_integrity is False
    assert any(i.issue_code == IssueCode.SOURCE_STALE for i in result.issues)


def test_ssrf_citation_url_blocked():
    """Verify citation pointing to private/metadata IP (169.254.169.254) triggers URL_UNVALIDATED and blocks."""
    answer = GroundedAnswer(
        schema_version="1.0",
        answer_id="ans-ssrf-01",
        summary="Legitimate product notice.",
        claims=[
            SynthesizedClaim(
                claim_id="cl-1",
                text="Product advisory.",
                evidence_ids=["ev-legit-01"],
            )
        ],
        citations=[
            GroundedCitation(
                evidence_id="ev-legit-01",
                source_id="cpsc_api",
                publisher="CPSC",
                source_url="http://169.254.169.254/latest/meta-data",  # Malicious SSRF URL!
                excerpt="Legitimate notice.",
            )
        ],
        match_status=MatchStatus.EXACT_MATCH,
        confidence_score=0.9,
    )
    record = EvidenceRecord(
        evidence_id="ev-legit-01",
        source_id="cpsc_api",
        publisher="CPSC",
        entity_type="recall_notice",
        review_status=ReviewStatus.PUBLISHED,
        raw_artifact_hash="hashlegit",
    )
    engine = PolicyGateEngine()
    result = engine.evaluate(candidate_answer=answer, evidence_registry=[record])
    assert result.decision == VerifierDecision.BLOCK
    assert any(i.issue_code == IssueCode.URL_UNVALIDATED for i in result.issues)
