"""Phase 19.11 Typed Schemas for Task Decomposition, Planning, Tool Selection, Verification, and Quality Control."""

from __future__ import annotations

from enum import Enum
from typing import Any, Dict, List, Literal, Optional
import uuid
from pydantic import BaseModel, ConfigDict, Field

from packages.schemas.plan import PlanStatus, StepStatus, StepType


class TaskComplexity(str, Enum):
    """Estimated complexity tier of a user request."""

    SIMPLE = "simple"
    MODERATE = "moderate"
    COMPLEX = "complex"
    UNSUPPORTED = "unsupported"


class RiskTier(str, Enum):
    """Domain & safety risk tier for a decomposed task or tool."""

    LOW = "low"
    ELEVATED = "elevated"
    HIGH = "high"
    CRITICAL = "critical"


class VerificationState(str, Enum):
    """Explicit Phase 19.11 epistemic verification outcomes."""

    VERIFIED = "VERIFIED"
    PARTIALLY_VERIFIED = "PARTIALLY_VERIFIED"
    UNVERIFIED = "UNVERIFIED"
    CONFLICTING_EVIDENCE = "CONFLICTING_EVIDENCE"
    INSUFFICIENT_INFORMATION = "INSUFFICIENT_INFORMATION"


class ToolMetadata(BaseModel):
    """Structured metadata exposed by registered tools for intelligent selection & gating."""

    model_config = ConfigDict(extra="forbid")

    tool_name: str
    description: str
    input_schema: Dict[str, Any] = Field(default_factory=dict)
    output_schema: Dict[str, Any] = Field(default_factory=dict)
    required_permissions: List[str] = Field(default_factory=lambda: ["read"])
    risk_classification: RiskTier = Field(default=RiskTier.LOW)
    timeout_seconds: float = Field(default=10.0, ge=0.5, le=300.0)
    available: bool = Field(default=True)
    availability_reason: Optional[str] = Field(default=None)
    expected_output_type: str = Field(default="json")
    cost_tier: Literal["low", "medium", "high"] = Field(default="low")
    is_idempotent: bool = Field(default=True)
    capabilities: List[str] = Field(default_factory=list)


class ToolSelectionDecision(BaseModel):
    """Traceable justification for why a tool was chosen or rejected for a subtask."""

    model_config = ConfigDict(extra="forbid")

    subtask_id: str
    selected_tool: Optional[str] = None
    reason: str
    score: float = Field(default=0.0, ge=0.0)
    permission_checked: bool = False
    policy_allowed: bool = False
    fallback_tool: Optional[str] = None
    rejected_candidates: Dict[str, str] = Field(default_factory=dict)


class SubtaskSpec(BaseModel):
    """Individual structured subtask within a decomposed task plan."""

    model_config = ConfigDict(extra="forbid")

    subtask_id: str = Field(..., min_length=1)
    title: str = Field(..., min_length=1)
    description: str = Field(..., min_length=1)
    step_type: StepType = Field(default=StepType.RETRIEVAL)
    dependencies: List[str] = Field(default_factory=list)
    required_inputs: List[str] = Field(default_factory=list)
    missing_inputs: List[str] = Field(default_factory=list)
    tool_input: Dict[str, Any] = Field(default_factory=dict)
    candidate_tools: List[str] = Field(default_factory=list)
    selected_tool: Optional[str] = Field(default=None)
    selection_reason: Optional[str] = Field(default=None)
    completion_condition: str = Field(default="Subtask produces validated output.")
    supported: bool = Field(default=True)
    unsupported_reason: Optional[str] = Field(default=None)
    requires_llm: bool = Field(default=False)
    allow_parallel: bool = Field(default=False)
    timeout_seconds: float = Field(default=30.0, ge=0.5, le=300.0)
    max_retries: int = Field(default=2, ge=0, le=5)
    status: StepStatus = Field(default=StepStatus.PENDING)


class StructuredTaskPlan(BaseModel):
    """Comprehensive Phase 19.11 structured decomposition and execution plan."""

    model_config = ConfigDict(extra="forbid")

    task_id: str = Field(default_factory=lambda: f"tsk_{uuid.uuid4().hex[:10]}")
    objective: str = Field(..., min_length=1)
    subtasks: List[SubtaskSpec] = Field(default_factory=list)
    dependencies: Dict[str, List[str]] = Field(default_factory=dict)
    required_inputs: Dict[str, Any] = Field(default_factory=dict)
    missing_inputs: List[str] = Field(default_factory=list)
    selected_tools: List[str] = Field(default_factory=list)
    completion_conditions: List[str] = Field(default_factory=list)
    risk_level: RiskTier = Field(default=RiskTier.LOW)
    status: PlanStatus = Field(default=PlanStatus.DRAFT)

    complexity: TaskComplexity = Field(default=TaskComplexity.SIMPLE)
    domains: List[str] = Field(default_factory=list)
    expected_final_result: str = Field(default="Evidence-grounded answer addressing user objective.")
    impossible_subtasks: List[str] = Field(default_factory=list)
    planning_iterations: int = Field(default=1, ge=1)
    max_steps: int = Field(default=10, ge=1, le=25)
    max_duration_seconds: float = Field(default=300.0, ge=1.0, le=1800.0)
    estimated_context_tokens: int = Field(default=0, ge=0)
    execution_stages: List[List[str]] = Field(default_factory=list)
    validation_errors: List[str] = Field(default_factory=list)
    is_valid: bool = Field(default=False)
    metadata: Dict[str, Any] = Field(default_factory=dict)


class EvidenceVerificationReport(BaseModel):
    """Structured audit report produced between execution and final response."""

    model_config = ConfigDict(extra="forbid")

    state: VerificationState
    evidence_exists: bool
    source_identifiable: bool
    evidence_relevant: bool
    sufficiently_complete: bool
    evidence_consistent: bool
    follows_from_evidence: bool
    calculations_valid: bool
    identifiers_preserved: bool
    assumptions_identified: bool = True
    completion_conditions_met: bool
    missing_conditions: List[str] = Field(default_factory=list)
    assumptions: List[str] = Field(default_factory=list)
    evidence_references: List[str] = Field(default_factory=list)
    conflicts_detected: List[str] = Field(default_factory=list)
    ocr_ambiguities: List[str] = Field(default_factory=list)
    diagnostics: List[str] = Field(default_factory=list)
    calibrated_confidence: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    methodology_note: str = Field(
        default="Deterministic methodological rubric over retrieved evidence, identifiers, conflicts, freshness, and calculations."
    )


class OutputQualityReport(BaseModel):
    """Output quality gate assessment covering completeness, language, consistency, and uncertainty."""

    model_config = ConfigDict(extra="forbid")

    passed: bool
    completeness_ok: bool
    language_ok: bool
    evidence_relevant_ok: bool
    logical_consistency_ok: bool
    structured_output_valid: bool
    uncertainty_disclosed: bool
    missing_fields: List[str] = Field(default_factory=list)
    unsupported_claims: List[str] = Field(default_factory=list)
    contradictions: List[str] = Field(default_factory=list)
    retries_used: int = Field(default=0, ge=0)
    issues: List[str] = Field(default_factory=list)


class StructuredReasoningSections(BaseModel):
    """Mandatory separation of facts, inferences, assumptions, unknowns, and next steps."""

    model_config = ConfigDict(extra="forbid")

    verified_facts: List[str] = Field(default_factory=list)
    reasonable_inferences: List[str] = Field(default_factory=list)
    assumptions: List[str] = Field(default_factory=list)
    unknown_information: List[str] = Field(default_factory=list)
    recommended_next_steps: List[str] = Field(default_factory=list)


class AuditableReasoningArtifact(BaseModel):
    """Concise, auditable reasoning record exposing zero private `<think>` chain-of-thought."""

    model_config = ConfigDict(extra="forbid")

    task_interpretation: str
    assumptions: List[str] = Field(default_factory=list)
    execution_plan: List[str] = Field(default_factory=list)
    selected_tools: List[Dict[str, str]] = Field(default_factory=list)
    evidence_collected: List[str] = Field(default_factory=list)
    validation_results: Dict[str, Any] = Field(default_factory=dict)
    identified_uncertainty: List[str] = Field(default_factory=list)
    final_conclusion: str


class AdvancedReasoningResult(BaseModel):
    """Unified Phase 19.11 end-to-end reasoning, verification, quality, and telemetry output."""

    model_config = ConfigDict(extra="forbid")

    execution_id: str = Field(default_factory=lambda: f"adv_{uuid.uuid4().hex[:10]}")
    query: str
    language: Literal["vi", "en", "zh"] = "vi"
    status: Literal["completed", "clarification_required", "blocked", "partial", "failed"]
    verification_state: VerificationState
    final_output_text: str
    structured_json: Optional[Dict[str, Any]] = None
    sections: StructuredReasoningSections
    audit_artifact: AuditableReasoningArtifact
    plan: StructuredTaskPlan
    tool_decisions: List[ToolSelectionDecision] = Field(default_factory=list)
    verification_report: EvidenceVerificationReport
    quality_report: OutputQualityReport
    policy_verdict: str = "unknown"
    can_publish: bool = False
    llm_calls: int = 0
    tool_calls: int = 0
    cache_hits: int = 0
    queue_wait_ms: float = 0.0
    inference_ms: float = 0.0
    total_latency_ms: float = 0.0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_usd: float = 0.0
    private_reasoning_exposed: bool = False
    error_history: List[Dict[str, Any]] = Field(default_factory=list)
    replan_count: int = 0
