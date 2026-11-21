"""Typed Communication Contracts and Schemas for Multi-Agent Architecture (Phase 16).

All models follow strict Pydantic v2 conventions with extra='forbid' to prevent
payload tampering and maintain cryptographic verification invariants.
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Literal, Optional, Set
import uuid

from pydantic import BaseModel, ConfigDict, Field, field_validator

from packages.schemas.domain import DomainID
from packages.schemas.evidence import EvidenceRecord, ReviewStatus


class AgentLifecycleStatus(str, Enum):
    """Formal FSM states for agent lifecycle execution."""
    IDLE = "idle"
    INITIALIZING = "initializing"
    RUNNING = "running"
    VERIFYING = "verifying"
    COMPLETED = "completed"
    FAILED = "failed"
    TIMED_OUT = "timed_out"
    CANCELLED = "cancelled"
    REJECTED = "rejected"


class ClaimVerificationStatus(str, Enum):
    """Epistemic verification status for structured synthesized claims."""
    VERIFIED = "verified"
    PARTIALLY_SUPPORTED = "partially_supported"
    CONTRADICTED = "contradicted"
    UNSUPPORTED = "unsupported"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"


class AgentCapability(str, Enum):
    """Granular capabilities declaring which operations an agent may perform."""
    PRODUCT_LOOKUP = "product_lookup"
    PACKAGING_OCR = "packaging_ocr"
    ENVIRONMENTAL_MONITORING = "environmental_monitoring"
    CHEMICAL_TOXICOLOGY = "chemical_toxicology"
    EXPOSURE_CALCULATION = "exposure_calculation"
    SYNTHETIC_CLINICAL_ANALYSIS = "synthetic_clinical_analysis"
    SYNTHESIS = "synthesis"


class WorkflowTopology(str, Enum):
    """Topology pattern for multi-agent execution."""
    SINGLE = "single"
    SEQUENTIAL = "sequential"
    PARALLEL = "parallel"
    HIERARCHICAL = "hierarchical"


class AgentEvidence(BaseModel):
    """Reference to verified grounding evidence cited by an agent."""
    model_config = ConfigDict(extra="forbid")

    evidence_id: str = Field(..., min_length=1, description="Immutable evidence identifier from repository.")
    source_id: str = Field(..., description="Origin source identifier.")
    publisher: str = Field(..., description="Entity that published the evidence.")
    title: Optional[str] = Field(default=None, description="Title or description of the evidence.")
    excerpt: Optional[str] = Field(default=None, description="Verbatim verifiable quote or measurement summary.")
    confidence: float = Field(default=1.0, ge=0.0, le=1.0, description="Confidence in the evidence validity.")
    review_status: ReviewStatus = Field(default=ReviewStatus.PUBLISHED, description="Audit review status.")
    entity_type: Optional[str] = Field(default="evidence", description="Entity classification type.")
    lot_or_barcode: Optional[str] = Field(default=None, description="Associated batch/lot or barcode.")
    extracted_fields: Dict[str, Any] = Field(default_factory=dict, description="Structured fields extracted from evidence.")


class AgentFinding(BaseModel):
    """Structured domain finding produced by an agent."""
    model_config = ConfigDict(extra="forbid")

    finding_id: str = Field(default_factory=lambda: f"fnd_{uuid.uuid4().hex[:10]}", description="Unique finding ID.")
    domain: DomainID = Field(..., description="Domain of the finding.")
    entity_id: Optional[str] = Field(default=None, description="Entity under analysis (e.g. barcode, CAS, station ID).")
    summary: str = Field(..., min_length=3, description="Concise finding summary.")
    claims: List[str] = Field(default_factory=list, description="Declarative factual assertions.")
    measurements: List[Dict[str, Any]] = Field(default_factory=list, description="Quantitative readings with units.")
    evidence_ids: List[str] = Field(default_factory=list, description="Backing EvidenceRecord IDs.")
    confidence: float = Field(default=1.0, ge=0.0, le=1.0, description="Overall finding confidence.")
    uncertainty_score: float = Field(default=0.0, ge=0.0, le=1.0, description="Quantified uncertainty.")
    limitations: List[str] = Field(default_factory=list, description="Identified data limitations.")
    warnings: List[str] = Field(default_factory=list, description="Safety or regulatory warnings.")


class AgentConflict(BaseModel):
    """Disagreement or contradiction detected between two or more agent findings."""
    model_config = ConfigDict(extra="forbid")

    conflict_id: str = Field(default_factory=lambda: f"cnf_{uuid.uuid4().hex[:10]}", description="Unique conflict ID.")
    conflicting_agent_ids: List[str] = Field(..., min_length=2, description="Agents in disagreement.")
    domain: DomainID = Field(..., description="Primary domain where conflict manifests.")
    description: str = Field(..., description="Description of the discrepancy.")
    severity: Literal["low", "medium", "high", "critical"] = Field(default="medium")
    resolution_status: Literal["unresolved", "arbitrated", "abstained"] = Field(default="unresolved")
    resolution_note: Optional[str] = Field(default=None, description="Resolution rationale if arbitrated.")


class Claim(BaseModel):
    """Fine-grained atomic claim for evidence-grounded synthesis."""
    model_config = ConfigDict(extra="forbid")

    claim_id: str = Field(default_factory=lambda: f"clm_{uuid.uuid4().hex[:10]}", description="Unique claim ID.")
    text: str = Field(..., min_length=3, description="Declarative statement.")
    supporting_evidence_ids: List[str] = Field(default_factory=list, description="Evidence records confirming claim.")
    contradicting_evidence_ids: List[str] = Field(default_factory=list, description="Evidence records refuting claim.")
    confidence: float = Field(default=1.0, ge=0.0, le=1.0, description="Calibrated confidence.")
    verification_status: ClaimVerificationStatus = Field(
        default=ClaimVerificationStatus.UNSUPPORTED,
        description="Epistemic status verified against ledger.",
    )
    limitation_notes: Optional[str] = Field(default=None, description="Caveats or conditions.")


class AgentTask(BaseModel):
    """Structured assignment dispatched to an agent."""
    model_config = ConfigDict(extra="forbid")

    task_id: str = Field(default_factory=lambda: f"tsk_{uuid.uuid4().hex[:10]}", description="Unique task ID.")
    parent_task_id: Optional[str] = Field(default=None, description="Parent workflow or supervisor task ID.")
    goal: str = Field(..., min_length=3, description="Clear description of what the agent must accomplish.")
    domain: DomainID = Field(..., description="Target domain for the task.")
    parameters: Dict[str, Any] = Field(default_factory=dict, description="Task inputs (identifiers, images, queries).")
    priority: int = Field(default=1, ge=1, le=10, description="Execution priority (10 is highest).")
    timeout_seconds: float = Field(default=15.0, ge=0.1, le=120.0, description="Task-level timeout limit.")
    max_retries: int = Field(default=2, ge=0, le=5, description="Maximum retry attempts on transient failures.")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


# Alias for compatibility
AgentRequest = AgentTask


class AgentExecutionTrace(BaseModel):
    """Audit trace documenting an agent's internal tool calls and durations."""
    model_config = ConfigDict(extra="forbid")

    tool_calls: List[Dict[str, Any]] = Field(default_factory=list, description="Chronological record of tool runs.")
    prompt_tokens: int = Field(default=0, ge=0, description="LLM prompt tokens consumed.")
    completion_tokens: int = Field(default=0, ge=0, description="LLM completion tokens consumed.")
    total_tokens: int = Field(default=0, ge=0, description="Total tokens consumed.")
    duration_ms: float = Field(default=0.0, ge=0.0, description="Total agent execution duration in ms.")


class AgentResponse(BaseModel):
    """Structured response returned by an agent upon task execution."""
    model_config = ConfigDict(extra="forbid")

    agent_id: str = Field(..., description="Unique ID of executing agent.")
    domain: DomainID = Field(..., description="Domain of executing agent.")
    task_id: str = Field(..., description="Task ID this response fulfills.")
    status: AgentLifecycleStatus = Field(..., description="Final execution status.")
    findings: List[AgentFinding] = Field(default_factory=list, description="Domain findings produced.")
    evidence_references: List[AgentEvidence] = Field(default_factory=list, description="Verified evidence cited.")
    confidence: float = Field(default=1.0, ge=0.0, le=1.0, description="Overall response confidence.")
    warnings: List[str] = Field(default_factory=list, description="Domain-specific warnings.")
    errors: List[str] = Field(default_factory=list, description="Error messages if execution failed.")
    duration_ms: float = Field(default=0.0, ge=0.0, description="Execution latency in milliseconds.")
    execution_trace: AgentExecutionTrace = Field(
        default_factory=AgentExecutionTrace,
        description="Detailed execution metrics and tool traces.",
    )
    model_metadata: Dict[str, Any] = Field(default_factory=dict, description="LLM provider and model information.")


class AgentWorkflowResult(BaseModel):
    """Complete consolidated output of a multi-agent orchestration workflow."""
    model_config = ConfigDict(extra="forbid")

    workflow_id: str = Field(..., description="Unique workflow execution ID.")
    status: Literal["completed", "clarification_required", "blocked", "failed"] = Field(
        ...,
        description="Overall workflow outcome.",
    )
    topology: WorkflowTopology = Field(..., description="Execution topology utilized.")
    user_query: str = Field(..., description="Original user request.")
    agent_responses: Dict[str, AgentResponse] = Field(
        default_factory=dict,
        description="Mapping of agent_id to individual AgentResponse.",
    )
    conflicts_detected: List[AgentConflict] = Field(default_factory=list, description="Cross-agent conflicts found.")
    synthesized_answer: Optional[Dict[str, Any]] = Field(
        default=None,
        description="GroundedAnswer dictionary generated by synthesis.",
    )
    final_output_text: str = Field(..., description="User-facing response string.")
    policy_verdict: Optional[str] = Field(default=None, description="PolicyGate publication recommendation.")
    total_duration_ms: float = Field(default=0.0, ge=0.0, description="Total end-to-end execution latency in ms.")
    total_tokens: int = Field(default=0, ge=0, description="Total tokens consumed across all agents.")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
