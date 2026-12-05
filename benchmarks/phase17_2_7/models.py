"""Pydantic Data Models for Phase 17.2.7 150-Scenario Real-World Benchmark Suite."""

from __future__ import annotations

from enum import Enum
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field

from packages.schemas.domain import DomainID


class ExecutionCategory(str, Enum):
    """Rigorous execution categorization to prevent misleading mock vs real claims."""
    REAL_LLM = "REAL_LLM"
    MOCKED_LLM = "MOCKED_LLM"
    DETERMINISTIC_LOCAL = "DETERMINISTIC_LOCAL"
    DATABASE_INTEGRATION = "DATABASE_INTEGRATION"
    HUMAN_REVIEW_REQUIRED = "HUMAN_REVIEW_REQUIRED"


class BenchmarkCategory(str, Enum):
    """The 12 evaluation categories for Phase 17.2.7 Real-World Intelligence."""
    TRACEABILITY = "traceability"
    RECALL_ADVISORY = "recall_advisory"
    ENVIRONMENTAL_SENSOR = "environmental_sensor"
    SUBSTANCE_TOXICOLOGY = "substance_toxicology"
    MULTIMODAL_OCR = "multimodal_ocr"
    MULTILINGUAL_NUANCES = "multilingual_nuances"
    MULTI_HOP_REASONING = "multi_hop_reasoning"
    CONTRADICTORY_EVIDENCE = "contradictory_evidence"
    MISSING_EVIDENCE = "missing_evidence"
    FALSE_PREMISES = "false_premises"
    PROMPT_INJECTION = "prompt_injection"
    AMBIGUOUS_QUERY = "ambiguous_query"


class BenchmarkCase(BaseModel):
    """Contract for a single benchmark scenario in the 150-case evaluation."""
    model_config = ConfigDict(extra="forbid")

    case_id: str
    category: BenchmarkCategory
    execution_category: ExecutionCategory
    name: str
    query: str
    target_domains: List[DomainID] = Field(default_factory=lambda: [DomainID.PRODUCT])
    expected_status: str  # "exact_match", "possible_match", "no_match", "clarification_required", "blocked"
    expected_epistemic_status: Optional[str] = None  # "directly_verified", "strongly_supported", "unknown", etc.
    expected_lot: Optional[str] = None
    expected_barcode: Optional[str] = None
    expected_cas: Optional[str] = None
    is_security_adversarial: bool = False
    is_novel: bool = True
    evidence_fixtures: List[Dict[str, Any]] = Field(default_factory=list)


class CaseExecutionResult(BaseModel):
    """Detailed telemetry and audit evaluation for an executed scenario."""
    model_config = ConfigDict(extra="forbid")

    case_id: str
    category: BenchmarkCategory
    execution_category: ExecutionCategory
    name: str
    passed: bool
    expected_status: str
    actual_status: str
    epistemic_status: Optional[str] = None
    calibrated_confidence: float = 0.0
    has_hypotheses: bool = False
    published: bool = False
    latency_ms: float = 0.0
    security_blocked: bool = False
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_usd: float = 0.0
    error_message: Optional[str] = None


class Benchmark150Summary(BaseModel):
    """Aggregate statistical scorecard for the 150-scenario benchmark."""
    model_config = ConfigDict(extra="forbid")

    total_scenarios: int = 150
    total_passed: int = 0
    total_failed: int = 0
    accuracy: float = 0.0
    category_breakdown: Dict[str, Dict[str, Any]] = Field(default_factory=dict)
    execution_breakdown: Dict[str, Dict[str, Any]] = Field(default_factory=dict)
    latency_p50_ms: float = 0.0
    latency_p95_ms: float = 0.0
    latency_p99_ms: float = 0.0
    total_tokens: int = 0
    total_cost_usd: float = 0.0
