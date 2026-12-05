#!/usr/bin/env python3
"""Terra AI — Semantic Retrieval Quality & Ranking Evaluation Runner (Phase 9H / Phase 9I).

Evaluates the information retrieval quality of the semantic retrieval subsystem:
1. Computes Precision@K, Recall@K, and Mean Reciprocal Rank (MRR).
2. Verifies safety invariants: high vector similarity NEVER elevates review_status to VERIFIED.
3. Outputs structured machine-readable JSON and formatted terminal reports.
4. Truthful fail-closed reporting: when no approved ground truth exists, reports
   NO_APPROVED_GROUND_TRUTH / BLOCKED without falsifying retrieval numbers.
5. Audits corpus consistency and intentional negative queries.

Usage:
    python scripts/evaluate_retrieval.py [--benchmark-file benchmarks/retrieval/manifest.json] [--output reports/retrieval_evaluation_results.json]
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
import time
from typing import List, Optional

# Ensure repository root is on sys.path
SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

# Safe UTF-8 console output on Windows
try:
    if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
        sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from packages.schemas.retrieval_eval import (
    RetrievalBenchmarkManifest,
    RetrievalEvaluationReport,
)
from services.retrieval.evaluator import SemanticRetrievalEvaluator
from services.retrieval.semantic_retrieval import SemanticRetrievalService


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Terra AI Semantic Retrieval Benchmark Evaluation Runner (Phase 9H / Phase 9I)."
    )
    parser.add_argument(
        "--benchmark-file",
        "-b",
        type=Path,
        default=REPO_ROOT / "benchmarks" / "retrieval" / "manifest.json",
        help="Path to retrieval benchmark JSON manifest.",
    )
    parser.add_argument(
        "--output",
        "-o",
        type=Path,
        default=REPO_ROOT / "reports" / "retrieval_evaluation_results.json",
        help="Path to write machine-readable JSON report.",
    )
    parser.add_argument(
        "--k-values",
        type=int,
        nargs="+",
        default=[1, 3, 5],
        help="K cutoff thresholds to evaluate (default: 1 3 5).",
    )
    args = parser.parse_args()

    print("=" * 80)
    print("TERRA AI — SEMANTIC RETRIEVAL QUALITY & RANKING EVALUATION (PHASE 9I)")
    print(f"Timestamp      : {time.strftime('%Y-%m-%d %H:%M:%S UTC', time.gmtime())}")
    print(f"Benchmark File : {args.benchmark_file}")
    print("=" * 80)

    # Check existence of benchmark file
    if not args.benchmark_file.exists():
        print(f"\n[BLOCKED] Benchmark file '{args.benchmark_file}' not found.")
        print("          No ground truth relevance judgements currently exist on disk.")
        print("          Ground truth must be curated by domain experts before ranking metrics can be certified.")

        report = RetrievalEvaluationReport(
            evaluation_state="NO_GROUND_TRUTH",
            is_blocked=True,
            block_reason=f"Benchmark file '{args.benchmark_file}' not found.",
            total_queries=0,
            evaluated_queries=0,
            approved_queries_evaluated=0,
            skipped_queries_count=0,
            skipped_queries=[],
            queries_with_missing_corpus_docs=[],
            queries_with_no_results=0,
            queries_with_no_ground_truth=0,
            negative_queries_count=0,
            k_values=args.k_values,
            mean_precision_at_k={k: 0.0 for k in args.k_values},
            mean_recall_at_k={k: 0.0 for k in args.k_values},
            mean_reciprocal_rank=None,
            corpus_size=0,
            safety_invariants_preserved=True,
        )

        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(report.model_dump_json(indent=2), encoding="utf-8")
        print(f"\nReport written to: {args.output}")
        print("\n[VERDICT] BLOCKED [NO_GROUND_TRUTH]: Insufficient annotated data to evaluate semantic retrieval quality.")
        return 0

    try:
        data = json.loads(args.benchmark_file.read_text(encoding="utf-8"))
        manifest = RetrievalBenchmarkManifest.model_validate(data)
    except Exception as exc:
        print(f"\n[FAIL] Benchmark file failed validation: {exc}")
        return 1

    service = SemanticRetrievalService()
    evaluator = SemanticRetrievalEvaluator(service=service)
    report = evaluator.evaluate_manifest(
        manifest,
        k_values=args.k_values,
        require_populated_corpus=True,
    )

    # Save output
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(report.model_dump_json(indent=2), encoding="utf-8")

    # Console Presentation
    if report.per_query_results:
        print("\nRETRIEVAL SAMPLE BREAKDOWN:")
        print("-" * 80)
        print(
            f"{'Query ID':<10} | {'P@1':<6} | {'P@3':<6} | {'P@5':<6} | {'R@1':<6} | {'R@3':<6} | {'R@5':<6} | {'RR':<6} | {'Latency'}"
        )
        print("-" * 80)

        for q in report.per_query_results:
            p1 = q.precision_at_k.get(1, 0.0)
            p3 = q.precision_at_k.get(3, 0.0)
            p5 = q.precision_at_k.get(5, 0.0)
            r1 = q.recall_at_k.get(1, 0.0)
            r3 = q.recall_at_k.get(3, 0.0)
            r5 = q.recall_at_k.get(5, 0.0)
            print(
                f"{q.query_id:<10} | {p1:0.3f}  | {p3:0.3f}  | {p5:0.3f}  | {r1:0.3f}  | {r3:0.3f}  | {r5:0.3f}  | {q.reciprocal_rank:0.3f}  | {q.latency_ms:.1f}ms"
            )
        print("-" * 80)

    if report.skipped_queries:
        print("\nSKIPPED BENCHMARK QUERIES:")
        print("-" * 80)
        for s in report.skipped_queries:
            print(f"  - [{s.get('query_id')}]: {s.get('reason')}")
        print("-" * 80)

    print("\nAGGREGATED RETRIEVAL QUALITY METRICS:")
    print("-" * 80)
    print(f"Evaluation State              : {report.evaluation_state}")
    print(f"Total Declared Queries        : {report.total_queries}")
    print(f"Approved Queries Evaluated    : {report.approved_queries_evaluated}")
    print(f"Skipped Queries               : {report.skipped_queries_count}")
    print(f"Queries With Zero Results     : {report.queries_with_no_results}")
    print(f"Queries With No Ground Truth  : {report.queries_with_no_ground_truth}")
    print(f"Intentional Negative Queries  : {report.negative_queries_count}")
    print(f"Corpus Size (Records in Repo) : {report.corpus_size}")
    print(f"Embedding Model Identifier    : {report.model_id or 'N/A'}")

    for k in args.k_values:
        p_k = report.mean_precision_at_k.get(k, 0.0)
        r_k = report.mean_recall_at_k.get(k, 0.0)
        print(f"Macro-Average Precision@{k:<2}    : {p_k * 100:.2f}%")
        print(f"Macro-Average Recall@{k:<2}       : {r_k * 100:.2f}%")

    if report.mean_reciprocal_rank is not None:
        print(f"Mean Reciprocal Rank (MRR)    : {report.mean_reciprocal_rank:.4f}")
    else:
        print("Mean Reciprocal Rank (MRR)    : N/A")

    print(f"Safety Invariant Preserved    : {'YES (RAW records never elevated to VERIFIED)' if report.safety_invariants_preserved else 'VIOLATED'}")
    print(f"Report Output Written To      : {args.output.resolve()}")
    print("-" * 80)

    if report.evaluation_state == "EVALUATED":
        print("\n[VERDICT] RETRIEVAL BENCHMARK EVALUATED: Results recorded.")
    else:
        print(f"\n[VERDICT] {report.evaluation_state}: {report.block_reason}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
