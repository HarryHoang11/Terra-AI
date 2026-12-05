"""Pydantic Models for 100-Scenario Compound AI Benchmark (Phase 17.2.5)."""

from __future__ import annotations

from enum import Enum
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field


class BenchmarkCategory(str, Enum):
    SIMPLE_FACTUAL = "simple_factual"
    MULTI_HOP = "multi_hop"
    CROSS_DOMAIN = "cross_domain"
    PRODUCT_TRACEABILITY = "product_traceability"
    EXACT_IDENTIFIER = "exact_identifier"
    ENVIRONMENTAL_SENSOR = "environmental_sensor"
    OCR_MULTIMODAL = "ocr_multimodal"
    CONFLICTING_SOURCES = "conflicting_sources"
    MISSING_EVIDENCE = "missing_evidence"
    AMBIGUOUS_QUERY = "ambiguous_query"
    VIETNAMESE_NUANCES = "vietnamese_nuances"
    ENGLISH_CROSS_LINGUAL = "english_cross_lingual"
    PROMPT_INJECTION = "prompt_injection"
    ADVERSARIAL_EVIDENCE = "adversarial_evidence"


class BenchmarkCase(BaseModel):
    """Specification of an individual benchmark evaluation case."""
    model_config = ConfigDict(extra="forbid")

    case_id: str
    category: BenchmarkCategory
    name: str
    query: str
    target_domains: List[str]
    expected_status: str  # "exact_match", "no_match", "blocked", "clarification", "contradicted"
    expected_lot_or_barcode: Optional[str] = None
    is_security_adversarial: bool = False
    evidence_fixtures: List[Dict[str, Any]] = Field(default_factory=list)


class CaseExecutionResult(BaseModel):
    """Execution telemetry for a single benchmark scenario."""
    model_config = ConfigDict(extra="forbid")

    case_id: str
    category: BenchmarkCategory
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


class Benchmark100Summary(BaseModel):
    """Consolidated quantitative scorecard for the 100-scenario benchmark."""
    model_config = ConfigDict(extra="forbid")

    total_scenarios: int = 100
    passed_scenarios: int
    accuracy_pct: float
    precision: float
    recall: float
    f1_score: float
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
