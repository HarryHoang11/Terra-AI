"""Comprehensive Tests for Concurrent DAG Task Execution Engine (Phase 11A).

Verifies:
1. True concurrent execution of independent DAG steps in the same stage using ThreadPoolExecutor.
   Proven mathematically using threading.Barrier synchronization without flaky sleep delays.
2. Strict DAG dependency gating: dependent steps in stage N+1 NEVER execute until all parents succeed.
3. Sibling worker isolation & failure containment: failure of one worker preserves sibling evidence and output.
4. Concurrent evidence deduplication, provenance tracking, and thread-safe repository persistence.
5. Strict policy gate & tool allowlist fail-closed enforcement under concurrent dispatch.
6. Audit fail-closed invariant: AuditPersistenceError & AuditChainIntegrityError bubble up and halt fail-closed.
7. Timeout enforcement: slow workers are cleanly aborted and cancelled without stalling the system.
8. Worker pool bounding and clean shutdown: max_workers is strictly respected.
9. Deterministic result collection independent of thread completion timings.
"""

from __future__ import annotations

import concurrent.futures
import threading
import time
from typing import Any, Dict, List, Optional
from unittest.mock import MagicMock

import pytest
from pydantic import BaseModel, Field

from packages.audit.privacy_logger import PrivacyAuditLogger
from packages.audit.storage_backend import AuditPersistenceError, AuditChainIntegrityError
from packages.orchestrator.executor import TaskExecutionEngine
from packages.orchestrator.tools import BaseTool, ToolRegistry, ToolResult
from packages.schemas.evidence import EvidenceRecord, ReviewStatus
from packages.schemas.plan import PlanStatus, StepStatus, StepType, TaskPlan, TaskStep
from services.retrieval.repository_contract import InMemoryEvidenceRepository


# ==============================================================================
# Helper Tools for Concurrency Testing
# ==============================================================================

class BarrierSyncInput(BaseModel):
    step_id: str
    output_val: str = "ok"


class BarrierSyncTool(BaseTool):
    """Tool that synchronizes concurrent execution using a threading.Barrier."""
    name = "barrier_sync_tool"
    description = "Synchronizes multiple concurrent workers simultaneously."
    input_model = BarrierSyncInput

    def __init__(self, barrier: threading.Barrier):
        self.barrier = barrier
        self.execution_log: List[Dict[str, Any]] = []
        self._lock = threading.Lock()

    def run(self, tool_input: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ToolResult:
        validated = self.input_model.model_validate(tool_input)
        t_start = time.perf_counter()
        # If execution is sequential, this wait will timeout because the other worker never starts
        index = self.barrier.wait(timeout=3.0)
        t_end = time.perf_counter()

        with self._lock:
            self.execution_log.append({
                "step_id": validated.step_id,
                "barrier_index": index,
                "t_start": t_start,
                "t_end": t_end,
                "thread_name": threading.current_thread().name,
                "thread_id": threading.get_ident(),
            })

        return ToolResult(
            tool_name=self.name,
            success=True,
            data={"step_id": validated.step_id, "result": validated.output_val},
        )


class EvidenceGeneratingInput(BaseModel):
    evidence_id: str
    lot_or_barcode: str


class EvidenceGeneratingTool(BaseTool):
    """Tool that generates unique EvidenceRecords for provenance and concurrency tests."""
    name = "evidence_gen_tool"
    description = "Generates verifiable EvidenceRecords."
    input_model = EvidenceGeneratingInput

    def run(self, tool_input: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ToolResult:
        validated = self.input_model.model_validate(tool_input)
        ev = EvidenceRecord(
            evidence_id=validated.evidence_id,
            source_id="src_concurrency_test",
            publisher="Ministry of Health",
            entity_type="product_recall",
            raw_artifact_hash="a" * 64,
            lot_or_barcode=validated.lot_or_barcode,
            review_status=ReviewStatus.REVIEWED,
        )
        return ToolResult(
            tool_name=self.name,
            success=True,
            data={"generated_evidence_id": validated.evidence_id},
            evidence_records=[ev],
        )


class SlowSleepInput(BaseModel):
    sleep_duration: float = 1.0


class SlowSleepTool(BaseTool):
    """Tool that sleeps for a configurable duration to test timeouts and cancellations."""
    name = "slow_sleep_tool"
    description = "Sleeps for a duration."
    input_model = SlowSleepInput

    def run(self, tool_input: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ToolResult:
        validated = self.input_model.model_validate(tool_input)
        time.sleep(validated.sleep_duration)
        return ToolResult(
            tool_name=self.name,
            success=True,
            data={"slept": validated.sleep_duration},
        )


# ==============================================================================
# TEST 1: True Concurrent Execution via Barrier Synchronization
# ==============================================================================

def test_independent_steps_truly_overlap_execution_time():
    """Verify that independent DAG steps in the same stage execute simultaneously in parallel.
    
    Proof mechanism:
    A threading.Barrier(2) requires both worker threads to reach the rendezvous point.
    If execution were sequential, Step 1 would block at barrier.wait() and timeout (fail)
    because Step 2 would never begin. Under true concurrency, both workers meet at the barrier
    simultaneously in <50ms and complete successfully.
    """
    barrier = threading.Barrier(2, timeout=4.0)
    sync_tool = BarrierSyncTool(barrier=barrier)

    registry = ToolRegistry()
    registry.register(sync_tool)

    engine = TaskExecutionEngine(tool_registry=registry, max_workers=4)

    s1 = TaskStep(
        step_id="step_alpha",
        description="Independent parallel step A",
        step_type=StepType.RETRIEVAL,
        tool_name="barrier_sync_tool",
        tool_input={"step_id": "step_alpha", "output_val": "data_alpha"},
    )
    s2 = TaskStep(
        step_id="step_beta",
        description="Independent parallel step B",
        step_type=StepType.RETRIEVAL,
        tool_name="barrier_sync_tool",
        tool_input={"step_id": "step_beta", "output_val": "data_beta"},
    )

    plan = TaskPlan(
        plan_id="plan_concurrency_proof",
        goal="Prove true concurrency via barrier synchronization",
        steps=[s1, s2],
    )

    t0 = time.perf_counter()
    executed_plan = engine.execute_plan(plan)
    elapsed = time.perf_counter() - t0

    assert executed_plan.status == PlanStatus.COMPLETED
    assert s1.status == StepStatus.SUCCEEDED
    assert s2.status == StepStatus.SUCCEEDED
    assert elapsed < 1.0, f"Concurrent barrier synchronization took too long: {elapsed:.2f}s"

    # Verify both workers executed in different threads
    assert len(sync_tool.execution_log) == 2
    log_a = next(e for e in sync_tool.execution_log if e["step_id"] == "step_alpha")
    log_b = next(e for e in sync_tool.execution_log if e["step_id"] == "step_beta")
    assert log_a["thread_id"] != log_b["thread_id"], "Workers executed on the same thread!"

    # Verify true temporal overlap: start of each step was BEFORE the end of the other
    assert log_a["t_start"] < log_b["t_end"], "Step A started after Step B finished!"
    assert log_b["t_start"] < log_a["t_end"], "Step B started after Step A finished!"


# ==============================================================================
# TEST 2: Strict DAG Dependency Gating Across Stages
# ==============================================================================

def test_dependent_steps_only_start_after_all_parents_succeed():
    """Verify that stage 1 dependent step NEVER begins until all stage 0 parent steps SUCCEED."""
    stage0_finished = threading.Event()
    parent_statuses_at_child_start: Dict[str, StepStatus] = {}

    class ChildCheckInput(BaseModel):
        child_id: str

    class ChildCheckTool(BaseTool):
        name = "child_check_tool"
        description = "Checks that parents are completely succeeded before child execution."
        input_model = ChildCheckInput

        def run(self, tool_input: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ToolResult:
            # Capture parent statuses right when child begins
            parent_statuses_at_child_start["p1"] = s1.status
            parent_statuses_at_child_start["p2"] = s2.status
            # Read parent outputs passed in context
            ctx = context or {}
            p1_out = ctx.get("s1", {}).get("val")
            p2_out = ctx.get("s2", {}).get("val")
            return ToolResult(
                tool_name=self.name,
                success=True,
                data={"combined": f"{p1_out}+{p2_out}"},
            )

    class FastParentInput(BaseModel):
        val: str

    class FastParentTool(BaseTool):
        name = "fast_parent_tool"
        description = "Parent tool providing outputs."
        input_model = FastParentInput

        def run(self, tool_input: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ToolResult:
            validated = self.input_model.model_validate(tool_input)
            time.sleep(0.05)
            return ToolResult(tool_name=self.name, success=True, data={"val": validated.val})

    registry = ToolRegistry()
    registry.register(ChildCheckTool())
    registry.register(FastParentTool())

    engine = TaskExecutionEngine(tool_registry=registry, max_workers=4)

    s1 = TaskStep(
        step_id="s1",
        description="Parent step 1",
        step_type=StepType.RETRIEVAL,
        tool_name="fast_parent_tool",
        tool_input={"val": "alpha"},
    )
    s2 = TaskStep(
        step_id="s2",
        description="Parent step 2",
        step_type=StepType.RETRIEVAL,
        tool_name="fast_parent_tool",
        tool_input={"val": "beta"},
    )
    s3 = TaskStep(
        step_id="s3",
        description="Child dependent on both parents",
        step_type=StepType.RETRIEVAL,
        tool_name="child_check_tool",
        tool_input={"child_id": "s3"},
        depends_on=["s1", "s2"],
    )

    plan = TaskPlan(
        plan_id="plan_dag_dependency",
        goal="Verify strict dependency gating across stages",
        steps=[s1, s2, s3],
    )

    executed = engine.execute_plan(plan)
    assert executed.status == PlanStatus.COMPLETED
    assert s1.status == StepStatus.SUCCEEDED
    assert s2.status == StepStatus.SUCCEEDED
    assert s3.status == StepStatus.SUCCEEDED

    # Verify child saw parents already SUCCEEDED when child ran
    assert parent_statuses_at_child_start["p1"] == StepStatus.SUCCEEDED
    assert parent_statuses_at_child_start["p2"] == StepStatus.SUCCEEDED
    assert s3.output == {"combined": "alpha+beta"}


# ==============================================================================
# TEST 3: Sibling Worker Failure Does Not Lose Sibling Output or Evidence
# ==============================================================================

def test_worker_failure_does_not_lose_sibling_worker_results():
    """Verify failure in one concurrent worker preserves sibling output & evidence, while cascading failure downstream."""
    class FailingToolInput(BaseModel):
        msg: str

    class FailingTool(BaseTool):
        name = "failing_tool"
        description = "Intentionally fails."
        input_model = FailingToolInput

        def run(self, tool_input: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ToolResult:
            return ToolResult(tool_name=self.name, success=False, error="Intentional worker failure")

    registry = ToolRegistry()
    registry.register(EvidenceGeneratingTool())
    registry.register(FailingTool())

    repo = InMemoryEvidenceRepository()
    engine = TaskExecutionEngine(tool_registry=registry, evidence_repository=repo, max_workers=4)

    # s1 succeeds and generates evidence, s2 fails concurrently, s3 depends on s1 and s2
    s1 = TaskStep(
        step_id="s1_success",
        description="Successful sibling worker",
        step_type=StepType.RETRIEVAL,
        tool_name="evidence_gen_tool",
        tool_input={"evidence_id": "EV-SIBLING-01", "lot_or_barcode": "LOT-999"},
    )
    s2 = TaskStep(
        step_id="s2_failure",
        description="Failing sibling worker",
        step_type=StepType.RETRIEVAL,
        tool_name="failing_tool",
        tool_input={"msg": "boom"},
    )
    s3 = TaskStep(
        step_id="s3_downstream",
        description="Downstream step blocked by s2",
        step_type=StepType.RETRIEVAL,
        tool_name="evidence_gen_tool",
        tool_input={"evidence_id": "EV-SIBLING-02", "lot_or_barcode": "LOT-000"},
        depends_on=["s1_success", "s2_failure"],
    )

    plan = TaskPlan(
        plan_id="plan_sibling_isolation",
        goal="Verify sibling worker result preservation",
        steps=[s1, s2, s3],
    )

    executed = engine.execute_plan(plan)
    assert executed.status == PlanStatus.FAILED
    assert "Execution stopped: Step 's2_failure' failed" in executed.error_message

    # s1 must be SUCCEEDED and its outputs fully preserved
    assert s1.status == StepStatus.SUCCEEDED
    assert s1.output == {"generated_evidence_id": "EV-SIBLING-01"}
    assert "EV-SIBLING-01" in s1.provenance_evidence_ids

    # s2 must be FAILED
    assert s2.status == StepStatus.FAILED

    # s3 must be BLOCKED
    assert s3.status == StepStatus.BLOCKED

    # Sibling evidence must be preserved in plan metadata and evidence repository
    collected = executed.metadata.get("collected_evidence", {})
    assert "EV-SIBLING-01" in collected
    assert repo.get_by_id("EV-SIBLING-01") is not None


# ==============================================================================
# TEST 4: Concurrent Evidence Deduplication and Provenance Tracking
# ==============================================================================

def test_evidence_deduplication_and_provenance_integrity():
    """Verify multiple concurrent steps generating identical & distinct evidence are thread-safely persisted and deduplicated."""
    registry = ToolRegistry()
    registry.register(EvidenceGeneratingTool())

    repo = InMemoryEvidenceRepository()
    engine = TaskExecutionEngine(tool_registry=registry, evidence_repository=repo, max_workers=4)

    # 4 independent concurrent steps: s1 and s2 generate the SAME evidence ID, s3 and s4 generate unique ones
    s1 = TaskStep(
        step_id="step1",
        description="Step 1",
        step_type=StepType.RETRIEVAL,
        tool_name="evidence_gen_tool",
        tool_input={"evidence_id": "EV-SHARED-100", "lot_or_barcode": "LOT-A"},
    )
    s2 = TaskStep(
        step_id="step2",
        description="Step 2 duplicate",
        step_type=StepType.RETRIEVAL,
        tool_name="evidence_gen_tool",
        tool_input={"evidence_id": "EV-SHARED-100", "lot_or_barcode": "LOT-A"},
    )
    s3 = TaskStep(
        step_id="step3",
        description="Step 3 unique",
        step_type=StepType.RETRIEVAL,
        tool_name="evidence_gen_tool",
        tool_input={"evidence_id": "EV-UNIQUE-200", "lot_or_barcode": "LOT-B"},
    )
    s4 = TaskStep(
        step_id="step4",
        description="Step 4 unique",
        step_type=StepType.RETRIEVAL,
        tool_name="evidence_gen_tool",
        tool_input={"evidence_id": "EV-UNIQUE-300", "lot_or_barcode": "LOT-C"},
    )

    plan = TaskPlan(
        plan_id="plan_ev_dedup",
        goal="Verify concurrent evidence deduplication",
        steps=[s1, s2, s3, s4],
    )

    executed = engine.execute_plan(plan)
    assert executed.status == PlanStatus.COMPLETED

    # Total collected evidence must have 3 distinct IDs (not 4)
    collected = executed.metadata.get("collected_evidence", {})
    assert len(collected) == 3
    assert set(collected.keys()) == {"EV-SHARED-100", "EV-UNIQUE-200", "EV-UNIQUE-300"}

    # Provenance IDs of each step must be strictly tracked
    assert "EV-SHARED-100" in s1.provenance_evidence_ids
    assert "EV-SHARED-100" in s2.provenance_evidence_ids
    assert "EV-UNIQUE-200" in s3.provenance_evidence_ids
    assert "EV-UNIQUE-300" in s4.provenance_evidence_ids

    # Repository must contain all 3 records
    assert repo.get_by_id("EV-SHARED-100") is not None
    assert repo.get_by_id("EV-UNIQUE-200") is not None
    assert repo.get_by_id("EV-UNIQUE-300") is not None


# ==============================================================================
# TEST 5: Strict Policy Gate & Tool Allowlist Under Concurrency
# ==============================================================================

def test_policy_gate_still_blocks_unauthorized_tools_concurrently():
    """Verify unauthorized or unregistered tool invocations fail-closed even when dispatched concurrently with safe tools."""
    registry = ToolRegistry()
    registry.register(EvidenceGeneratingTool())

    engine = TaskExecutionEngine(tool_registry=registry, max_workers=4)

    s1 = TaskStep(
        step_id="safe_step",
        description="Safe registered tool",
        step_type=StepType.RETRIEVAL,
        tool_name="evidence_gen_tool",
        tool_input={"evidence_id": "EV-SAFE-01", "lot_or_barcode": "LOT-1"},
    )
    s2 = TaskStep(
        step_id="unregistered_tool_step",
        description="Unauthorized / malicious tool invocation",
        step_type=StepType.RETRIEVAL,
        tool_name="unauthorized_system_bash_tool",
        tool_input={"cmd": "whoami"},
    )

    plan = TaskPlan(
        plan_id="plan_security_concurrent",
        goal="Test security allowlist enforcement under concurrency",
        steps=[s1, s2],
    )

    executed = engine.execute_plan(plan)
    assert executed.status == PlanStatus.FAILED
    assert s2.status == StepStatus.FAILED
    assert "not permitted" in s2.error_message or "unauthorized" in s2.error_message.lower() or "not registered" in s2.error_message.lower()


# ==============================================================================
# TEST 6: Critical Audit Fail-Closed Invariant Under Concurrency
# ==============================================================================

def test_audit_fail_closed_under_concurrency():
    """Verify that AuditPersistenceError and AuditChainIntegrityError in worker threads halt fail-closed."""
    registry = ToolRegistry()
    registry.register(EvidenceGeneratingTool())

    # Mock audit logger that raises AuditChainIntegrityError on specific event
    mock_audit = MagicMock()
    def _exploding_audit(event_type, *args, **kwargs):
        if event_type == "TASK_STEP_SUCCEEDED":
            raise AuditChainIntegrityError("Cryptographic sequence gap detected in audit chain!")
        return MagicMock()
    mock_audit.log_event.side_effect = _exploding_audit

    engine = TaskExecutionEngine(
        tool_registry=registry,
        audit_logger=mock_audit,
        max_workers=4,
    )

    s1 = TaskStep(
        step_id="s1_audit_fail",
        description="Step that triggers audit integrity failure",
        step_type=StepType.RETRIEVAL,
        tool_name="evidence_gen_tool",
        tool_input={"evidence_id": "EV-AUDIT-01", "lot_or_barcode": "LOT-AUDIT"},
    )

    plan = TaskPlan(
        plan_id="plan_audit_fail_closed",
        goal="Test audit fail-closed under concurrency",
        steps=[s1],
    )

    with pytest.raises(AuditChainIntegrityError, match="Cryptographic sequence gap"):
        engine.execute_plan(plan)


# ==============================================================================
# TEST 7: Timeout Enforcement Aborts Running Workers Cleanly
# ==============================================================================

def test_timeout_enforcement_aborts_running_workers():
    """Verify that slow workers exceeding step execution timeout are aborted cleanly without hanging the test suite."""
    registry = ToolRegistry()
    registry.register(SlowSleepTool())

    engine = TaskExecutionEngine(tool_registry=registry, max_workers=2)

    # Slow worker sleeps 3.0s, but step timeout is 0.2s
    s1 = TaskStep(
        step_id="slow_step",
        description="Slow step taking too long",
        step_type=StepType.RETRIEVAL,
        tool_name="slow_sleep_tool",
        tool_input={"sleep_duration": 3.0},
        timeout_seconds=0.5,
    )
    s2 = TaskStep(
        step_id="dependent_step",
        description="Step dependent on slow step",
        step_type=StepType.RETRIEVAL,
        tool_name="slow_sleep_tool",
        tool_input={"sleep_duration": 0.01},
        depends_on=["slow_step"],
    )

    plan = TaskPlan(
        plan_id="plan_timeout_abort",
        goal="Test step timeout abortion",
        steps=[s1, s2],
        max_duration_seconds=1.0,
    )

    t0 = time.perf_counter()
    executed = engine.execute_plan(plan)
    elapsed = time.perf_counter() - t0

    assert executed.status == PlanStatus.FAILED
    assert "timed out" in executed.error_message
    assert s1.status == StepStatus.BLOCKED
    assert s2.status == StepStatus.BLOCKED
    # Execution must finish well before the 3.0s sleep
    assert elapsed < 1.5, f"Timeout enforcement did not abort running worker promptly: took {elapsed:.2f}s"


# ==============================================================================
# TEST 8: Worker Pool Concurrency Bounding and Clean Shutdown
# ==============================================================================

def test_worker_pool_concurrency_bounding_and_clean_shutdown():
    """Verify TaskExecutionEngine respects max_workers upper limit and does not exceed concurrency bounds."""
    active_workers = 0
    max_observed_active = 0
    lock = threading.Lock()

    class BoundedWorkerInput(BaseModel):
        delay: float = 0.1

    class BoundedWorkerTool(BaseTool):
        name = "bounded_worker_tool"
        description = "Tracks concurrent active worker count."
        input_model = BoundedWorkerInput

        def run(self, tool_input: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ToolResult:
            nonlocal active_workers, max_observed_active
            with lock:
                active_workers += 1
                if active_workers > max_observed_active:
                    max_observed_active = active_workers

            time.sleep(0.08)

            with lock:
                active_workers -= 1

            return ToolResult(tool_name=self.name, success=True, data={"done": True})

    registry = ToolRegistry()
    registry.register(BoundedWorkerTool())

    # Limit pool to exactly 2 workers
    engine = TaskExecutionEngine(tool_registry=registry, max_workers=2)

    # 4 independent steps ready at the same time
    steps = [
        TaskStep(
            step_id=f"step_{i}",
            description=f"Step {i}",
            step_type=StepType.RETRIEVAL,
            tool_name="bounded_worker_tool",
            tool_input={"delay": 0.08},
        )
        for i in range(4)
    ]

    plan = TaskPlan(
        plan_id="plan_bounded_workers",
        goal="Verify max_workers is respected",
        steps=steps,
    )

    executed = engine.execute_plan(plan)
    assert executed.status == PlanStatus.COMPLETED
    assert all(s.status == StepStatus.SUCCEEDED for s in steps)
    # Peak concurrency must never exceed max_workers (2)
    assert max_observed_active <= 2, f"Active workers exceeded max_workers limit: {max_observed_active} > 2"


# ==============================================================================
# TEST 9: Deterministic Ordering Independent of Worker Completion Timings
# ==============================================================================

def test_deterministic_ordering_independent_of_worker_completion_time():
    """Verify that worker completion order (fast vs slow) does NOT alter deterministic state or context merging."""
    class VariableDelayInput(BaseModel):
        step_id: str
        delay: float
        val: str

    class VariableDelayTool(BaseTool):
        name = "variable_delay_tool"
        description = "Runs with variable delay."
        input_model = VariableDelayInput

        def run(self, tool_input: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ToolResult:
            validated = self.input_model.model_validate(tool_input)
            time.sleep(validated.delay)
            return ToolResult(
                tool_name=self.name,
                success=True,
                data={"step_id": validated.step_id, "val": validated.val},
            )

    registry = ToolRegistry()
    registry.register(VariableDelayTool())
    engine = TaskExecutionEngine(tool_registry=registry, max_workers=4)

    # In Plan A: Step 1 is Slow (0.08s), Step 2 is Fast (0.01s)
    # Step 2 will finish first in thread pool, but deterministic order in plan must be [s_slow, s_fast]
    s_slow = TaskStep(
        step_id="step_slow",
        description="Slow step finishing second",
        step_type=StepType.RETRIEVAL,
        tool_name="variable_delay_tool",
        tool_input={"step_id": "step_slow", "delay": 0.08, "val": "slow_result"},
    )
    s_fast = TaskStep(
        step_id="step_fast",
        description="Fast step finishing first",
        step_type=StepType.RETRIEVAL,
        tool_name="variable_delay_tool",
        tool_input={"step_id": "step_fast", "delay": 0.01, "val": "fast_result"},
    )

    plan = TaskPlan(
        plan_id="plan_deterministic_order",
        goal="Test deterministic ordering",
        steps=[s_slow, s_fast],
    )

    executed = engine.execute_plan(plan)
    assert executed.status == PlanStatus.COMPLETED
    assert executed.steps[0].step_id == "step_slow"
    assert executed.steps[1].step_id == "step_fast"
    assert executed.steps[0].status == StepStatus.SUCCEEDED
    assert executed.steps[1].status == StepStatus.SUCCEEDED
    assert executed.steps[0].output == {"step_id": "step_slow", "val": "slow_result"}
    assert executed.steps[1].output == {"step_id": "step_fast", "val": "fast_result"}


# ==============================================================================
# TEST 10: Late Worker Side-Effect Suppression After Timeout (Audit 11A.1)
# ==============================================================================

def test_late_worker_cannot_mutate_plan_or_save_evidence_after_timeout():
    """Verify that a worker finishing late after plan timeout CANNOT overwrite step status, save evidence, or mutate context."""
    class LateDelayedTool(BaseTool):
        name = "late_delayed_tool"
        description = "Sleeps past timeout and returns evidence."
        input_model = BaseModel

        def run(self, tool_input: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ToolResult:
            time.sleep(0.8)
            ev = EvidenceRecord(
                evidence_id="EV-LEAK-AFTER-TIMEOUT",
                source_id="src_leak",
                publisher="Leaky Publisher",
                entity_type="product_recall",
                raw_artifact_hash="c" * 64,
                review_status=ReviewStatus.REVIEWED,
            )
            return ToolResult(
                tool_name=self.name,
                success=True,
                data={"unauthorized_late_output": 9999},
                evidence_records=[ev],
            )

    registry = ToolRegistry()
    registry.register(LateDelayedTool())

    repo = InMemoryEvidenceRepository()
    engine = TaskExecutionEngine(tool_registry=registry, evidence_repository=repo, max_workers=2)

    step = TaskStep(
        step_id="step_slow_leak",
        description="Slow step that will finish after timeout",
        step_type=StepType.RETRIEVAL,
        tool_name="late_delayed_tool",
        timeout_seconds=0.5,
    )

    plan = TaskPlan(
        plan_id="plan_test_late_suppression",
        goal="Test that late worker cannot alter state after timeout",
        steps=[step],
        max_duration_seconds=30.0,
    )

    executed = engine.execute_plan(plan)
    assert executed.status == PlanStatus.FAILED
    assert step.status == StepStatus.BLOCKED
    assert "Cancelled due to step timeout." in step.error_message
    assert step.output is None

    # Wait for the slow worker thread to finish sleeping in background
    time.sleep(0.6)

    # Invariant checks: Late worker must NOT have corrupted step status, output, repo, or plan metadata
    assert step.status == StepStatus.BLOCKED, f"Late worker corrupted step status: {step.status}"
    assert step.output is None, f"Late worker populated output: {step.output}"
    assert repo.get_by_id("EV-LEAK-AFTER-TIMEOUT") is None, "Late worker leaked evidence into repository!"
    assert "EV-LEAK-AFTER-TIMEOUT" not in executed.metadata.get("collected_evidence", {}), "Late worker leaked evidence into metadata!"


# ==============================================================================
# TEST 11: Deep Context Isolation Prevents Nested Mutation Races (Audit 11A.1)
# ==============================================================================

def test_deep_context_isolation_prevents_nested_mutation_races():
    """Verify that deep context snapshot prevents concurrent workers from mutating nested shared structures."""
    class NestedMutatorInput(BaseModel):
        target_field: str
        new_val: str

    class NestedMutatorTool(BaseTool):
        name = "nested_mutator_tool"
        description = "Mutates nested context dictionary."
        input_model = NestedMutatorInput

        def run(self, tool_input: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ToolResult:
            validated = self.input_model.model_validate(tool_input)
            ctx = context or {}
            # Attempt to mutate nested dictionary in context
            nested = ctx.get("shared_payload", {})
            nested[validated.target_field] = validated.new_val
            time.sleep(0.04)
            return ToolResult(tool_name=self.name, success=True, data={"read_val": nested.get(validated.target_field)})

    registry = ToolRegistry()
    registry.register(NestedMutatorTool())
    engine = TaskExecutionEngine(tool_registry=registry, max_workers=2)

    initial_shared = {"target_a": "original_a", "target_b": "original_b"}

    s1 = TaskStep(
        step_id="step_mutator_1",
        description="Worker 1 mutating nested dict",
        step_type=StepType.RETRIEVAL,
        tool_name="nested_mutator_tool",
        tool_input={"target_field": "target_a", "new_val": "mutated_by_1"},
    )
    s2 = TaskStep(
        step_id="step_mutator_2",
        description="Worker 2 mutating nested dict",
        step_type=StepType.RETRIEVAL,
        tool_name="nested_mutator_tool",
        tool_input={"target_field": "target_b", "new_val": "mutated_by_2"},
    )

    plan = TaskPlan(
        plan_id="plan_deep_isolation",
        goal="Test deep context isolation",
        steps=[s1, s2],
    )

    executed = engine.execute_plan(plan, initial_context={"shared_payload": initial_shared})
    assert executed.status == PlanStatus.COMPLETED

    # The original initial_shared dictionary passed by caller must remain untouched
    assert initial_shared["target_a"] == "original_a", "Worker 1 mutated caller's nested dictionary!"
    assert initial_shared["target_b"] == "original_b", "Worker 2 mutated caller's nested dictionary!"


# ==============================================================================
# TEST 12: Audit Integrity Error Halts and Suppresses Sibling Side Effects (Audit 11A.1)
# ==============================================================================

def test_audit_integrity_error_halts_and_suppresses_sibling_side_effects():
    """Verify that when an audit integrity error strikes one worker, sibling side effects are suppressed fail-closed."""
    class SiblingLongTool(BaseTool):
        name = "sibling_long_tool"
        description = "Longer running sibling tool."
        input_model = BaseModel

        def run(self, tool_input: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ToolResult:
            time.sleep(0.4)
            ev = EvidenceRecord(
                evidence_id="EV-SIBLING-SHOULD-NOT-PERSIST",
                source_id="src_sibling",
                publisher="Pub",
                entity_type="recall",
                raw_artifact_hash="d" * 64,
                review_status=ReviewStatus.REVIEWED,
            )
            return ToolResult(tool_name=self.name, success=True, data={"done": True}, evidence_records=[ev])

    registry = ToolRegistry()
    registry.register(EvidenceGeneratingTool())
    registry.register(SiblingLongTool())

    mock_audit = MagicMock()
    def _selective_audit(event_type, payload=None, *args, **kwargs):
        step_id = payload.get("step_id") if payload else None
        if step_id == "s1_exploder" and event_type == "TASK_STEP_SUCCEEDED":
            raise AuditChainIntegrityError("Tampering detected on s1_exploder!")
        return MagicMock()
    mock_audit.log_event.side_effect = _selective_audit

    repo = InMemoryEvidenceRepository()
    engine = TaskExecutionEngine(
        tool_registry=registry,
        audit_logger=mock_audit,
        evidence_repository=repo,
        max_workers=2,
    )

    s1 = TaskStep(
        step_id="s1_exploder",
        description="Fast step that triggers audit error",
        step_type=StepType.RETRIEVAL,
        tool_name="evidence_gen_tool",
        tool_input={"evidence_id": "EV-FAST-1", "lot_or_barcode": "LOT-1"},
    )
    s2 = TaskStep(
        step_id="s2_sibling",
        description="Slower sibling that would finish after audit error",
        step_type=StepType.RETRIEVAL,
        tool_name="sibling_long_tool",
        tool_input={},
    )

    plan = TaskPlan(
        plan_id="plan_audit_sibling_suppression",
        goal="Test audit failure halts plan and suppresses sibling",
        steps=[s1, s2],
    )

    with pytest.raises(AuditChainIntegrityError, match="Tampering detected"):
        engine.execute_plan(plan)

    # Plan status must be marked FAILED
    assert plan.status == PlanStatus.FAILED
    assert "Critical audit failure" in plan.error_message

    # Wait for s2 thread in background to exit
    time.sleep(0.5)

    # Invariant: s2 evidence must NOT be in repo
    assert repo.get_by_id("EV-SIBLING-SHOULD-NOT-PERSIST") is None, "Sibling evidence was saved after audit fail-closed!"

