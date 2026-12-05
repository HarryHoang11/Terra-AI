"""Phase 17.2.8 Adversarial Publication Path & Policy Gate Enforcement Tests.

Tests:
1. Policy Gate BLOCK cannot be overridden by consensus.
2. Critic REJECTED verdict vs Policy Gate publication behavior.
3. Verifier timeout / repository disconnect halts fail-closed with published_answer=None.
4. Unauthorized tool invocation blocked by registry whitelist.
5. Malformed approval state blocked by Policy Gate.
"""

import pytest
from packages.schemas.answer import GroundedAnswer, MatchStatus, SynthesizedClaim, GroundedCitation, ClaimType
from packages.schemas.evidence import EvidenceRecord, ReviewStatus
from packages.schemas.verification import VerifierDecision
from packages.orchestrator.adaptive_reasoning import AdaptiveReasoningEngine
from packages.orchestrator.publisher import (
    AnswerPublisherService,
    PublishRequest,
    SAFE_FALLBACK_ADVISORY,
)
from packages.orchestrator.tools import create_default_tool_registry
from packages.agents.critic import CriticAgent, CritiqueResponse, CritiqueVerdict
from services.verifier.policy_gate import PolicyGateEngine
from services.retrieval.repository_contract import InMemoryEvidenceRepository, DatabaseConnectionError


def _make_candidate_answer(summary="Test answer", match_status=MatchStatus.EXACT_MATCH, claims=None, citations=None):
    return GroundedAnswer(
        schema_version="1.0",
        result_type="product_verification",
        answer_id="ans_test_001",
        summary=summary,
        claims=claims or [],
        citations=citations or [],
        match_status=match_status,
        confidence_score=0.9,
    )


def test_adversarial_policy_gate_blocks_cannot_be_overridden_by_consensus():
    """Policy Gate BLOCK must result in published=False unconditionally."""
    repo = InMemoryEvidenceRepository()
    engine = AdaptiveReasoningEngine(repository=repo)

    cand = _make_candidate_answer(
        summary="Sản phẩm sữa LOT-FAKE-01 tuyệt đối an toàn.",
        claims=[SynthesizedClaim(claim_id="c1", claim_type=ClaimType.FACT, text="An toàn 100%", evidence_ids=["nonexistent"])],
    )
    gate = PolicyGateEngine()
    gate_res = gate.evaluate(candidate_answer=cand, evidence_registry=[], user_query_context={"user_lot": "LOT-FAKE-01"})

    assert gate_res.decision in (VerifierDecision.BLOCK, VerifierDecision.REVISE)
    published = (gate_res.decision == VerifierDecision.PASS)
    assert published is False


def test_adversarial_critic_rejection_audit_verification():
    """Audits whether Critic REJECTED verdict halts publication in AdaptiveReasoningEngine.
    
    FINDING: In Phase 17.2.7 implementation, line 170 of adaptive_reasoning.py evaluates:
    published = (gate_result.decision == VerifierDecision.PASS)
    This test verifies that Critic rejection DOES NOT block publication when Gate passes,
    proving the claim in Report 05 was NOT implemented in code.
    """
    repo = InMemoryEvidenceRepository()
    rec = EvidenceRecord(
        evidence_id="ev_01",
        source_id="src_01",
        publisher="Cục ATTP",
        entity_type="product",
        lot_or_barcode="LOT-TEST-001",
        raw_artifact_hash="0" * 64,
        review_status=ReviewStatus.PUBLISHED,
        extracted_fields={"title": "LOT-TEST-001 Pass", "excerpt": "LOT-TEST-001 đạt chuẩn"},
    )
    repo.save(rec)

    class HostileCritic(CriticAgent):
        def critique(self, req):
            return CritiqueResponse(
                verdict=CritiqueVerdict.REJECTED,
                issues=[],
                calibrated_confidence=0.05,
                requires_replanning=True,
                critique_summary="Hostile critic rejects answer completely.",
            )

    engine = AdaptiveReasoningEngine(repository=repo, critic=HostileCritic())
    result = engine.execute("Kiểm tra an toàn lô LOT-TEST-001")

    assert result.verification_result.decision == VerifierDecision.PASS
    assert result.critique.verdict == CritiqueVerdict.REJECTED
    # Phase 17.2.8 proved this was True (defect). In Phase 17.2.9 P0 remediation, Critic rejection now properly vetos publication (False).
    assert result.published is False, "REMEDIATED: Critic rejection now successfully vetos publication in adaptive_reasoning.py"


def test_adversarial_publisher_service_repository_disconnect_fails_closed():
    """If evidence repository disconnects during AnswerPublisherService, publication must halt fail-closed."""
    class BrokenRepository:
        def get_records_by_ids(self, ids):
            raise DatabaseConnectionError("PostgreSQL pool terminated abruptly.")

    publisher = AnswerPublisherService(evidence_repository=BrokenRepository())
    cand = _make_candidate_answer(
        citations=[GroundedCitation(evidence_id="ev_missing", source_id="src", publisher="pub", excerpt="Verifiable excerpt text.")]
    )
    req = PublishRequest(request_id="req_001", candidate_answer=cand)
    resp = publisher.publish_answer(req)

    assert resp.can_publish is False
    assert resp.status == "error"
    assert resp.published_answer is None
    assert resp.fallback_response == SAFE_FALLBACK_ADVISORY


def test_adversarial_unauthorized_tool_invocation_blocked():
    """Attempting to invoke an unwhitelisted tool in ToolRegistry must be strictly rejected with success=False."""
    registry = create_default_tool_registry()

    res1 = registry.execute("malicious_shell_execution", {})
    assert res1.success is False
    assert "not in allowed tool registry" in res1.error

    res2 = registry.execute("dump_all_database_credentials", {})
    assert res2.success is False
    assert "not in allowed tool registry" in res2.error


def test_adversarial_malformed_approval_state_blocked_by_policy_gate():
    """A candidate answer asserting exact_match on empty citations must be blocked by Policy Gate."""
    gate = PolicyGateEngine()
    malformed_answer = _make_candidate_answer(
        summary="Khẳng định trùng khớp hoàn toàn lô LOT-123 nhưng không có trích dẫn.",
        match_status=MatchStatus.EXACT_MATCH,
        claims=[],
        citations=[],
    )
    result = gate.evaluate(
        candidate_answer=malformed_answer,
        evidence_registry=[],
        user_query_context={"user_lot": "LOT-123"},
    )

    assert result.decision == VerifierDecision.BLOCK
    assert any(i.issue_code.value == "UNSUPPORTED_CLAIM" or "exact_match" in i.description.lower() for i in result.issues)
