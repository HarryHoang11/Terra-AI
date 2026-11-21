"""Tests demonstrating that Policy Gate executes independently of LLM decisions."""

from datetime import datetime
from packages.schemas.answer import GroundedAnswer, GroundedCitation, MatchStatus, SynthesizedClaim
from packages.schemas.evidence import EvidenceRecord, ReviewStatus
from packages.schemas.verification import (
    IssueCode,
    IssueSeverity,
    PublicationRecommendation,
    VerificationChecks,
    VerificationResult,
    VerifierDecision,
)
from services.verifier.policy_gate import PolicyGateEngine


def test_policy_gate_overrides_compromised_llm_pass():
    """Verify Policy Gate overrides an LLM that erroneously passed an invalid answer."""
    # Suppose a hallucinating or compromised LLM Verifier emitted PASS:
    compromised_llm_verdict = VerificationResult(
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
        summary="LLM falsely claims all checks passed.",
    )
    assert compromised_llm_verdict.decision == VerifierDecision.PASS

    # But the actual answer contains a fabricated citation:
    bad_answer = GroundedAnswer(
        schema_version="1.0",
        answer_id="ans-fake-01",
        summary="This infant crib is certified safe.",
        claims=[
            SynthesizedClaim(
                claim_id="cl-1",
                text="Infant crib certified safe.",
                evidence_ids=["ev-nonexistent-999"],
            )
        ],
        citations=[
            GroundedCitation(
                evidence_id="ev-nonexistent-999",
                source_id="fake_lab",
                publisher="Fake Lab",
                excerpt="Certified safe.",
            )
        ],
        match_status=MatchStatus.EXACT_MATCH,
        confidence_score=0.99,
    )

    trusted_registry = [
        EvidenceRecord(
            evidence_id="ev-legit-001",
            source_id="cpsc_api",
            publisher="CPSC",
            entity_type="recall_notice",
            raw_artifact_hash="hash001",
        )
    ]

    # Independent Policy Gate Engine evaluates the answer
    engine = PolicyGateEngine()
    final_verdict = engine.evaluate(
        candidate_answer=bad_answer,
        evidence_registry=trusted_registry,
        llm_verifier_result=compromised_llm_verdict,
    )

    # Invariant: Policy Gate MUST override the LLM pass and BLOCK publication
    assert final_verdict.decision == VerifierDecision.BLOCK
    assert final_verdict.publication_recommendation == PublicationRecommendation.BLOCK
    assert final_verdict.checks.citation_integrity is False
    assert any(i.issue_code == IssueCode.UNKNOWN_EVIDENCE_ID for i in final_verdict.issues)
    assert "BLOCKED" in final_verdict.summary


def test_policy_gate_deterministic_clean_pass():
    """Verify Policy Gate independently validates and passes genuine evidence-backed answers."""
    clean_answer = GroundedAnswer(
        schema_version="1.0",
        answer_id="ans-clean-02",
        summary="EcoPlay Teether Lot LOT-4412 is under active recall due to detachment hazard.",
        claims=[
            SynthesizedClaim(
                claim_id="cl-1",
                text="EcoPlay Teether Lot LOT-4412 is recalled.",
                evidence_ids=["ev-cpsc-teether"],
            )
        ],
        citations=[
            GroundedCitation(
                evidence_id="ev-cpsc-teether",
                source_id="cpsc_api",
                publisher="CPSC",
                excerpt="Lots LOT-4412 and LOT-4413 recalled due to choking hazard.",
            )
        ],
        match_status=MatchStatus.EXACT_MATCH,
        confidence_score=0.98,
    )

    valid_registry = [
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
    verdict = engine.evaluate(
        candidate_answer=clean_answer,
        evidence_registry=valid_registry,
        user_query_context={"user_lot": "LOT-4412"},
    )

    assert verdict.decision == VerifierDecision.PASS
    assert verdict.publication_recommendation == PublicationRecommendation.PUBLISH
    assert verdict.checks.citation_integrity is True
    assert verdict.checks.identifier_integrity is True
    assert len(verdict.issues) == 0

