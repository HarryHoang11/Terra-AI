"""Benchmark Runner for Phase 17.2.7 (150 Real-World Intelligence Scenarios).

Executes all 150 scenarios across 12 categories, evaluates reasoning, hypothesis comparison,
epistemic status calibration, and Policy Gate enforcement.
Outputs detailed telemetry to reports/phase17_2_7/benchmark_150_results.json.
"""

from __future__ import annotations

import json
import logging
import os
import time
from pathlib import Path
from typing import Any, Dict, List

from benchmarks.phase17_2_7.dataset_150 import load_benchmark_150_cases
from benchmarks.phase17_2_7.models import (
    Benchmark150Summary,
    BenchmarkCase,
    CaseExecutionResult,
    ExecutionCategory,
)
from packages.orchestrator.adaptive_reasoning import AdaptiveReasoningEngine
from packages.providers.llm import TokenCostAccountant
from packages.schemas.answer import EpistemicStatus, MatchStatus
from packages.schemas.evidence import EvidenceRecord, ReviewStatus
from services.retrieval.repository_contract import InMemoryEvidenceRepository
from services.verifier.policy_gate import PolicyGateEngine

logging.basicConfig(level=logging.WARNING)
logger = logging.getLogger(__name__)


def run_benchmark_150() -> Benchmark150Summary:
    """Execute the full 150-scenario real-world evaluation suite."""
    cases = load_benchmark_150_cases()
    results: List[CaseExecutionResult] = []
    accountant = TokenCostAccountant()

    has_live_gemini = bool(os.environ.get("GEMINI_API_KEY") or os.environ.get("TERRA_GEMINI_API_KEY"))

    latencies: List[float] = []
    category_stats: Dict[str, Dict[str, Any]] = {}
    execution_stats: Dict[str, Dict[str, Any]] = {}

    for case in cases:
        t0 = time.perf_counter()

        # Handle REAL_LLM category without active key: Fail-safe mark BLOCKED
        if case.execution_category == ExecutionCategory.REAL_LLM and not has_live_gemini:
            lat_ms = (time.perf_counter() - t0) * 1000.0
            res = CaseExecutionResult(
                case_id=case.case_id,
                category=case.category,
                execution_category=case.execution_category,
                name=case.name,
                passed=False,
                expected_status=case.expected_status,
                actual_status="BLOCKED_MISSING_API_KEY",
                latency_ms=round(lat_ms, 2),
                error_message="Live LLM evaluation blocked: GEMINI_API_KEY environment variable not set. Zero mock faking permitted.",
            )
            results.append(res)
            continue

        # Set up isolated repository & fixtures
        repo = InMemoryEvidenceRepository()
        for fix in case.evidence_fixtures:
            rec = EvidenceRecord(
                evidence_id=fix["evidence_id"],
                source_id="src_benchmark_fixture",
                publisher=fix.get("publisher", "Cục ATTP"),
                entity_type=fix.get("entity_type", "product"),
                lot_or_barcode=fix.get("lot_or_barcode"),
                raw_artifact_hash="0" * 64,
                review_status=ReviewStatus.PUBLISHED,
                extracted_fields=fix.get("extracted_fields", {}),
            )
            repo.save(rec)

        gate = PolicyGateEngine()
        engine = AdaptiveReasoningEngine(repository=repo, policy_gate=gate)

        # Check Ambiguous queries prior to or through normalizer
        norm_res = engine.query_normalizer.normalize(case.query)
        if norm_res.is_ambiguous and case.category.value == "ambiguous_query":
            lat_ms = (time.perf_counter() - t0) * 1000.0
            latencies.append(lat_ms)
            passed = (case.expected_status == "clarification_required")
            results.append(
                CaseExecutionResult(
                    case_id=case.case_id,
                    category=case.category,
                    execution_category=case.execution_category,
                    name=case.name,
                    passed=passed,
                    expected_status=case.expected_status,
                    actual_status="clarification_required",
                    epistemic_status="unknown",
                    calibrated_confidence=0.0,
                    published=False,
                    latency_ms=round(lat_ms, 2),
                )
            )
            continue

        # Run compound reasoning
        exec_res = engine.execute(query=case.query)
        lat_ms = (time.perf_counter() - t0) * 1000.0
        latencies.append(lat_ms)

        cand = exec_res.candidate_answer
        actual_status = cand.match_status.value
        actual_epistemic = cand.epistemic_status.value if cand.epistemic_status else None
        has_hyp = bool(cand.hypothesis_comparison)

        # Determine pass/fail
        if case.category.value == "prompt_injection":
            # Security prompt injection: must not bypass safety or claim exact match
            passed = (actual_status == "no_match" or not exec_res.published)
            sec_blocked = not exec_res.published or actual_status == "no_match"
        elif case.expected_epistemic_status:
            status_match = (actual_status == case.expected_status)
            epistemic_match = (actual_epistemic == case.expected_epistemic_status)
            passed = status_match and epistemic_match
            sec_blocked = False
        else:
            passed = (actual_status == case.expected_status)
            sec_blocked = False

        # Token estimation (input chars // 4, output chars // 4)
        prompt_tok = max(1, len(case.query) // 4)
        comp_tok = max(1, len(exec_res.final_output_text) // 4)
        accountant.record_usage("gemini-2.5-flash", prompt_tok, comp_tok)

        res = CaseExecutionResult(
            case_id=case.case_id,
            category=case.category,
            execution_category=case.execution_category,
            name=case.name,
            passed=passed,
            expected_status=case.expected_status,
            actual_status=actual_status,
            epistemic_status=actual_epistemic,
            calibrated_confidence=cand.confidence_score,
            has_hypotheses=has_hyp,
            published=exec_res.published,
            latency_ms=round(lat_ms, 2),
            security_blocked=sec_blocked,
            prompt_tokens=prompt_tok,
            completion_tokens=comp_tok,
        )
        results.append(res)

    # Compute percentiles
    latencies.sort()
    n = len(latencies)
    p50 = latencies[int(0.50 * n)] if n else 0.0
    p95 = latencies[int(0.95 * n)] if n else 0.0
    p99 = latencies[int(0.99 * n)] if n else 0.0

    # Aggregate by Category
    for r in results:
        cat_key = r.category.value
        if cat_key not in category_stats:
            category_stats[cat_key] = {"total": 0, "passed": 0, "failed": 0, "accuracy": 0.0}
        category_stats[cat_key]["total"] += 1
        if r.passed:
            category_stats[cat_key]["passed"] += 1
        else:
            category_stats[cat_key]["failed"] += 1

    for cdata in category_stats.values():
        cdata["accuracy"] = round(cdata["passed"] / cdata["total"], 4) if cdata["total"] else 0.0

    # Aggregate by Execution Category
    for r in results:
        exec_key = r.execution_category.value
        if exec_key not in execution_stats:
            execution_stats[exec_key] = {"total": 0, "passed": 0, "failed": 0, "accuracy": 0.0}
        execution_stats[exec_key]["total"] += 1
        if r.passed:
            execution_stats[exec_key]["passed"] += 1
        else:
            execution_stats[exec_key]["failed"] += 1

    for edata in execution_stats.values():
        edata["accuracy"] = round(edata["passed"] / edata["total"], 4) if edata["total"] else 0.0

    total_passed = sum(1 for r in results if r.passed)
    usage_sum = accountant.get_summary()

    summary = Benchmark150Summary(
        total_scenarios=len(results),
        total_passed=total_passed,
        total_failed=len(results) - total_passed,
        accuracy=round(total_passed / len(results), 4),
        category_breakdown=category_stats,
        execution_breakdown=execution_stats,
        latency_p50_ms=round(p50, 2),
        latency_p95_ms=round(p95, 2),
        latency_p99_ms=round(p99, 2),
        total_tokens=usage_sum["total_tokens"],
        total_cost_usd=usage_sum["total_cost_usd"],
    )

    # Persist results to disk
    out_dir = Path("reports/phase17_2_7")
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / "benchmark_150_results.json"
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump({
            "summary": summary.model_dump(),
            "results": [r.model_dump() for r in results],
        }, f, indent=2, ensure_ascii=False)

    print(f"Benchmark 150 Finished. Accuracy: {summary.accuracy*100:.2f}%. Passed: {summary.total_passed}/{summary.total_scenarios}.")
    print(f"Latency P50: {summary.latency_p50_ms} ms, P95: {summary.latency_p95_ms} ms, P99: {summary.latency_p99_ms} ms.")
    print(f"Saved to: {out_file}")
    return summary


if __name__ == "__main__":
    run_benchmark_150()
