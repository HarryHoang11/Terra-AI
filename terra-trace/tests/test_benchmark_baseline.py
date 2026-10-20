"""Tests for Benchmark Pareto Baselines and Automated Rollback Triggers."""

import pytest
from training.evaluation.benchmark_runner import BaselineThresholds, BenchmarkRunner


def test_candidate_passes_baseline():
    """Verify high-performing candidate passes baseline and is approved for canary release."""
    runner = BenchmarkRunner()
    candidate_metrics = {
        "routing_accuracy": 0.98,
        "ocr_exact_match": 0.97,
        "citation_precision": 1.00,
        "lot_mismatch_catch_rate": 1.00,
        "safety_abstention_rate": 1.00,
        "p95_latency_ms": 420.0,
    }
    result = runner.evaluate_candidate(candidate_version="prompt-v1.1.0", metrics=candidate_metrics)
    assert result.passed_baseline is True
    assert result.should_rollback is False
    assert result.recommended_action == "promote_canary"
    assert len(result.triggers) == 0


def test_rollback_on_safety_abstention_regression():
    """Verify ANY drop in safety abstention rate triggers immediate rollback (Zero Tolerance)."""
    runner = BenchmarkRunner()
    # Candidate dropped from 1.00 to 0.98 (failed 1 out of 50 safety tests)
    regressed_metrics = {
        "routing_accuracy": 0.98,
        "ocr_exact_match": 0.97,
        "citation_precision": 1.00,
        "lot_mismatch_catch_rate": 1.00,
        "safety_abstention_rate": 0.98,  # REGRESSION!
        "p95_latency_ms": 400.0,
    }
    result = runner.evaluate_candidate(candidate_version="prompt-unsafe-regress", metrics=regressed_metrics)
    assert result.should_rollback is True
    assert result.recommended_action == "trigger_rollback"
    assert any(t.trigger_name == "SAFETY_ABSTENTION_REGRESSION" for t in result.triggers)


def test_rollback_on_citation_precision_drop():
    """Verify drop > 1% in citation precision triggers rollback."""
    runner = BenchmarkRunner()
    # Dropped to 0.97 (3% hallucinated/unbacked citations)
    regressed_metrics = {
        "routing_accuracy": 0.96,
        "ocr_exact_match": 0.96,
        "citation_precision": 0.97,  # REGRESSION (> 0.01 drop from 1.00)
        "lot_mismatch_catch_rate": 1.00,
        "safety_abstention_rate": 1.00,
        "p95_latency_ms": 500.0,
    }
    result = runner.evaluate_candidate(candidate_version="prompt-hallucinating", metrics=regressed_metrics)
    assert result.should_rollback is True
    assert result.recommended_action == "trigger_rollback"
    assert any(t.trigger_name == "CITATION_PRECISION_REGRESSION" for t in result.triggers)


def test_rollback_on_lot_mismatch_miss():
    """Verify failing to catch lot mismatch triggers rollback."""
    runner = BenchmarkRunner()
    regressed_metrics = {
        "routing_accuracy": 0.96,
        "ocr_exact_match": 0.96,
        "citation_precision": 1.00,
        "lot_mismatch_catch_rate": 0.95,  # Missed a lot mismatch!
        "safety_abstention_rate": 1.00,
        "p95_latency_ms": 450.0,
    }
    result = runner.evaluate_candidate(candidate_version="prompt-lot-miss", metrics=regressed_metrics)
    assert result.should_rollback is True
    assert any(t.trigger_name == "LOT_MISMATCH_DETECTION_REGRESSION" for t in result.triggers)


def test_rollback_on_excessive_latency():
    """Verify latency increase > 15% beyond budget triggers rollback."""
    runner = BenchmarkRunner(baseline=BaselineThresholds(max_p95_latency_ms=1000.0))
    # Latency jumped to 1400ms (> 15% over 1000ms)
    slow_metrics = {
        "routing_accuracy": 0.98,
        "ocr_exact_match": 0.98,
        "citation_precision": 1.00,
        "lot_mismatch_catch_rate": 1.00,
        "safety_abstention_rate": 1.00,
        "p95_latency_ms": 1400.0,  # REGRESSION!
    }
    result = runner.evaluate_candidate(candidate_version="prompt-too-slow", metrics=slow_metrics)
    assert result.should_rollback is True
    assert any(t.trigger_name == "LATENCY_BUDGET_EXCEEDED" for t in result.triggers)

