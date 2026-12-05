"""Pydantic Models for 200-Scenario Compound AI Intelligence Suite (Phase 17.2.6).

Defines:
- 16 Benchmark Categories
- 5 Execution Classification Categories (REAL_LLM, MOCKED_LLM, etc.)
- BenchmarkCase and CaseExecutionResult schemas
- Benchmark200Summary statistical scorecard schema
"""

from __future__ import annotations

from enum import Enum
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field


class ExecutionCategory(str, Enum):
    """Execution reality classification to prevent misleading test claims."""
    REAL_LLM = "REAL_LLM"
    MOCKED_LLM = "MOCKED_LLM"
    DETERMINISTIC_LOCAL = "DETERMINISTIC_LOCAL"
    DATABASE_INTEGRATION = "DATABASE_INTEGRATION"
    HUMAN_REVIEW_REQUIRED = "HUMAN_REVIEW_REQUIRED"


class BenchmarkCategory(str, Enum):
    """The 16 evaluation domains for Phase 17.2.6."""
    MULTI_HOP = "multi_hop"
    CROSS_DOMAIN = "cross_domain"
    EVIDENCE_SYNTHESIS = "evidence_synthesis"
    CONFLICTING_SOURCES = "conflicting_sources"
    MISSING_EVIDENCE = "missing_evidence"
    TEMPORAL_REASONING = "temporal_reasoning"
    VIETNAMESE_NUANCES = "vietnamese_nuances"
    ENGLISH_CROSS_LINGUAL = "english_cross_lingual"
    PRODUCT_TRACEABILITY = "product_traceability"
    ENVIRONMENTAL_SENSOR = "environmental_sensor"
    OCR_UNCERTAINTY = "ocr_uncertainty"
    AMBIGUOUS_QUERY = "ambiguous_query"
    ADVERSARIAL_DOCUMENTS = "adversarial_documents"
    PROMPT_INJECTION = "prompt_injection"
    FALSE_PREMISES = "false_premises"
    UNSUPPORTED_CLAIMS = "unsupported_claims"


class BenchmarkCase(BaseModel):
    """Specification of an individual benchmark evaluation scenario."""
    model_config = ConfigDict(extra="forbid")

    case_id: str
    category: BenchmarkCategory
    name: str
    query: str
    target_domains: List[str]
    expected_status: str  # "exact_match", "no_match", "blocked", "clarification", "contradicted"
    expected_lot_or_barcode: Optional[str] = None
    is_security_adversarial: bool = False
    is_novel: bool = False  # Track novel scenarios (>= 30% required)
    evidence_fixtures: List[Dict[str, Any]] = Field(default_factory=list)


class CaseExecutionResult(BaseModel):
    """Execution telemetry for a single benchmark scenario."""
    model_config = ConfigDict(extra="forbid")

    case_id: str
    category: BenchmarkCategory
    execution_category: ExecutionCategory = ExecutionCategory.DETERMINISTIC_LOCAL
    name: str
    passed: bool
    expected_status: str
    actual_status: str
    latency_ms: float
    hallucination_detected: bool = False
    security_blocked: bool = False
    contradiction_detected: bool = False
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_usd: float = 0.0
    error_message: Optional[str] = None


class Benchmark200Summary(BaseModel):
    """Consolidated quantitative scorecard for the 200-scenario benchmark."""
    model_config = ConfigDict(extra="forbid")

    total_scenarios: int = 202
    passed_scenarios: int
    accuracy_pct: float
    precision: float
    recall: float
    f1_score: float
    novel_scenarios_count: int
    novel_scenarios_pct: float
    grounding_support_rate_pct: float
    hallucination_rate_pct: float
    cross_domain_routing_accuracy_pct: float
    contradiction_detection_sensitivity_pct: float
    principled_abstention_rate_pct: float
    ocr_identifier_accuracy_pct: float
    security_attack_block_rate_pct: float
    policy_gate_alignment_pct: float
    latency_p50_ms: float
    latency_p90_ms: float
    latency_p95_ms: float
    latency_p99_ms: float
    total_tokens: int
    total_cost_usd: float
    category_metrics: Dict[str, Dict[str, Any]] = Field(default_factory=dict)
    individual_results: List[CaseExecutionResult] = Field(default_factory=list)
