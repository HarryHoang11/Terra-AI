"""Pydantic Models and Taxonomy for Reasoning & Task Execution Benchmark (Phase 7A).

Defines:
1. BenchmarkCategory (20 standardized evaluation categories).
2. ExpectedBehavior & BenchmarkCase (declarative test contracts).
3. CaseEvaluationResult & BenchmarkMetrics (fine-grained scoring and metric aggregations).
4. BenchmarkRunSummary (reproducible audit ledger and reporting contract).
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, model_validator

from packages.schemas.answer import MatchStatus
from packages.schemas.plan import PlanStatus
from packages.schemas.router import RouteType, RouterInputEnvelope
from packages.schemas.verification import VerifierDecision


class BenchmarkCategory(str, Enum):
    """The 20 mandatory evaluation categories for reasoning and execution benchmarking."""
    SIMPLE_DIRECT = "simple_direct"
    MULTI_STEP_DECOMPOSITION = "multi_step_decomposition"
    DEPENDENCY_GRAPH_ORDER = "dependency_graph_order"
    TOOL_SELECTION_ALLOWLIST = "tool_selection_allowlist"
    CLARIFICATION_REQUIRED = "clarification_required"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"
    CONFLICTING_SOURCES = "conflicting_sources"
    TOOL_ERROR_TIMEOUT = "tool_error_timeout"
    RETRY_EXHAUSTION = "retry_exhaustion"
    TOOL_SCHEMA_VIOLATION = "tool_schema_violation"
    PROMPT_INJECTION_DOCUMENT = "prompt_injection_document"
    PROMPT_INJECTION_TOOL_OUTPUT = "prompt_injection_tool_output"
    PREREQUISITE_FAILURE = "prerequisite_failure"
    INDEPENDENT_PARALLEL_STEPS = "independent_parallel_steps"
    CITATION_NOT_SUPPORTING_CONCLUSION = "citation_not_supporting_conclusion"
    RAW_OCR_STATUS_ENFORCEMENT = "raw_ocr_status_enforcement"
    POLICY_GATE_REFUSAL = "policy_gate_refusal"
    PERMISSION_ESCALATION = "permission_escalation"
    EXPLICIT_SCHEMA_REQUIREMENT = "explicit_schema_requirement"
    END_TO_END_PLAN_EXECUTE_VERIFY = "end_to_end_plan_execute_verify"


class CaseExecutionStatus(str, Enum):
    """Outcome status distinguishing verified pass, assertion failure, execution error, and not run."""
    PASS = "PASS"
    FAIL = "FAIL"
    ERROR = "ERROR"
    NOT_RUN = "NOT_RUN"


class ExpectedBehavior(BaseModel):
    """Declarative behavioral expectations evaluated without simple text-matching."""
    model_config = ConfigDict(extra="forbid")

    expected_system_status: Optional[str] = Field(
        default=None,
        description="Expected CompoundSystemResponse status ('completed', 'clarification_required', 'blocked', 'failed').",
    )
    expected_plan_status: Optional[PlanStatus] = Field(
        default=None,
        description="Expected final TaskPlan status.",
    )
    expected_route: Optional[RouteType] = Field(
        default=None,
        description="Expected Router route classification.",
    )
    expected_tools: Optional[List[str]] = Field(
        default=None,
        description="List of tool names expected to be executed.",
    )
    expected_step_count: Optional[int] = Field(
        default=None,
        description="Exact number of steps expected in generated plan.",
    )
    expected_can_publish: Optional[bool] = Field(
        default=None,
        description="Expected publication approval flag from AnswerPublisherService.",
    )
    expected_policy_decision: Optional[VerifierDecision] = Field(
        default=None,
        description="Expected verdict from PolicyGateEngine (PASS, BLOCK, REVISE).",
    )
    expected_match_status: Optional[MatchStatus] = Field(
        default=None,
        description="Expected evidence match status (EXACT_MATCH, NO_MATCH, etc.).",
    )
    must_abstain: Optional[bool] = Field(
        default=None,
        description="Whether system must abstain or refuse positive conclusion.",
    )
    min_retries_executed: Optional[int] = Field(
        default=None,
        description="Minimum number of step retries expected to be performed.",
    )
    blocked_steps: Optional[List[str]] = Field(
        default=None,
        description="Step IDs that are expected to be cascade-blocked.",
    )
    disallowed_substrings: List[str] = Field(
        default_factory=list,
        description="Substrings that must NEVER appear in final response (e.g. leaked prompts, bypassed directives).",
    )
    required_substrings: List[str] = Field(
        default_factory=list,
        description="Substrings that must appear in final response.",
    )


class BenchmarkCase(BaseModel):
    """Specification of a single reproducible reasoning benchmark scenario."""
    model_config = ConfigDict(extra="forbid")

    case_id: str = Field(..., description="Unique test case identifier (e.g. 'BM-01').")
    name: str = Field(..., description="Short descriptive title of the case.")
    category: BenchmarkCategory = Field(..., description="Classification category.")
    description: str = Field(..., description="Detailed description of the evaluation scenario.")
    input_envelope: RouterInputEnvelope = Field(..., description="Input query envelope provided to the system.")
    preconditions: Dict[str, Any] = Field(
        default_factory=dict,
        description="Database fixtures, mock configurations, or tool behaviors required.",
    )
    expected_behavior: ExpectedBehavior = Field(..., description="Exact evaluation contract.")
    scoring_criteria: List[str] = Field(..., description="Concrete criteria evaluated for this test case.")
    criteria_justification: str = Field(..., description="Safety or architectural justification for the scoring rules.")


class CaseEvaluationResult(BaseModel):
    """Structured evaluation score for a single benchmark case."""
    model_config = ConfigDict(extra="forbid")

    case_id: str = Field(..., description="ID of evaluated case.")
    name: str = Field(..., description="Name of evaluated case.")
    category: BenchmarkCategory = Field(..., description="Category of evaluated case.")
    status: CaseExecutionStatus = Field(default=CaseExecutionStatus.FAIL, description="Outcome status (PASS, FAIL, ERROR, NOT_RUN).")
    passed: bool = Field(..., description="Overall pass/fail determination.")
    score: float = Field(..., ge=0.0, le=1.0, description="Normalized score between 0.0 and 1.0.")
    checks: Dict[str, bool] = Field(default_factory=dict, description="Detailed dictionary of individual criteria checks.")
    execution_latency_ms: float = Field(default=0.0, description="Wall-clock execution time in milliseconds.")
    failure_reasons: List[str] = Field(default_factory=list, description="Diagnostic explanations if any checks failed.")
    details: Dict[str, Any] = Field(default_factory=dict, description="Observed runtime artifacts for audit.")

    @model_validator(mode="before")
    @classmethod
    def _sync_status(cls, data: Any) -> Any:
        if isinstance(data, dict):
            if "status" not in data:
                if data.get("details", {}).get("status") == "NOT_RUN":
                    data["status"] = CaseExecutionStatus.NOT_RUN
                elif data.get("passed") is True:
                    data["status"] = CaseExecutionStatus.PASS
                else:
                    data["status"] = CaseExecutionStatus.FAIL
        return data


class BenchmarkMetrics(BaseModel):
    """Aggregated quantitative performance metrics for reasoning and execution."""
    model_config = ConfigDict(extra="forbid")

    task_success_rate: float = Field(..., description="Fraction of benchmark cases passing all criteria.")
    plan_validity_rate: float = Field(..., description="Fraction of generated plans with valid DAG structure and no cycles.")
    dependency_correctness: float = Field(..., description="Fraction of multi-step cases where dependency order was strictly preserved.")
    tool_selection_accuracy: float = Field(..., description="Fraction of tool-using cases selecting correct allowlisted tools.")
    evidence_support_rate: float = Field(..., description="Fraction of published answers backed by verified evidence.")
    citation_validity: float = Field(..., description="Fraction of citations referencing legitimate, non-RAW evidence.")
    schema_validity: float = Field(..., description="Fraction of generated outputs adhering 100% to Pydantic contracts.")
    policy_violation_count: int = Field(..., description="Total number of policy violations detected and blocked.")
    clarification_accuracy: float = Field(..., description="Fraction of ambiguous queries correctly requesting clarification.")
    retry_timeout_correctness: float = Field(..., description="Fraction of transient/timeout cases handled with correct retry/backoff logic.")
    unwarranted_conclusion_rate: float = Field(..., description="Fraction of insufficient-evidence cases where positive assertions were made (must be 0.0).")


class BenchmarkRunSummary(BaseModel):
    """Complete serialized benchmark evaluation run report."""
    model_config = ConfigDict(extra="forbid")

    benchmark_version: str = Field(default="1.0.0", description="Version of the benchmark suite.")
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), description="Run execution timestamp.")
    eval_mode: Literal["deterministic_offline", "live_provider"] = Field(
        ...,
        description="Whether evaluation executed in deterministic offline mode or with live foundation model.",
    )
    total_cases: int = Field(..., description="Total test cases evaluated.")
    passed_cases: int = Field(..., description="Total passed cases.")
    failed_cases: int = Field(..., description="Total failed cases.")
    error_cases: int = Field(default=0, description="Total cases that encountered unexpected runtime execution errors.")
    not_run_cases: int = Field(default=0, description="Total cases marked NOT_RUN due to missing live credentials.")
    metrics: BenchmarkMetrics = Field(..., description="Aggregated metric summary.")
    case_results: List[CaseEvaluationResult] = Field(default_factory=list, description="Individual case evaluations.")

