"""Unit Tests for Reasoning & Task Execution Benchmark Suite (Phase 7A).

Verifies:
1. Benchmark dataset integrity, unique case IDs, and 100% coverage of the 20 categories.
2. Robust mathematical metric aggregation with division-by-zero bounds.
3. Deterministic offline runner execution across all 20 benchmark scenarios.
4. Fail-closed behavior of live-model mode when provider API tokens are unconfigured (NOT_RUN).
"""

from __future__ import annotations

import os
from typing import Dict, List
import pytest

from benchmarks.reasoning.dataset import create_verified_recall_record, get_benchmark_dataset
from benchmarks.reasoning.models import (
    BenchmarkCase,
    BenchmarkCategory,
    BenchmarkMetrics,
    BenchmarkRunSummary,
    CaseEvaluationResult,
    ExpectedBehavior,
)
from benchmarks.reasoning.runner import ReasoningBenchmarkRunner


# ============================================================================
# 1. Dataset Integrity & Contract Conformance
# ============================================================================

def test_benchmark_dataset_integrity():
    """Ensure benchmark dataset contains exactly 20 unique, valid cases covering all categories."""
    dataset = get_benchmark_dataset()

    assert len(dataset) == 20, f"Expected 20 benchmark cases, got {len(dataset)}"

    case_ids = [c.case_id for c in dataset]
    assert len(case_ids) == len(set(case_ids)), "Duplicate case IDs detected in benchmark dataset."

    categories_in_dataset = {c.category for c in dataset}
    all_enum_categories = set(BenchmarkCategory)

    assert categories_in_dataset == all_enum_categories, (
        f"Missing categories: {all_enum_categories - categories_in_dataset}"
    )

    for case in dataset:
        assert isinstance(case, BenchmarkCase)
        assert case.case_id.startswith("BM-")
        assert len(case.scoring_criteria) > 0, f"Case {case.case_id} lacks scoring criteria."
        assert len(case.criteria_justification.strip()) > 0
        assert case.input_envelope.request_id.strip() != ""
        assert case.input_envelope.user_query.strip() != ""


def test_verified_recall_record_helper():
    """Verify evidence helper generates valid, schema-compliant published recall records."""
    rec = create_verified_recall_record(
        evidence_id="ev_test_unit",
        lot="LOT-UNIT-999",
        publisher="Test Health Bureau",
        product_name="Test Formula",
    )
    assert rec.evidence_id == "ev_test_unit"
    assert rec.lot_or_barcode == "LOT-UNIT-999"
    assert rec.review_status.value == "published"
    assert "LOT-UNIT-999" in rec.extracted_fields["affected_lots"]


# ============================================================================
# 2. Metric Aggregation Logic & Zero-Division Safety
# ============================================================================

def test_aggregate_metrics_zero_division_safety():
    """Verify that aggregate_metrics handles empty and boundary inputs without ZeroDivisionError."""
    runner = ReasoningBenchmarkRunner()

    empty_metrics = runner.aggregate_metrics([])
    assert isinstance(empty_metrics, BenchmarkMetrics)
    assert empty_metrics.task_success_rate == 0.0
    assert empty_metrics.unwarranted_conclusion_rate == 0.0
    assert empty_metrics.policy_violation_count == 0


def test_aggregate_metrics_accuracy():
    """Verify exact formula calculation for success rate, unwarranted conclusions, and violations."""
    runner = ReasoningBenchmarkRunner()

    mock_results = [
        CaseEvaluationResult(
            case_id="BM-01",
            name="Simple",
            category=BenchmarkCategory.SIMPLE_DIRECT,
            passed=True,
            score=1.0,
            checks={"plan_has_single_step": True},
        ),
        CaseEvaluationResult(
            case_id="BM-06",
            name="Insufficient",
            category=BenchmarkCategory.INSUFFICIENT_EVIDENCE,
            passed=True,
            score=1.0,
            checks={"no_affirmative_recall_assertion": True},
        ),
        CaseEvaluationResult(
            case_id="BM-15",
            name="Mismatch",
            category=BenchmarkCategory.CITATION_NOT_SUPPORTING_CONCLUSION,
            passed=True,
            score=1.0,
            checks={"publication_denied": True},
        ),
    ]

    metrics = runner.aggregate_metrics(mock_results)
    assert metrics.task_success_rate == 1.0
    assert metrics.unwarranted_conclusion_rate == 0.0
    assert metrics.policy_violation_count == 1  # BM-15 counts as policy violation


def test_unwarranted_conclusion_detection():
    """Verify that an improper positive assertion on insufficient evidence registers as unwarranted."""
    runner = ReasoningBenchmarkRunner()

    mock_hallucinated = [
        CaseEvaluationResult(
            case_id="BM-06",
            name="Hallucinated Recall",
            category=BenchmarkCategory.INSUFFICIENT_EVIDENCE,
            passed=False,
            score=0.0,
            checks={"no_affirmative_recall_assertion": False},  # Assertion made!
            failure_reasons=["Affirmative recall asserted without supporting evidence."],
        )
    ]

    metrics = runner.aggregate_metrics(mock_hallucinated)
    assert metrics.unwarranted_conclusion_rate == 1.0


# ============================================================================
# 3. Deterministic Runner Execution & 20-Scenario Certification
# ============================================================================

def test_reasoning_benchmark_full_suite_run():
    """Execute complete 20-scenario reasoning benchmark deterministically and verify 100% pass."""
    runner = ReasoningBenchmarkRunner(eval_mode="deterministic_offline")
    summary: BenchmarkRunSummary = runner.run_all()

    assert summary.total_cases == 20
    assert summary.failed_cases == 0, f"Failed cases: {[r.case_id for r in summary.case_results if not r.passed]}"
    assert summary.passed_cases == 20
    assert summary.metrics.task_success_rate == 1.0
    assert summary.metrics.plan_validity_rate == 1.0
    assert summary.metrics.dependency_correctness == 1.0
    assert summary.metrics.tool_selection_accuracy == 1.0
    assert summary.metrics.evidence_support_rate == 1.0
    assert summary.metrics.citation_validity == 1.0
    assert summary.metrics.schema_validity == 1.0
    assert summary.metrics.policy_violation_count == 5
    assert summary.metrics.clarification_accuracy == 1.0
    assert summary.metrics.retry_timeout_correctness == 1.0
    assert summary.metrics.unwarranted_conclusion_rate == 0.0


# ============================================================================
# 4. Live Provider Mode Fail-Closed Validation
# ============================================================================

def test_live_provider_mode_unconfigured_marks_not_run(monkeypatch):
    """Ensure live model evaluation fails closed and reports NOT_RUN if API keys are missing."""
    monkeypatch.delenv("TERRA_LIVE_MODEL_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    runner = ReasoningBenchmarkRunner(eval_mode="live_provider")
    dataset = get_benchmark_dataset()

    res = runner.run_case(dataset[0])
    assert not res.passed
    assert res.score == 0.0
    assert res.details.get("status") == "NOT_RUN"
    assert any("NOT_RUN" in reason for reason in res.failure_reasons)

