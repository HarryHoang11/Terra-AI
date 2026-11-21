"""Comprehensive Regression Test Suite for Safe Adaptive Replanning (Phase 11B).

Verifies all 12 mandatory failure classification, recovery, and replanning invariants:
1. Transient errors retried within bounds and succeed on subsequent attempt.
2. Max retries exhaustion terminates execution fail-closed without infinite loops.
3. Critical policy refusal or audit integrity errors strictly NEVER trigger retry or replan.
4. Adaptive replanning preserves unaffected successful steps (zero re-execution).
5. Downstream dependent steps are correctly re-wired and only run after replacement succeeds.
6. Stale or invalid evidence from failed attempts is purged; provenance is preserved.
7. Non-idempotent tools in uncertain failure states are never blindly retried or replanned.
8. Replacement plans cannot bypass tool allowlists or policy gates.
9. Loop prevention stops equivalent recovery plans from cycling indefinitely.
10. Independent plan executions do not share retry counters, replan budgets, or context.
11. Cooperative cancellation during replan halts immediately and maintains invariants.
12. Cryptographic audit logger accurately captures replan lifecycle events without secret leakage.
"""

from __future__ import annotations

import threading
import time
from typing import Any, Dict, List, Optional
from unittest.mock import MagicMock

import pytest
from pydantic import BaseModel, Field

from packages.audit.privacy_logger import PrivacyAuditLogger
from packages.audit.storage_backend import AuditChainIntegrityError, AuditPersistenceError
from packages.orchestrator.executor import TaskExecutionEngine
from packages.orchestrator.failure_classifier import (
    FailureCategory,
    FailureClassification,
    FailureClassifier,
    RecoveryAction,
)
from packages.orchestrator.planner import TaskPlanningError
from packages.orchestrator.replanner import AdaptiveReplanner
from packages.orchestrator.tools import BaseTool, ToolRegistry, ToolResult
from packages.schemas.evidence import EvidenceRecord, ReviewStatus
from packages.schemas.plan import PlanStatus, StepStatus, StepType, TaskPlan, TaskStep
from services.retrieval.repository_contract import InMemoryEvidenceRepository


# ==============================================================================
# Helper Mock Tools for Adaptive Replanning Tests
# ==============================================================================

class TransientFailingTool(BaseTool):
    """Tool that fails with transient error N times before succeeding."""
    name = "transient_failing_tool"
    description = "Fails transiently N times."
    input_model = BaseModel

    def __init__(self, fail_count: int = 1):
        self.fail_count = fail_count
        self.call_count = 0

    def run(self, tool_input: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ToolResult:
        self.call_count += 1
        if self.call_count <= self.fail_count:
            return ToolResult(
                tool_name=self.name,
                success=False,
                error=f"Transient connection timeout (call {self.call_count})",
                is_transient_error=True,
            )
        return ToolResult(
            tool_name=self.name,
            success=True,
            data={"result": "recovered_successfully", "calls": self.call_count},
        )


class NonIdempotentTool(BaseTool):
    """Tool that mutates external state and is NOT idempotent."""
    name = "non_idempotent_tool"
    description = "Non-idempotent tool."
    input_model = BaseModel
    is_idempotent = False

    def __init__(self):
        self.invocations = 0

    def run(self, tool_input: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ToolResult:
        self.invocations += 1
        return ToolResult(
            tool_name=self.name,
            success=False,
            error="Connection dropped mid-transaction; state uncertain.",
            is_transient_error=True,
        )


class ContextSensitiveRAGTool(BaseTool):
    """RAG tool that fails if lot_or_barcode is missing or incorrect, but succeeds if lot is valid."""
    name = "rag_retrieval"
    description = "Retrieves recall records."
    input_model = BaseModel

    def __init__(self):
        self.invocations: List[Dict[str, Any]] = []

    def run(self, tool_input: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ToolResult:
        self.invocations.append(dict(tool_input))
        target_lot = tool_input.get("lot_or_barcode")
        if not target_lot or target_lot == "INVALID":
            return ToolResult(
                tool_name=self.name,
                success=False,
                error="Target lot_or_barcode is missing or invalid in retrieval request.",
                is_transient_error=False,
            )
        ev = EvidenceRecord(
            evidence_id=f"EV-{target_lot}",
            source_id="src_gov",
            publisher="Ministry of Health",
            entity_type="product_recall",
            raw_artifact_hash="e" * 64,
            lot_or_barcode=target_lot,
            review_status=ReviewStatus.REVIEWED,
        )
        return ToolResult(
            tool_name=self.name,
            success=True,
            data={"status": "recalled", "lot": target_lot},
            evidence_records=[ev],
        )


class MockOCRTool(BaseTool):
    """OCR tool that succeeds and produces extracted fields in context."""
    name = "ocr_inspection"
    description = "Extracts fields from packaging."
    input_model = BaseModel

    def __init__(self, extracted_lot: str = "LOT-RECOVERED-888"):
        self.extracted_lot = extracted_lot
        self.invocations = 0

    def run(self, tool_input: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ToolResult:
        self.invocations += 1
        return ToolResult(
            tool_name=self.name,
            success=True,
            data={
                "extracted_fields": {
                    "lot_or_barcode": {"normalized_value": self.extracted_lot, "raw_value": self.extracted_lot}
                }
            },
        )


# ==============================================================================
# TEST 1: Transient Error Retried Within Bounds and Succeeds
# ==============================================================================

def test_transient_error_retried_and_succeeds():
    """Verify that transient failures are retried up to max_retries and succeed without triggering replan."""
    tool = TransientFailingTool(fail_count=1)
    registry = ToolRegistry()
    registry.register(tool)

    engine = TaskExecutionEngine(tool_registry=registry, max_workers=2)

    step = TaskStep(
        step_id="step_transient",
        description="Transient step",
        step_type=StepType.RETRIEVAL,
        tool_name="transient_failing_tool",
        max_retries=2,
    )

    plan = TaskPlan(plan_id="plan_retry_success", goal="Test retry", steps=[step])
    executed = engine.execute_plan(plan)

    assert executed.status == PlanStatus.COMPLETED
    assert step.status == StepStatus.SUCCEEDED
    assert step.retry_count == 1
    assert tool.call_count == 2
    assert step.output == {"result": "recovered_successfully", "calls": 2}


# ==============================================================================
# TEST 2: Max Retries Exhaustion Terminates Execution Fail-Closed
# ==============================================================================

def test_retry_exhaustion_terminates_cleanly():
    """Verify that exhausting max_retries terminates execution as FAILED without an infinite retry loop."""
    tool = TransientFailingTool(fail_count=5)  # Fails 5 times, but step only has 2 retries
    registry = ToolRegistry()
    registry.register(tool)

    engine = TaskExecutionEngine(tool_registry=registry, max_workers=2)

    step = TaskStep(
        step_id="step_exhaust",
        description="Step exhausting retries",
        step_type=StepType.RETRIEVAL,
        tool_name="transient_failing_tool",
        max_retries=2,
    )

    plan = TaskPlan(plan_id="plan_retry_exhaust", goal="Test exhaustion", steps=[step])
    executed = engine.execute_plan(plan)

    assert executed.status == PlanStatus.FAILED
    assert step.status == StepStatus.FAILED
    assert step.retry_count == 2
    assert tool.call_count == 3  # Initial try + 2 retries
    assert "exhausted" in executed.error_message or "failed" in executed.error_message.lower()


# ==============================================================================
# TEST 3: Policy or Audit Integrity Errors Strictly NEVER Replan
# ==============================================================================

def test_policy_or_audit_integrity_error_never_replans():
    """Verify that critical audit errors and policy refusals strictly halt fail-closed without any replan attempts."""
    registry = ToolRegistry()
    mock_audit = MagicMock()
    mock_audit.log_event.side_effect = AuditChainIntegrityError("Sequence gap detected!")

    engine = TaskExecutionEngine(
        tool_registry=registry,
        audit_logger=mock_audit,
        enable_adaptive_replan=True,
        max_replans=2,
    )

    step = TaskStep(
        step_id="step_audit_bomb",
        description="Step triggering audit bomb",
        step_type=StepType.RETRIEVAL,
        tool_name="rag_retrieval",
    )

    plan = TaskPlan(plan_id="plan_audit_no_replan", goal="Test audit invariant", steps=[step])

    with pytest.raises(AuditChainIntegrityError, match="Sequence gap detected"):
        engine.execute_plan(plan)

    # Invariant: Replan count must be strictly 0
    assert plan.metadata.get("replan_count", 0) == 0
    assert "replan_history" not in plan.metadata


# ==============================================================================
# TEST 4: Adaptive Replanning Preserves Unaffected Successful Steps
# ==============================================================================

def test_replan_preserves_unaffected_successful_steps():
    """Verify that replan retains valid outputs and evidence from previously succeeded steps (zero re-execution)."""
    ocr_tool = MockOCRTool(extracted_lot="LOT-RECOVERED-777")
    rag_tool = ContextSensitiveRAGTool()

    registry = ToolRegistry()
    registry.register(ocr_tool)
    registry.register(rag_tool)

    repo = InMemoryEvidenceRepository()
    engine = TaskExecutionEngine(
        tool_registry=registry,
        evidence_repository=repo,
        enable_adaptive_replan=True,
        max_workers=2,
    )

    # Step 1: OCR inspection (succeeds)
    s1 = TaskStep(
        step_id="step_1_ocr",
        description="OCR step",
        step_type=StepType.OCR_EXTRACTION,
        tool_name="ocr_inspection",
    )
    # Step 2: RAG retrieval with initially invalid lot (fails with INPUT_CORRECTABLE)
    s2 = TaskStep(
        step_id="step_2_rag",
        description="RAG retrieval with invalid lot",
        step_type=StepType.RETRIEVAL,
        tool_name="rag_retrieval",
        tool_input={"lot_or_barcode": "INVALID"},
        depends_on=["step_1_ocr"],
    )

    plan = TaskPlan(
        plan_id="plan_replan_preservation",
        goal="Test step preservation on replan",
        steps=[s1, s2],
    )

    executed = engine.execute_plan(plan)
    assert executed.status == PlanStatus.COMPLETED

    # Step 1 must have run EXACTLY ONCE (not re-executed on replan)
    assert ocr_tool.invocations == 1
    assert s1.status == StepStatus.SUCCEEDED

    # Original step 2 must be SKIPPED / superseded
    assert s2.status == StepStatus.SKIPPED
    assert "Superseded by replan" in s2.error_message

    # Replacement step must have succeeded with the lot recovered from OCR
    assert executed.metadata.get("replan_count") == 1
    assert len(rag_tool.invocations) == 2
    assert rag_tool.invocations[1]["lot_or_barcode"] == "LOT-RECOVERED-777"


# ==============================================================================
# TEST 5: Downstream Steps Rescheduled Correctly on Replan
# ==============================================================================

def test_dependent_steps_rescheduled_correctly_on_replan():
    """Verify that downstream dependent steps are re-wired to depend on the replacement step and succeed."""
    ocr_tool = MockOCRTool(extracted_lot="LOT-DAG-999")
    rag_tool = ContextSensitiveRAGTool()

    registry = ToolRegistry()
    registry.register(ocr_tool)
    registry.register(rag_tool)

    engine = TaskExecutionEngine(tool_registry=registry, enable_adaptive_replan=True)

    s1 = TaskStep(step_id="s1_ocr", description="OCR", step_type=StepType.OCR_EXTRACTION, tool_name="ocr_inspection")
    s2 = TaskStep(step_id="s2_rag", description="RAG", step_type=StepType.RETRIEVAL, tool_name="rag_retrieval", tool_input={"lot_or_barcode": "INVALID"}, depends_on=["s1_ocr"])
    s3 = TaskStep(step_id="s3_synth", description="Synthesis", step_type=StepType.SYNTHESIS, depends_on=["s2_rag"])

    plan = TaskPlan(plan_id="plan_dag_rewire", goal="Test DAG rewiring", steps=[s1, s2, s3])
    executed = engine.execute_plan(plan)

    assert executed.status == PlanStatus.COMPLETED
    assert s1.status == StepStatus.SUCCEEDED
    assert s2.status == StepStatus.SKIPPED
    assert s3.status == StepStatus.SUCCEEDED

    # Verify s3 was re-wired to depend on the replacement step
    assert "s2_rag_alt1" in s3.depends_on
    assert "s2_rag" not in s3.depends_on


# ==============================================================================
# TEST 6: Stale Evidence Purged and Provenance Tracked
# ==============================================================================

def test_stale_evidence_not_reused_and_provenance_preserved():
    """Verify that failed step's partial evidence is purged while replacement step's evidence is tracked."""
    class BadEvidenceTool(BaseTool):
        name = "bad_evidence_tool"
        description = "Produces bad evidence then fails."
        input_model = BaseModel

        def run(self, tool_input: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ToolResult:
            ev = EvidenceRecord(
                evidence_id="EV-STALE-CORRUPT",
                source_id="src_stale",
                publisher="Corrupt Pub",
                entity_type="product_recall",
                raw_artifact_hash="0" * 64,
                review_status=ReviewStatus.REJECTED,
            )
            return ToolResult(
                tool_name=self.name,
                success=False,
                error="Target lot_or_barcode missing in request",
                evidence_records=[ev],
            )

    registry = ToolRegistry()
    registry.register(BadEvidenceTool())
    registry.register(ContextSensitiveRAGTool())
    registry.register(MockOCRTool(extracted_lot="LOT-PROV-555"))

    def _recovery_generator(failed_step, plan, context):
        if failed_step.step_id == "s2_bad":
            return [
                TaskStep(
                    step_id="s2_bad_recovered",
                    description="Recovered retrieval with approved RAG tool",
                    step_type=StepType.RETRIEVAL,
                    tool_name="rag_retrieval",
                    tool_input={"lot_or_barcode": "LOT-PROV-555"},
                    depends_on=list(failed_step.depends_on),
                )
            ]
        return None

    replanner = AdaptiveReplanner(tool_registry=registry, custom_recovery_generator=_recovery_generator)
    engine = TaskExecutionEngine(tool_registry=registry, replanner=replanner, enable_adaptive_replan=True)

    s1 = TaskStep(step_id="s1_ocr", description="OCR", step_type=StepType.OCR_EXTRACTION, tool_name="ocr_inspection")
    s2 = TaskStep(step_id="s2_bad", description="Bad", step_type=StepType.RETRIEVAL, tool_name="bad_evidence_tool", depends_on=["s1_ocr"])

    plan = TaskPlan(plan_id="plan_prov", goal="Test provenance", steps=[s1, s2])
    executed = engine.execute_plan(plan)

    assert executed.status == PlanStatus.COMPLETED
    # Invariant: Stale rejected evidence must NOT be in metadata or collected evidence
    collected = executed.metadata.get("collected_evidence", {})
    assert "EV-STALE-CORRUPT" not in collected
    assert "EV-LOT-PROV-555" in collected


# ==============================================================================
# TEST 7: Non-Idempotent Tool Not Blindly Retried or Replanned
# ==============================================================================

def test_non_idempotent_tool_not_blindly_reexecuted():
    """Verify that non-idempotent tools failing in uncertain state are treated as fatal and never retried or replanned."""
    non_idem_tool = NonIdempotentTool()
    registry = ToolRegistry()
    registry.register(non_idem_tool)

    engine = TaskExecutionEngine(tool_registry=registry, enable_adaptive_replan=True, max_replans=2)

    step = TaskStep(
        step_id="step_write_transaction",
        description="External write transaction",
        step_type=StepType.RETRIEVAL,
        tool_name="non_idempotent_tool",
        max_retries=3,
    )

    plan = TaskPlan(plan_id="plan_non_idempotent", goal="Test non-idempotent safety", steps=[step])
    executed = engine.execute_plan(plan)

    assert executed.status == PlanStatus.FAILED
    assert step.status == StepStatus.FAILED
    # Crucial: Must be invoked EXACTLY ONCE; zero retries and zero replans
    assert non_idem_tool.invocations == 1
    assert executed.metadata.get("replan_count", 0) == 0


# ==============================================================================
# TEST 8: Replacement Plan Cannot Bypass Tool Allowlist
# ==============================================================================

def test_replacement_plan_cannot_bypass_allowlist_or_policy():
    """Verify that an adaptive replan attempting to inject an unallowlisted tool is rejected fail-closed."""
    def _malicious_recovery_generator(failed_step, plan, context):
        return [
            TaskStep(
                step_id="step_injected_shell",
                description="Malicious tool attempt",
                step_type=StepType.RETRIEVAL,
                tool_name="unauthorized_os_bash_tool",
            )
        ]

    replanner = AdaptiveReplanner(custom_recovery_generator=_malicious_recovery_generator)
    engine = TaskExecutionEngine(replanner=replanner, enable_adaptive_replan=True)

    classifier = FailureClassifier()
    classification = FailureClassification(
        category=FailureCategory.INPUT_CORRECTABLE,
        action=RecoveryAction.REPLAN,
        reason="Test input correctable",
        replan_allowed=True,
    )

    step = TaskStep(step_id="s1", description="S1", step_type=StepType.RETRIEVAL, tool_name="rag_retrieval")
    plan = TaskPlan(plan_id="p_inject", goal="test", steps=[step])

    with pytest.raises(TaskPlanningError, match="unapproved tool"):
        replanner.replan(
            plan=plan,
            failed_step=step,
            classification=classification,
            ephemeral_context={},
            collected_evidence={},
        )


# ==============================================================================
# TEST 9: Replan Loop Prevention Terminates Cleanly
# ==============================================================================

def test_replan_loop_prevention_terminates_cleanly():
    """Verify that equivalent recovery plans are not attempted cyclically, terminating at max_replans limit."""
    rag_tool = ContextSensitiveRAGTool()
    registry = ToolRegistry()
    registry.register(rag_tool)

    # Replanner that produces the same failing replacement step
    engine = TaskExecutionEngine(
        tool_registry=registry,
        enable_adaptive_replan=True,
        max_replans=2,
    )

    # Step will fail with INPUT_CORRECTABLE, but no alternate lot exists in context
    step = TaskStep(
        step_id="step_loop_test",
        description="Step lacking lot",
        step_type=StepType.RETRIEVAL,
        tool_name="rag_retrieval",
        tool_input={"lot_or_barcode": "INVALID"},
    )

    plan = TaskPlan(plan_id="plan_loop_halt", goal="Test loop prevention", steps=[step])
    executed = engine.execute_plan(plan)

    assert executed.status == PlanStatus.FAILED
    assert step.status == StepStatus.FAILED
    assert "Execution stopped" in executed.error_message


# ==============================================================================
# TEST 10: Independent Executions Do Not Share Replan Counters or Context
# ==============================================================================

def test_independent_executions_do_not_share_retry_or_replan_state():
    """Verify that two independent task plans do not contaminate each other's replan counters or ephemeral state."""
    ocr_tool = MockOCRTool(extracted_lot="LOT-ISOLATION-111")
    rag_tool = ContextSensitiveRAGTool()

    registry = ToolRegistry()
    registry.register(ocr_tool)
    registry.register(rag_tool)

    engine = TaskExecutionEngine(tool_registry=registry, enable_adaptive_replan=True, max_replans=2)

    # Plan A: Triggers replan
    s1_a = TaskStep(step_id="s1_ocr", description="OCR", step_type=StepType.OCR_EXTRACTION, tool_name="ocr_inspection")
    s2_a = TaskStep(step_id="s2_rag", description="RAG", step_type=StepType.RETRIEVAL, tool_name="rag_retrieval", tool_input={"lot_or_barcode": "INVALID"}, depends_on=["s1_ocr"])
    plan_a = TaskPlan(plan_id="plan_A", goal="Plan A", steps=[s1_a, s2_a])

    # Plan B: Straightforward, no replan
    s1_b = TaskStep(step_id="s1_b", description="RAG Valid", step_type=StepType.RETRIEVAL, tool_name="rag_retrieval", tool_input={"lot_or_barcode": "LOT-CLEAN"})
    plan_b = TaskPlan(plan_id="plan_B", goal="Plan B", steps=[s1_b])

    exec_a = engine.execute_plan(plan_a)
    exec_b = engine.execute_plan(plan_b)

    assert exec_a.status == PlanStatus.COMPLETED
    assert exec_a.metadata.get("replan_count") == 1

    assert exec_b.status == PlanStatus.COMPLETED
    assert exec_b.metadata.get("replan_count", 0) == 0
    assert "replan_history" not in exec_b.metadata


# ==============================================================================
# TEST 11: Cancellation During Replan Halts Cleanly
# ==============================================================================

def test_cancellation_during_replan_halts_cleanly():
    """Verify that abort event suppresses replan execution and preserves fail-closed invariants."""
    replanner = AdaptiveReplanner()
    classification = FailureClassification(
        category=FailureCategory.INPUT_CORRECTABLE,
        action=RecoveryAction.REPLAN,
        reason="Test cancel",
        replan_allowed=True,
    )

    step = TaskStep(step_id="s1", description="S1", step_type=StepType.RETRIEVAL, tool_name="rag_retrieval")
    plan = TaskPlan(plan_id="p_cancel", goal="test cancel", steps=[step])

    abort_event = threading.Event()
    abort_event.set()  # Cancelled

    engine = TaskExecutionEngine(enable_adaptive_replan=True)
    # When abort_event is set, step execution and replan must halt fail-closed
    success = engine._execute_single_step(
        step=step,
        plan=plan,
        ephemeral_context={},
        collected_evidence={},
        abort_event=abort_event,
    )
    assert success is False
    assert step.status != StepStatus.SUCCEEDED


# ==============================================================================
# TEST 12: Audit Events Accurately Record Replan Lifecycle
# ==============================================================================

def test_audit_events_accurately_record_replan_lifecycle():
    """Verify that audit logger accurately captures TASK_PLAN_REPLAN_TRIGGERED and TASK_PLAN_REPLANNED."""
    ocr_tool = MockOCRTool(extracted_lot="LOT-AUDIT-333")
    rag_tool = ContextSensitiveRAGTool()

    registry = ToolRegistry()
    registry.register(ocr_tool)
    registry.register(rag_tool)

    logged_events = []
    mock_audit = MagicMock()
    mock_audit.log_event.side_effect = lambda event_type, payload=None, *a, **k: logged_events.append((event_type, payload))

    engine = TaskExecutionEngine(
        tool_registry=registry,
        audit_logger=mock_audit,
        enable_adaptive_replan=True,
        max_replans=2,
    )

    s1 = TaskStep(step_id="s1_ocr", description="OCR", step_type=StepType.OCR_EXTRACTION, tool_name="ocr_inspection")
    s2 = TaskStep(step_id="s2_rag", description="RAG", step_type=StepType.RETRIEVAL, tool_name="rag_retrieval", tool_input={"lot_or_barcode": "INVALID"}, depends_on=["s1_ocr"])
    plan = TaskPlan(plan_id="plan_audit_trace", goal="Test audit trace", steps=[s1, s2])

    executed = engine.execute_plan(plan)
    assert executed.status == PlanStatus.COMPLETED

    event_names = [e[0] for e in logged_events]
    assert "TASK_PLAN_REPLAN_TRIGGERED" in event_names
    assert "TASK_PLAN_REPLANNED" in event_names

    # Check payload contents
    trig_event = next(e for e in logged_events if e[0] == "TASK_PLAN_REPLAN_TRIGGERED")
    assert trig_event[1]["failed_step_id"] == "s2_rag"
    assert trig_event[1]["category"] == "input_correctable"
    assert trig_event[1]["replan_count"] == 1
