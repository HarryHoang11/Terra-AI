"""Task Planning and Execution State Machine Schemas (Phase 6).

Defines the core Pydantic contracts for:
1. Step and Plan state machine lifecycles (PENDING, RUNNING, SUCCEEDED, FAILED, BLOCKED, CANCELLED).
2. Directed Acyclic Graph (DAG) task steps with explicit dependency management.
3. Strict typed tool execution envelopes and security bounds.
4. Provenance tracking linking step outputs to EvidenceRecord IDs and audit hashes.
"""

from __future__ import annotations

from enum import Enum
from typing import Any, Dict, List, Literal, Optional, Set, Tuple
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class StepStatus(str, Enum):
    """Lifecycle states for individual task execution steps."""
    PENDING = "pending"
    READY = "ready"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    BLOCKED = "blocked"
    SKIPPED = "skipped"
    CANCELLED = "cancelled"


class PlanStatus(str, Enum):
    """Lifecycle states for the overall Compound AI task plan."""
    DRAFT = "draft"
    READY = "ready"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    BLOCKED = "blocked"
    CANCELLED = "cancelled"
    CLARIFICATION_REQUIRED = "clarification_required"


class StepType(str, Enum):
    """Categorization of task step operations."""
    RETRIEVAL = "retrieval"
    OCR_EXTRACTION = "ocr_extraction"
    WEB_VERIFICATION = "web_verification"
    SYNTHESIS = "synthesis"
    POLICY_GATE = "policy_gate"
    VERIFICATION = "verification"
    CLARIFICATION = "clarification"


class TaskStep(BaseModel):
    """Single discrete execution node within a task plan DAG."""
    model_config = ConfigDict(extra="forbid")

    step_id: str = Field(..., description="Stable unique step identifier within plan (e.g. 'step_1').")
    description: str = Field(..., description="Human-readable purpose of this step.")
    step_type: StepType = Field(..., description="Classification of the step operation.")
    tool_name: Optional[str] = Field(default=None, description="Registered tool name to execute, if tool-based.")
    tool_input: Dict[str, Any] = Field(default_factory=dict, description="Input parameters passed to the tool.")
    depends_on: List[str] = Field(default_factory=list, description="IDs of steps that must succeed before this step runs.")
    allow_parallel: bool = Field(default=False, description="True if this step can execute concurrently with peers.")
    timeout_seconds: float = Field(default=10.0, ge=0.5, le=300.0, description="Per-step execution timeout.")
    max_retries: int = Field(default=2, ge=0, le=5, description="Maximum retry attempts on transient failures.")
    status: StepStatus = Field(default=StepStatus.PENDING, description="Current lifecycle state of the step.")
    output: Optional[Dict[str, Any]] = Field(default=None, description="Structured verified output produced by step.")
    error_message: Optional[str] = Field(default=None, description="Diagnostic error details if step failed.")
    retry_count: int = Field(default=0, description="Number of retry attempts executed so far.")
    latency_ms: float = Field(default=0.0, description="Execution duration in milliseconds.")
    provenance_evidence_ids: List[str] = Field(default_factory=list, description="Evidence IDs utilized or produced.")

    @field_validator("step_id")
    @classmethod
    def validate_step_id(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("step_id cannot be empty.")
        # Ensure alphanumeric with underscore or hyphen
        cleaned = v.strip()
        if not all(c.isalnum() or c in ("_", "-") for c in cleaned):
            raise ValueError(f"step_id '{v}' contains invalid characters. Must be alphanumeric with '_' or '-'.")
        return cleaned


class TaskPlan(BaseModel):
    """Complete multi-step execution plan represented as a Directed Acyclic Graph (DAG)."""
    model_config = ConfigDict(extra="forbid")

    plan_id: str = Field(..., description="Unique correlation plan identifier.")
    goal: str = Field(..., description="High-level user request or intent to satisfy.")
    steps: List[TaskStep] = Field(default_factory=list, description="Ordered or DAG-structured task steps.")
    status: PlanStatus = Field(default=PlanStatus.DRAFT, description="Overall execution status of the plan.")
    max_total_steps: int = Field(default=10, ge=1, le=25, description="Safety bound on maximum steps allowed.")
    max_duration_seconds: float = Field(default=30.0, ge=1.0, le=600.0, description="Global plan timeout.")
    needs_clarification: bool = Field(default=False, description="True if plan cannot execute without user clarification.")
    clarification_question: Optional[str] = Field(default=None, description="Clarification prompt for user.")
    final_result: Optional[Dict[str, Any]] = Field(default=None, description="Final synthesized and verified outcome.")
    error_message: Optional[str] = Field(default=None, description="Diagnostic explanation if plan failed.")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Contextual tracing metadata.")

    @model_validator(mode="after")
    def validate_dag_integrity(self) -> TaskPlan:
        """Enforce DAG validity: no missing dependencies, unique IDs, and zero dependency cycles."""
        step_ids: Set[str] = set()
        for step in self.steps:
            if step.step_id in step_ids:
                raise ValueError(f"Duplicate step_id detected in plan: '{step.step_id}'.")
            step_ids.add(step.step_id)

        # 1. Verify all dependencies exist in plan
        for step in self.steps:
            for dep in step.depends_on:
                if dep == step.step_id:
                    raise ValueError(f"Step '{step.step_id}' cannot depend on itself.")
                if dep not in step_ids:
                    raise ValueError(f"Step '{step.step_id}' depends on non-existent step '{dep}'.")

        # 2. Cycle detection via Kahn's algorithm / Topological Sort
        in_degree: Dict[str, int] = {s.step_id: 0 for s in self.steps}
        adj_list: Dict[str, List[str]] = {s.step_id: [] for s in self.steps}

        for step in self.steps:
            for dep in step.depends_on:
                adj_list[dep].append(step.step_id)
                in_degree[step.step_id] += 1

        queue: List[str] = [sid for sid, deg in in_degree.items() if deg == 0]
        visited_count = 0

        while queue:
            curr = queue.pop(0)
            visited_count += 1
            for neighbor in adj_list[curr]:
                in_degree[neighbor] -= 1
                if in_degree[neighbor] == 0:
                    queue.append(neighbor)

        if visited_count != len(self.steps):
            raise ValueError("Dependency cycle detected in TaskPlan steps. Plans must form an acyclic graph (DAG).")

        return self

    def get_ready_steps(self) -> List[TaskStep]:
        """Return all steps currently in PENDING state whose dependencies have SUCCEEDED."""
        succeeded_ids = {s.step_id for s in self.steps if s.status == StepStatus.SUCCEEDED}
        ready: List[TaskStep] = []
        for step in self.steps:
            if step.status == StepStatus.PENDING:
                if all(dep in succeeded_ids for dep in step.depends_on):
                    ready.append(step)
        return ready

    def get_step_by_id(self, step_id: str) -> Optional[TaskStep]:
        """Find a step by its ID."""
        for step in self.steps:
            if step.step_id == step_id:
                return step
        return None

    def partition_execution_stages(self) -> List[List[TaskStep]]:
        """Partition steps into ordered stages where steps in each stage can execute in parallel."""
        # Compute topological level per step
        levels: Dict[str, int] = {}
        # Steps with no dependencies are level 0
        for step in self.steps:
            if not step.depends_on:
                levels[step.step_id] = 0

        # Iteratively calculate levels for dependent steps
        changed = True
        while changed:
            changed = False
            for step in self.steps:
                if step.step_id not in levels:
                    if all(dep in levels for dep in step.depends_on):
                        levels[step.step_id] = max(levels[dep] for dep in step.depends_on) + 1
                        changed = True

        max_level = max(levels.values()) if levels else 0
        stages: List[List[TaskStep]] = []
        step_map = {s.step_id: s for s in self.steps}
        for lvl in range(max_level + 1):
            stage_steps = [step_map[sid] for sid, l in levels.items() if l == lvl]
            if stage_steps:
                stages.append(stage_steps)
        return stages

