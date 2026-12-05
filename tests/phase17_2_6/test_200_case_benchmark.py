"""Pytest integration wrapper for 202-scenario compound benchmark (Phase 17.2.6)."""

import pytest
from benchmarks.phase17_2_6.runner_200 import Benchmark200Runner


def test_phase17_2_6_benchmark_200_cases():
    """Execute full 202-scenario benchmark and assert 100% pass rate."""
    runner = Benchmark200Runner()
    summary = runner.run_all()

    assert summary.total_scenarios == 202
    assert summary.passed_scenarios == 202
    assert summary.accuracy_pct == 100.0
    assert summary.novel_scenarios_count >= 60  # At least 30% novel
    assert summary.latency_p95_ms < 50.0  # Local deterministic execution latency bound
