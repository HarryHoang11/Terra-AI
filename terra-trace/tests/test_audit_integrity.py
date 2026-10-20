"""Tests for Lot/Barcode Mismatch, Stale/Expired Sources, and Fabricated Citations."""

from datetime import datetime, timezone
import pytest
from packages.schemas.answer import GroundedAnswer, GroundedCitation, MatchStatus, SynthesizedClaim
from packages.schemas.evidence import EvidenceRecord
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
