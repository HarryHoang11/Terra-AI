#!/usr/bin/env python3
"""Phase 10 Reasoning & Multi-Step Task Execution Benchmark CLI Runner.

Executes the 30 Phase 10 benchmark scenarios and outputs:
1. Serialized structured JSON audit report in reports/phase10_reasoning_results.json.
2. High-visibility console table summarizing case-by-case outcomes and aggregated metrics.

Usage:
    python scripts/run_phase10_benchmark.py [--output reports/phase10_reasoning_results.json] [--mode deterministic_offline]
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys
import time

# Ensure repository root is on sys.path
SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

# Safe UTF-8 output on Windows
try:
    if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
        sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from benchmarks.reasoning.models import BenchmarkRunSummary
from benchmarks.reasoning.phase10_runner import Phase10BenchmarkRunner


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Phase 10 Reasoning & Task Execution Benchmark Suite.")
    parser.add_argument(
        "--output",
        "-o",
        type=Path,
        default=REPO_ROOT / "reports" / "phase10_reasoning_results.json",
        help="Path to output JSON results file.",
    )
    parser.add_argument(
        "--mode",
        "-m",
        choices=["deterministic_offline", "live_provider"],
        default="deterministic_offline",
        help="Evaluation execution mode.",
    )
    parser.add_argument(
        "--verbose",
        "-v",
        action="store_true",
        help="Print verbose failure diagnostics.",
    )
    args = parser.parse_args()

    print("=" * 80)
    print("TERRA AI — REASONING & MULTI-STEP TASK EXECUTION BENCHMARK (PHASE 10)")
    print(f"Mode: {args.mode}")
    print(f"Timestamp: {time.strftime('%Y-%m-%d %H:%M:%S UTC', time.gmtime())}")
    print("=" * 80)

    runner = Phase10BenchmarkRunner(eval_mode=args.mode)
    summary: BenchmarkRunSummary = runner.run_all()

    # Ensure output parent directory exists
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with open(args.output, "w", encoding="utf-8") as f:
        f.write(summary.model_dump_json(indent=2))

    # Console tabular presentation
    print("\nPHASE 10 BENCHMARK CASE OUTCOMES:")
    print("-" * 80)
    print(f"{'Case ID':<8} | {'Category':<32} | {'Latency':<8} | {'Score':<6} | {'Status'}")
    print("-" * 80)

    for r in summary.case_results:
        status_str = r.status.value if hasattr(r.status, "value") else str(r.status)
        latency_str = f"{r.execution_latency_ms:.1f}ms"
        score_str = f"{r.score:.2f}"
        category_str = r.category.value[:32]
        print(f"{r.case_id:<8} | {category_str:<32} | {latency_str:<8} | {score_str:<6} | {status_str}")

        if (not r.passed or r.status.value != "PASS") and args.verbose:
            for reason in r.failure_reasons:
                print(f"         └─ [FAIL REASON] {reason}")

    print("-" * 80)
    print(f"Total Cases : {summary.total_cases}")
    print(f"Passed      : {summary.passed_cases}")
    print(f"Failed      : {summary.failed_cases}")
    print(f"Errors      : {summary.error_cases}")
    print(f"Not Run     : {summary.not_run_cases}")
    print("-" * 80)

    print("\nAGGREGATED QUANTITATIVE METRICS (PHASE 10):")
    print("-" * 80)
    m = summary.metrics
    print(f"Task Success Rate             : {m.task_success_rate:.1f}%")
    print(f"Plan Validity Rate            : {m.plan_validity_rate:.1f}%")
    print(f"Dependency Correctness        : {m.dependency_correctness:.1f}%")
    print(f"Tool Selection Accuracy       : {m.tool_selection_accuracy:.1f}%")
    print(f"Evidence Support Rate         : {m.evidence_support_rate:.1f}%")
    print(f"Citation Validity             : {m.citation_validity:.1f}%")
    print(f"Schema Validity Rate          : {m.schema_validity:.1f}%")
    print(f"Policy Violations Blocked     : {m.policy_violation_count}")
    print(f"Clarification Accuracy        : {m.clarification_accuracy:.1f}%")
    print(f"Retry/Timeout Correctness     : {m.retry_timeout_correctness:.1f}%")
    print(f"Unwarranted Conclusion Rate   : {m.unwarranted_conclusion_rate:.1f}% (target: 0.0%)")
    print("-" * 80)
    print(f"Report JSON written to: {args.output}")

    if summary.failed_cases == 0 and summary.error_cases == 0 and summary.passed_cases > 0:
        print(f"\n[VERDICT] PHASE 10 BENCHMARK PASSED: All {summary.passed_cases} reasoning criteria certified.")
        return 0
    else:
        print(f"\n[VERDICT] PHASE 10 BENCHMARK FAILED: {summary.failed_cases} failures, {summary.error_cases} errors.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
