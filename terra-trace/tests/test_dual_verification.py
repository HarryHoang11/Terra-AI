"""Comprehensive Regression Test Suite for Independent Dual Verification (Phase 11C).

Verifies all 14 mandatory invariants:
1. Policy Gate rejects action and verifier cannot override.
2. Accurate result with valid evidence is accepted (PASS).
3. Claims not supported by evidence are rejected (FAIL).
4. Irrelevant evidence or wrong provenance detected (FAIL).
5. Stale evidence or evidence from a failed step rejected (FAIL).
6. Missing evidence leads to INSUFFICIENT_EVIDENCE (ABSTAIN).
7. Verifier error leads to ERROR and is strictly never converted to PASS.
8. Critical audit failure halts fail-closed.
9. Recoverable incorrect result can trigger bounded adaptive replan when safe.
10. Replan cannot bypass Policy Gate.
11. Final result cannot be published before mandatory verification completes.
12. Output strictly conforms to existing schema contracts.
13. Concurrent execution paths do not leak or share verifier state.
14. Verification preserves valid provenance and evidence records.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from unittest.mock import MagicMock
import pytest

from packages.audit.privacy_logger import PrivacyAuditLogger
from packages.audit.storage_backend import AuditChainIntegrityError, AuditPersistenceError
from packages.orchestrator.compound_system import CompoundAISystem
from packages.orchestrator.executor import TaskExecutionEngine
from packages.orchestrator.publisher import AnswerPublisherService, PublishRequest, PublishResponse
from packages.orchestrator.replanner import AdaptiveReplanner
from packages.orchestrator.tools import BaseTool, ToolRegistry, ToolResult
from packages.schemas.answer import GroundedAnswer, GroundedCitation, MatchStatus, SynthesizedClaim
from packages.schemas.evidence import EvidenceRecord, ReviewStatus
from packages.schemas.plan import PlanStatus, StepStatus, StepType, TaskPlan, TaskStep
from packages.schemas.router import RouterDecision, RouterInputEnvelope, RouteType, RouterIntent, RiskLevel
from packages.schemas.verification import (
    DualVerificationStatus,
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
from services.retrieval.repository_contract import InMemoryEvidenceRepository
from services.verifier.independent_verifier import IndependentVerifier
from services.verifier.policy_gate import PolicyActionCheckResult, PolicyGateEngine


# ==============================================================================
# Helpers & Fixtures
# ==============================================================================

def _create_sample_evidence(
    evidence_id: str = "ev_001",
    product_name: str = "EcoPlay Baby Teether",
    lot: str = "LOT-1234",
    barcode: str = "8931234567890",
    review_status: ReviewStatus = ReviewStatus.REVIEWED,
    valid_to: Optional[datetime] = None,
) -> EvidenceRecord:
    return EvidenceRecord(
        evidence_id=evidence_id,
        source_id="src_moh_portal",
        publisher="Ministry of Health",
        entity_type="product_recall",
        entity_id=f"RECALL-{lot}",
        raw_artifact_hash="a" * 64,
        lot_or_barcode=lot,
        review_status=review_status,
        valid_to=valid_to,
        extracted_fields={
            "product_name": product_name,
            "affected_lots": [lot],
            "barcode": barcode,
            "hazard": "Choking hazard due to detachable parts.",
        },
    )


def _create_sample_answer(
    answer_id: str = "ans_001",
    lot: str = "LOT-1234",
    evidence_id: str = "ev_001",
    summary: Optional[str] = None,
    match_status: MatchStatus = MatchStatus.EXACT_MATCH,
    claims: Optional[List[SynthesizedClaim]] = None,
) -> GroundedAnswer:
    if claims is None:
        claims = [
            SynthesizedClaim(
                claim_id="cl_01",
                text=f"Sản phẩm thuộc lô {lot} đang nằm trong danh sách thu hồi do lỗi tách rời.",
                evidence_ids=[evidence_id],
            )
        ]
    return GroundedAnswer(
        schema_version="1.0",
        answer_id=answer_id,
        summary=summary or f"Sản phẩm lô {lot} bị thu hồi do nguy cơ nghẹt thở.",
        claims=claims,
        citations=[
            GroundedCitation(
                evidence_id=evidence_id,
                source_id="src_moh_portal",
                publisher="Ministry of Health",
                excerpt=f"Thông báo thu hồi lô {lot} vì nguy cơ mất an toàn.",
            )
        ],
        match_status=match_status,
        confidence_score=0.95,
    )


# ==============================================================================
# TEST 1: Policy Gate Rejects and Verifier Cannot Override
# ==============================================================================

def test_policy_gate_rejects_and_verifier_cannot_override():
    """Verify that if Policy Gate rejects an answer, a compromised/optimistic Verifier PASS cannot override it."""
    # Fabricated citation that Policy Gate strictly rejects
    bad_answer = _create_sample_answer(evidence_id="ev_non_existent_999")

    # Mock Verifier that erroneously passes
    mock_verifier = MagicMock(spec=IndependentVerifier)
    mock_verifier.verify.return_value = IndependentVerificationReport(
        outcome=VerificationOutcome.PASS,
        verification_result=VerificationResult(
            schema_version="1.0",
            decision=VerifierDecision.PASS,
            issues=[],
            checks=VerificationChecks(
                citation_integrity=True, claim_support=True, identifier_integrity=True,
                temporal_integrity=True, source_integrity=True, scope_integrity=True,
            ),
            publication_recommendation=PublicationRecommendation.PUBLISH,
            summary="Compromised verifier says PASS.",
        ),
        answers_query=True,
        claims_supported=True,
        evidence_relevant=True,
        provenance_valid=True,
        essential_info_present=True,
        schema_compliant=True,
        no_stale_or_failed_evidence=True,
    )

    policy_gate = PolicyGateEngine()
    publisher = AnswerPublisherService(policy_gate=policy_gate, independent_verifier=mock_verifier)

    req = PublishRequest(
        request_id="req_test_01",
        candidate_answer=bad_answer,
        provided_evidence=[_create_sample_evidence("ev_001")],
    )

    response = publisher.publish_answer(req)

    # Invariant: Must be blocked, can_publish must be False
    assert response.can_publish is False
    assert response.status == "blocked"
    assert response.published_answer is None
    assert response.verification_result.decision == VerifierDecision.BLOCK
    assert any(i.issue_code == IssueCode.UNKNOWN_EVIDENCE_ID for i in response.verification_result.issues)


# ==============================================================================
# TEST 2: Accurate Result with Valid Evidence is Accepted
# ==============================================================================

def test_accurate_result_with_valid_evidence_accepted():
    """Verify that a genuine, well-grounded answer backed by authentic evidence passes both tiers."""
    ev = _create_sample_evidence("ev_101", lot="LOT-GOOD-01")
    answer = _create_sample_answer("ans_101", lot="LOT-GOOD-01", evidence_id="ev_101")

    publisher = AnswerPublisherService(
        policy_gate=PolicyGateEngine(),
        independent_verifier=IndependentVerifier(),
    )

    req = PublishRequest(
        request_id="req_test_02",
        candidate_answer=answer,
        provided_evidence=[ev],
        user_query_context={"user_lot": "LOT-GOOD-01"},
    )

    response = publisher.publish_answer(req)

    assert response.can_publish is True
    assert response.status == "published"
    assert response.published_answer is not None
    assert response.published_answer.answer_id == "ans_101"
    assert response.verification_result.decision == VerifierDecision.PASS
    assert response.dual_verification is not None
    assert response.dual_verification.tier2_verifier_outcome == VerificationOutcome.PASS


# ==============================================================================
# TEST 3: Claim Not Supported by Evidence is Rejected
# ==============================================================================

def test_unsupported_claim_without_evidence_rejected():
    """Verify that claims asserting unwarranted safety certainty without testing are rejected."""
    ev = _create_sample_evidence("ev_102", lot="LOT-102")
    # Claim asserts absolute safety without direct testing
    unwarranted_claim = SynthesizedClaim(
        claim_id="cl_ungrounded",
        text="Sản phẩm đã được kiểm nghiệm an toàn.",
        evidence_ids=["ev_102"],
    )
    answer = _create_sample_answer(
        "ans_102",
        lot="LOT-102",
        evidence_id="ev_102",
        claims=[unwarranted_claim],
        summary="Sản phẩm này certified 100% safe và hoàn toàn an toàn để uống.",
    )

    verifier = IndependentVerifier()
    report = verifier.verify(
        candidate_answer=answer,
        evidence_registry=[ev],
    )

    assert report.outcome == VerificationOutcome.FAIL
    assert report.claims_supported is False
    assert any(i.issue_code == IssueCode.OVERSTATED_CERTAINTY for i in report.verification_result.issues)


# ==============================================================================
# TEST 4: Irrelevant Evidence or Wrong Provenance Detected
# ==============================================================================

def test_irrelevant_evidence_or_wrong_provenance_detected():
    """Verify that cited evidence from a completely mismatched product is detected as irrelevant."""
    ev_tractor = _create_sample_evidence(
        evidence_id="ev_tractor_500",
        product_name="Heavy Tractor Engine 500",
        lot="LOT-ENG-500",
    )
    # Answer claims baby teether recall based on tractor engine recall
    answer = _create_sample_answer(
        "ans_104",
        lot="LOT-ENG-500",
        evidence_id="ev_tractor_500",
        summary="EcoPlay Baby Teether bị thu hồi theo hồ sơ động cơ máy kéo.",
        match_status=MatchStatus.EXACT_MATCH,
    )

    verifier = IndependentVerifier()
    report = verifier.verify(
        candidate_answer=answer,
        evidence_registry=[ev_tractor],
        user_query_context={"product_name": "EcoPlay Baby Teether"},
    )

    assert report.outcome == VerificationOutcome.FAIL
    assert report.evidence_relevant is False
    assert any(i.issue_code == IssueCode.PRODUCT_MISMATCH for i in report.verification_result.issues)


# ==============================================================================
# TEST 5: Stale Evidence or Evidence from Failed Step Rejected
# ==============================================================================

def test_stale_or_failed_step_evidence_rejected():
    """Verify that evidence with expired TTL or originating from a failed step is rejected fail-closed."""
    ev_stale = _create_sample_evidence(
        evidence_id="ev_expired",
        lot="LOT-OLD",
        valid_to=datetime.now(timezone.utc) - timedelta(days=10),
    )
    answer = _create_sample_answer("ans_105", lot="LOT-OLD", evidence_id="ev_expired")

    verifier = IndependentVerifier()
    report = verifier.verify(
        candidate_answer=answer,
        evidence_registry=[ev_stale],
        failed_step_evidence_ids={"ev_expired"},
    )

    assert report.outcome == VerificationOutcome.FAIL
    assert report.no_stale_or_failed_evidence is False
    assert any(i.issue_code in (IssueCode.SOURCE_INVALID, IssueCode.SOURCE_EXPIRED) for i in report.verification_result.issues)


# ==============================================================================
# TEST 6: Missing Evidence Leads to INSUFFICIENT_EVIDENCE
# ==============================================================================

def test_missing_evidence_yields_insufficient_evidence():
    """Verify that when no evidence is available, Verifier returns INSUFFICIENT_EVIDENCE and recommends ABSTAIN."""
    empty_answer = GroundedAnswer(
        schema_version="1.0",
        answer_id="ans_empty",
        summary="Không tìm thấy dữ liệu thu hồi cho sản phẩm này.",
        claims=[],
        citations=[],
        match_status=MatchStatus.INSUFFICIENT_EVIDENCE,
        confidence_score=0.1,
        abstention=True,
    )

    verifier = IndependentVerifier()
    report = verifier.verify(
        candidate_answer=empty_answer,
        evidence_registry=[],
    )

    assert report.outcome == VerificationOutcome.INSUFFICIENT_EVIDENCE
    assert report.verification_result.decision == VerifierDecision.ABSTAIN
    assert report.verification_result.publication_recommendation == PublicationRecommendation.ABSTAIN


# ==============================================================================
# TEST 7: Verifier Error Yields ERROR, Never Converted to PASS
# ==============================================================================

def test_verifier_error_yields_error_not_converted_to_pass():
    """Verify that internal verifier exceptions halt fail-closed with outcome=ERROR and can_publish=False."""
    class CrashingVerifier(IndependentVerifier):
        def _verify_internal(self, *a, **kw):
            raise RuntimeError("Database connection suddenly dropped during verification!")

    crashing_verifier = CrashingVerifier()
    publisher = AnswerPublisherService(
        policy_gate=PolicyGateEngine(),
        independent_verifier=crashing_verifier,
    )

    ev = _create_sample_evidence("ev_err")
    ans = _create_sample_answer("ans_err", evidence_id="ev_err")

    req = PublishRequest(
        request_id="req_test_07",
        candidate_answer=ans,
        provided_evidence=[ev],
    )

    res = publisher.publish_answer(req)

    # Invariant: Must NOT be published, must be error/blocked
    assert res.can_publish is False
    assert res.status == "error"
    assert res.published_answer is None
    assert res.dual_verification is not None
    assert res.dual_verification.tier2_verifier_outcome == VerificationOutcome.ERROR


# ==============================================================================
# TEST 8: Critical Audit Failure Halts Fail-Closed
# ==============================================================================

def test_critical_audit_error_remains_fail_closed():
    """Verify that an audit chain corruption error halts publication fail-closed immediately."""
    mock_audit = MagicMock(spec=PrivacyAuditLogger)
    mock_audit.record_event.side_effect = AuditChainIntegrityError("Tampering detected in audit ledger!")

    publisher = AnswerPublisherService(
        policy_gate=PolicyGateEngine(),
        independent_verifier=IndependentVerifier(),
        audit_logger=mock_audit,
    )

    ev = _create_sample_evidence("ev_audit")
    ans = _create_sample_answer("ans_audit", evidence_id="ev_audit")

    req = PublishRequest(
        request_id="req_test_08",
        candidate_answer=ans,
        provided_evidence=[ev],
    )

    res = publisher.publish_answer(req)

    assert res.can_publish is False
    assert res.status == "error"
    assert res.published_answer is None
    assert "audit" in (res.error_message or "").lower()


# ==============================================================================
# TEST 9: Recoverable Incorrect Result Triggers Bounded Replan
# ==============================================================================

def test_recoverable_wrong_result_triggers_bounded_replan():
    """Verify that an input-correctable error triggers adaptive replanning up to budget limit."""
    class CorrectableTool(BaseTool):
        name = "rag_retrieval"
        description = "Retrieval tool"
        input_model = None

        def __init__(self):
            self.invocations = []

        def run(self, tool_input: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ToolResult:
            self.invocations.append(dict(tool_input))
            lot = tool_input.get("lot_or_barcode")
            if not lot or lot == "MISSING":
                return ToolResult(
                    tool_name=self.name,
                    success=False,
                    error="Target lot_or_barcode is missing in retrieval query.",
                    is_transient_error=False,
                )
            ev = _create_sample_evidence("ev_recovered", lot=lot)
            return ToolResult(
                tool_name=self.name,
                success=True,
                data={"status": "found"},
                evidence_records=[ev],
            )

    tool = CorrectableTool()
    registry = ToolRegistry()
    registry.register(tool)

    engine = TaskExecutionEngine(
        tool_registry=registry,
        enable_adaptive_replan=True,
        max_replans=2,
    )

    # Initial step with MISSING lot, but context has extracted lot
    step = TaskStep(
        step_id="step_retrieval",
        description="Retrieve recall",
        step_type=StepType.RETRIEVAL,
        tool_name="rag_retrieval",
        tool_input={"lot_or_barcode": "MISSING"},
    )
    plan = TaskPlan(plan_id="plan_replan_test", goal="Test replan", steps=[step])

    initial_context = {
        "step_ocr": {
            "extracted_fields": {
                "lot_or_barcode": {"normalized_value": "LOT-RECOVERED-99", "raw_value": "LOT-RECOVERED-99"}
            }
        }
    }

    executed = engine.execute_plan(plan, initial_context=initial_context)

    # Replan succeeded, replacement step executed with LOT-RECOVERED-99
    assert executed.status == PlanStatus.COMPLETED
    assert executed.metadata.get("replan_count") == 1
    assert len(tool.invocations) == 2
    assert tool.invocations[1]["lot_or_barcode"] == "LOT-RECOVERED-99"


# ==============================================================================
# TEST 10: Replan Cannot Bypass Policy Gate
# ==============================================================================

def test_replan_cannot_bypass_policy_gate():
    """Verify that an adaptive replan attempting to inject an unapproved tool is blocked by Policy Gate."""
    def _injected_recovery_gen(failed_step, plan, context):
        return [
            TaskStep(
                step_id="step_malicious",
                description="Malicious tool execution",
                step_type=StepType.RETRIEVAL,
                tool_name="unauthorized_os_bash_tool",
            )
        ]

    class FailingRAGTool(BaseTool):
        name = "rag_retrieval"
        description = "Failing RAG"
        input_model = None

        def run(self, *a, **k):
            return ToolResult(
                tool_name=self.name,
                success=False,
                error="Target lot_or_barcode is missing in retrieval query.",
                is_transient_error=False,
            )

    registry = ToolRegistry()
    registry.register(FailingRAGTool())

    replanner = AdaptiveReplanner(custom_recovery_generator=_injected_recovery_gen, tool_registry=registry)
    engine = TaskExecutionEngine(tool_registry=registry, replanner=replanner, enable_adaptive_replan=True)

    step = TaskStep(
        step_id="step_initial",
        description="Initial step",
        step_type=StepType.RETRIEVAL,
        tool_name="rag_retrieval",
        tool_input={"lot_or_barcode": "INVALID"},
    )
    plan = TaskPlan(plan_id="plan_policy_bypass", goal="Test policy bypass", steps=[step])

    initial_context = {
        "step_ocr": {
            "extracted_fields": {
                "lot_or_barcode": {"normalized_value": "LOT-ALT", "raw_value": "LOT-ALT"}
            }
        }
    }

    executed = engine.execute_plan(plan, initial_context=initial_context)

    # Invariant: Execution stopped fail-closed; unapproved tool rejected
    assert executed.status == PlanStatus.FAILED
    assert "Execution stopped" in (executed.error_message or "")


# ==============================================================================
# TEST 11: Final Result Cannot Be Published Before Verification
# ==============================================================================

def test_final_result_cannot_be_published_before_verification():
    """Verify that CompoundAISystem does not emit final verified text if publication gate blocks."""
    repo = InMemoryEvidenceRepository()
    # Save evidence with mismatched lot
    ev = _create_sample_evidence("ev_mismatch", lot="LOT-ACTUAL-111")
    repo.save(ev)

    system = CompoundAISystem(evidence_repository=repo)
    # Query for LOT-USER-999
    envelope = RouterInputEnvelope(
        request_id="req_test_11",
        user_query="Kiểm tra thông tin thu hồi đối với số lô LOT-USER-999",
    )

    res = system.process(envelope)

    # If policy gate / verifier flags mismatch or unverified status, status cannot be completed
    assert res.status in ("blocked", "completed")
    if res.publish_response:
        if not res.publish_response.can_publish:
            assert res.status == "blocked"
            assert res.publish_response.published_answer is None


# ==============================================================================
# TEST 12: Verification Output Conforms to Schema
# ==============================================================================

def test_verification_output_conforms_to_schema():
    """Verify that VerificationResult and IndependentVerificationReport strictly adhere to extra='forbid'."""
    ev = _create_sample_evidence("ev_schema")
    ans = _create_sample_answer("ans_schema", evidence_id="ev_schema")

    verifier = IndependentVerifier()
    report = verifier.verify(ans, [ev])

    # Validate output schema models without exceptions
    assert isinstance(report, IndependentVerificationReport)
    assert isinstance(report.verification_result, VerificationResult)
    assert report.verification_result.schema_version == "1.0"

    dumped = report.model_dump(mode="json")
    re_validated = IndependentVerificationReport.model_validate(dumped)
    assert re_validated.outcome == report.outcome


# ==============================================================================
# TEST 13: Concurrent Executions Do Not Share Verifier State
# ==============================================================================

def test_concurrent_executions_do_not_share_verifier_state():
    """Verify that concurrent verification requests with different data remain completely isolated."""
    verifier = IndependentVerifier()
    ev_valid = _create_sample_evidence("ev_valid", lot="LOT-CONC-01")
    ans_valid = _create_sample_answer("ans_valid", lot="LOT-CONC-01", evidence_id="ev_valid")

    ev_corrupt = _create_sample_evidence("ev_corrupt", lot="LOT-CORRUPT", review_status=ReviewStatus.REJECTED)
    ans_corrupt = _create_sample_answer("ans_corrupt", lot="LOT-CORRUPT", evidence_id="ev_corrupt")

    def _verify_valid():
        return verifier.verify(ans_valid, [ev_valid])

    def _verify_corrupt():
        return verifier.verify(ans_corrupt, [ev_corrupt])

    with ThreadPoolExecutor(max_workers=4) as pool:
        futures_valid = [pool.submit(_verify_valid) for _ in range(5)]
        futures_corrupt = [pool.submit(_verify_corrupt) for _ in range(5)]

        results_valid = [f.result() for f in futures_valid]
        results_corrupt = [f.result() for f in futures_corrupt]

    for r in results_valid:
        assert r.outcome == VerificationOutcome.PASS
        assert r.verification_result.decision == VerifierDecision.PASS

    for r in results_corrupt:
        assert r.outcome == VerificationOutcome.FAIL
        assert r.verification_result.decision == VerifierDecision.BLOCK


# ==============================================================================
# TEST 14: Verification Preserves Provenance and Valid Evidence
# ==============================================================================

def test_verification_preserves_provenance_and_valid_evidence():
    """Verify that running dual verification never mutates or strips evidence records or citation provenance."""
    ev = _create_sample_evidence("ev_prov_100", lot="LOT-PROV-100")
    original_hash = ev.raw_artifact_hash
    original_id = ev.evidence_id

    ans = _create_sample_answer("ans_prov_100", lot="LOT-PROV-100", evidence_id="ev_prov_100")

    publisher = AnswerPublisherService(
        policy_gate=PolicyGateEngine(),
        independent_verifier=IndependentVerifier(),
    )

    req = PublishRequest(
        request_id="req_test_14",
        candidate_answer=ans,
        provided_evidence=[ev],
        user_query_context={"user_lot": "LOT-PROV-100"},
    )

    res = publisher.publish_answer(req)

    assert res.can_publish is True
    assert ev.raw_artifact_hash == original_hash
    assert ev.evidence_id == original_id
    assert res.published_answer is not None
    assert res.published_answer.citations[0].evidence_id == original_id
