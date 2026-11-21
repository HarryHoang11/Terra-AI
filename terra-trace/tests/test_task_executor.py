"""Unit and Integration Tests for Task Execution Engine and Safe Tools (Phase 6.3).

Validates:
1. ToolRegistry allowlist enforcement (unknown tools blocked fail-closed).
2. SSRF prevention and size capping in WebSearchFetcherTool.
3. Step state transitions (PENDING -> RUNNING -> SUCCEEDED / FAILED / BLOCKED).
4. Cascading failure and dependency gating.
5. Transient error retry vs permanent error immediate failure.
6. Global plan timeout enforcement.
7. Ephemeral context and evidence propagation between steps.
"""

from datetime import datetime, timezone
import pytest
from pydantic import BaseModel

from packages.audit.privacy_logger import PrivacyAuditLogger
from packages.orchestrator.executor import TaskExecutionEngine
from packages.orchestrator.tools import (
    BaseTool,
    OCRInspectionTool,
    PolicyCheckTool,
    RAGRetrievalTool,
    ToolRegistry,
    ToolResult,
    WebSearchFetcherTool,
    create_default_tool_registry,
)
from packages.schemas.answer import GroundedAnswer, GroundedCitation, SynthesizedClaim
from packages.schemas.evidence import EvidenceRecord, ReviewStatus
from packages.schemas.plan import PlanStatus, StepStatus, StepType, TaskPlan, TaskStep
from services.retrieval.repository_contract import InMemoryEvidenceRepository
from services.vision.extraction import MockOCREngine


def _create_sample_evidence(evidence_id: str = "ev_test_001", lot: str = "LOT-123") -> EvidenceRecord:
    return EvidenceRecord(
        evidence_id=evidence_id,
        source_id="src_test",
        publisher="Bộ Y Tế - Cục An toàn Thực phẩm",
        entity_type="product",
        lot_or_barcode=lot,
        fetched_at=datetime.now(timezone.utc),
        raw_artifact_hash="a" * 64,
        review_status=ReviewStatus.REVIEWED,
    )


# ============================================================================
# Tool Registry & Safe Tool Unit Tests
# ============================================================================

def test_tool_registry_blocks_unregistered_tools():
    """Verify registry strictly blocks arbitrary or unregistered tool calls."""
    registry = ToolRegistry()
    res = registry.execute("malicious_shell_tool", {"cmd": "whoami"})

    assert res.success is False
    assert "not in allowed tool registry" in res.error
    assert res.is_transient_error is False


def test_web_fetcher_tool_blocks_ssrf_targets():
    """Verify WebSearchFetcherTool blocks private IP and cloud metadata endpoints."""
    web_tool = WebSearchFetcherTool()

    # AWS/GCP metadata IP
    res_metadata = web_tool.run({"url": "http://169.254.169.254/latest/meta-data/"})
    assert res_metadata.success is False
    assert "SSRF" in res_metadata.error
    assert res_metadata.is_transient_error is False

    # Loopback IP
    res_loopback = web_tool.run({"url": "http://127.0.0.1:8080/admin"})
    assert res_loopback.success is False
    assert "SSRF" in res_loopback.error
    assert res_loopback.is_transient_error is False

    # Private class A
    res_private = web_tool.run({"url": "http://10.0.0.1/status"})
    assert res_private.success is False
    assert "SSRF" in res_private.error
    assert res_private.is_transient_error is False


def test_rag_retrieval_tool_execution():
    """Verify RAG retrieval tool retrieves records from repository by lot."""
    repo = InMemoryEvidenceRepository()
    ev = _create_sample_evidence(evidence_id="ev_rag_999", lot="LOT-TARGET")
    repo.save(ev)

    rag_tool = RAGRetrievalTool(evidence_repository=repo)
    res = rag_tool.run({"lot_or_barcode": "LOT-TARGET"})

    assert res.success is True
    assert res.data["count"] == 1
    assert res.data["evidence_ids"] == ["ev_rag_999"]
    assert len(res.evidence_records) == 1
    assert res.evidence_records[0].lot_or_barcode == "LOT-TARGET"


def test_ocr_inspection_tool_with_mock_engine():
    """Verify OCR tool executes image extraction and produces EvidenceRecord."""
    mock_engine = MockOCREngine(default_response="THƯƠNG HIỆU: Vinamilk\nSỐ LÔ: LOT-VNM-2026\nHSD: 20/12/2026")
    ocr_tool = OCRInspectionTool(ocr_engine=mock_engine)

    # Valid dummy PNG header bytes
    dummy_png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 100
    import base64
    b64_png = base64.b64encode(dummy_png).decode("utf-8")

    res = ocr_tool.run({"image_bytes_base64": b64_png})
    assert res.success is True
    assert "LOT-VNM-2026" in res.data["raw_ocr_text"]
    assert len(res.evidence_records) == 1
    assert res.evidence_records[0].extraction_method.value == "vlm_extractor"


# ============================================================================
# Execution Engine State Machine & Retry Tests
# ============================================================================

class DummyTransientFailTool(BaseTool):
    """Tool that fails transiently N times then succeeds."""
    name = "flaky_tool"
    description = "Simulates transient network/timeout glitches."
    input_model = BaseModel

    def __init__(self, fail_count: int = 1):
        self.fail_count = fail_count
        self.attempts = 0

    def run(self, tool_input, context=None):
        self.attempts += 1
        if self.attempts <= self.fail_count:
            return ToolResult(
                tool_name=self.name,
                success=False,
                error="Transient socket timeout",
                is_transient_error=True,
            )
        return ToolResult(
            tool_name=self.name,
            success=True,
            data={"status": "recovered", "attempt": self.attempts},
        )


def test_executor_retries_transient_failures():
    """Verify that transient failures are retried and eventually succeed."""
    registry = ToolRegistry()
    flaky = DummyTransientFailTool(fail_count=1)
    registry.register(flaky)

    logger = PrivacyAuditLogger()
    executor = TaskExecutionEngine(tool_registry=registry, audit_logger=logger)

    step = TaskStep(
        step_id="step_flaky",
        description="Flaky step",
        step_type=StepType.RETRIEVAL,
        tool_name="flaky_tool",
        max_retries=2,
    )
    plan = TaskPlan(plan_id="plan_retry_test", goal="Test retries", steps=[step])

    executed = executor.execute_plan(plan)
    assert executed.status == PlanStatus.COMPLETED
    assert executed.steps[0].status == StepStatus.SUCCEEDED
    assert executed.steps[0].retry_count == 1
    assert executed.steps[0].output["attempt"] == 2


def test_executor_permanent_error_no_retry():
    """Verify that permanent errors fail immediately without wasting retries."""
    registry = ToolRegistry()
    # Tool not in registry triggers permanent error
    executor = TaskExecutionEngine(tool_registry=registry)

    step = TaskStep(
        step_id="step_unknown",
        description="Unknown tool step",
        step_type=StepType.RETRIEVAL,
        tool_name="non_existent_tool",
        max_retries=3,
    )
    plan = TaskPlan(plan_id="plan_perm_fail", goal="Test perm failure", steps=[step])

    executed = executor.execute_plan(plan)
    assert executed.status == PlanStatus.FAILED
    assert executed.steps[0].status == StepStatus.FAILED
    assert executed.steps[0].retry_count == 0  # Zero retries because non-transient


def test_executor_cascading_failure_blocks_dependents():
    """Verify that when Step 1 fails, Step 2 is marked BLOCKED and not executed."""
    registry = ToolRegistry()
    executor = TaskExecutionEngine(tool_registry=registry)

    step_1 = TaskStep(
        step_id="step_1_fails",
        description="Step 1 that fails",
        step_type=StepType.RETRIEVAL,
        tool_name="missing_tool",
    )
    step_2 = TaskStep(
        step_id="step_2_dependent",
        description="Step 2 depending on step 1",
        step_type=StepType.SYNTHESIS,
        depends_on=["step_1_fails"],
    )
    plan = TaskPlan(plan_id="plan_cascade", goal="Test cascade", steps=[step_1, step_2])

    executed = executor.execute_plan(plan)
    assert executed.status == PlanStatus.FAILED
    assert executed.steps[0].status == StepStatus.FAILED
    assert executed.steps[1].status == StepStatus.BLOCKED
    assert "Dependency" in executed.steps[1].error_message


def test_executor_global_timeout_enforcement():
    """Verify global plan timeout terminates execution fail-closed."""
    class SleepingTool(BaseTool):
        name = "sleeping_tool"
        description = "Sleeps for a duration."
        input_model = BaseModel

        def run(self, tool_input, context=None):
            import time
            time.sleep(1.1)
            return ToolResult(tool_name=self.name, success=True, data={"done": True})

    registry = ToolRegistry()
    registry.register(SleepingTool())
    executor = TaskExecutionEngine(tool_registry=registry)

    # 3 sequential steps where step 1 takes 1.1s while max plan duration is 1.0s
    s1 = TaskStep(step_id="s1", description="S1", step_type=StepType.RETRIEVAL, tool_name="sleeping_tool")
    s2 = TaskStep(step_id="s2", description="S2", step_type=StepType.RETRIEVAL, tool_name="sleeping_tool", depends_on=["s1"])
    s3 = TaskStep(step_id="s3", description="S3", step_type=StepType.RETRIEVAL, tool_name="sleeping_tool", depends_on=["s2"])

    plan = TaskPlan(
        plan_id="plan_timeout_test",
        goal="Test plan timeout",
        steps=[s1, s2, s3],
        max_duration_seconds=1.0,  # Timeout after step 1 finishes
    )

    executed = executor.execute_plan(plan)
    assert executed.status == PlanStatus.FAILED
    assert "timed out" in executed.error_message
    assert executed.steps[0].status == StepStatus.SUCCEEDED
    assert executed.steps[1].status == StepStatus.BLOCKED
    assert executed.steps[2].status == StepStatus.BLOCKED


def test_executor_independent_steps_preserve_state_and_context():
    """Verify that multiple independent steps execute cleanly without state corruption or collision."""
    class EchoTool(BaseTool):
        name = "echo_tool"
        description = "Echoes input."
        input_model = BaseModel

        def run(self, tool_input, context=None, **kwargs):
            val = tool_input.get("val")
            return ToolResult(tool_name=self.name, success=True, data={"echo": val})

    registry = ToolRegistry()
    registry.register(EchoTool())
    executor = TaskExecutionEngine(tool_registry=registry)

    # Two independent parallel-safe steps (level 0)
    step_1a = TaskStep(
        step_id="step_1a",
        description="Independent step A",
        step_type=StepType.RETRIEVAL,
        tool_name="echo_tool",
        tool_input={"val": "data_A"},
        depends_on=[],
        allow_parallel=True,
    )
    step_1b = TaskStep(
        step_id="step_1b",
        description="Independent step B",
        step_type=StepType.RETRIEVAL,
        tool_name="echo_tool",
        tool_input={"val": "data_B"},
        depends_on=[],
        allow_parallel=True,
    )
    # Dependent step combining both (level 1)
    step_2 = TaskStep(
        step_id="step_2_join",
        description="Join step",
        step_type=StepType.SYNTHESIS,
        tool_name=None,
        tool_input={"query": "aggregate"},
        depends_on=["step_1a", "step_1b"],
    )

    plan = TaskPlan(
        plan_id="plan_independent_steps",
        goal="Test independent step execution",
        steps=[step_1a, step_1b, step_2],
    )

    executed = executor.execute_plan(plan)
    assert executed.status == PlanStatus.COMPLETED
    assert executed.steps[0].status == StepStatus.SUCCEEDED
    assert executed.steps[0].output == {"echo": "data_A"}
    assert executed.steps[1].status == StepStatus.SUCCEEDED
    assert executed.steps[1].output == {"echo": "data_B"}
    assert executed.steps[2].status == StepStatus.SUCCEEDED


def test_compound_system_error_before_publication_halts_fail_closed():
    """Verify that an unrecoverable failure prior to publication halts pipeline and releases safe fallback."""
    from packages.orchestrator.compound_system import CompoundAISystem
    from packages.schemas.router import RouterInputEnvelope

    class ExplodingTool(BaseTool):
        name = "rag_retrieval"
        description = "Explodes with critical error"
        input_model = BaseModel

        def run(self, tool_input, context=None, **kwargs):
            return ToolResult(
                tool_name=self.name,
                success=False,
                error="Fatal memory bus corruption",
                is_transient_error=False,
            )

    registry = ToolRegistry()
    registry.register(ExplodingTool())
    system = CompoundAISystem(tool_registry=registry)

    envelope = RouterInputEnvelope(
        request_id="req_fail_pre_pub",
        user_query="Kiểm tra thông tin thu hồi lô LOT-CRASH-01",
    )

    res = system.process(envelope)
    assert res.status == "failed"
    assert res.publish_response is None
    assert "Thông báo an toàn" in res.final_output_text
    assert res.plan.status == PlanStatus.FAILED

