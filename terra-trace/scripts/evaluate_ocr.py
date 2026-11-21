#!/usr/bin/env python3
"""Physical Packaging OCR Evaluation CLI Runner (Phase 8.2).

Executes reproducible evaluation of Vietnamese packaging-label OCR using physical photographs
and independently reviewed ground truth annotations.

Outputs:
1. Machine-readable JSON report preserving sample digests, errors, and aggregate CER/WER.
2. Formatted terminal summary with per-sample breakdown and diagnostic audits.

Usage:
    python scripts/evaluate_ocr.py [--dataset-dir tests/fixtures/images] [--engine auto|tesseract|mock|ground_truth] [--output reports/ocr_evaluation_results.json]
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
import time
from typing import Optional

# Ensure repository root is on sys.path
SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

# Safe UTF-8 output on Windows console
try:
    if sys.stdout.encoding.lower() != "utf-8":
        sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from services.vision.extraction import (
    BaseOCREngine,
    MockOCREngine,
    TesseractOCREngine,
)
from services.vision.ocr_harness import (
    OCREvaluationReport,
    PhysicalOCREvaluationHarness,
)


def select_engine(
    engine_choice: str,
    tesseract_cmd: Optional[str] = None,
    tessdata_dir: Optional[str] = None,
) -> tuple[Optional[BaseOCREngine], str]:
    """Select and configure low-level OCR engine based on availability and flags."""
    if engine_choice == "ground_truth":
        return None, "Ground Truth Exact Alignment (Annotation Baseline Only — NO Model Inference)"

    if engine_choice == "mock":
        return MockOCREngine(), "Deterministic Mock OCR Engine"

    tess = TesseractOCREngine(tesseract_cmd=tesseract_cmd, tessdata_dir=tessdata_dir)
    if engine_choice == "tesseract":
        if not tess.is_available:
            print(f"[WARNING] Tesseract executable ('{tess.tesseract_cmd}') was requested but is NOT available in system PATH.")
        return tess, f"Tesseract OCR ({tess.tesseract_cmd})"

    # Auto mode:
    if tess.is_available:
        langs = tess.get_available_languages()
        return tess, f"Tesseract OCR (langs: {', '.join(langs) or 'default'})"

    # In auto mode when Tesseract is missing, do NOT fake ground truth; report unavailable engine fail-closed
    return tess, f"Tesseract OCR [NOT INSTALLED: '{tess.tesseract_cmd}' not found in PATH]"


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Reproducible Vietnamese Packaging OCR Evaluation Runner (Phase 8.2)."
    )
    parser.add_argument(
        "--dataset-dir",
        "-d",
        type=Path,
        default=REPO_ROOT / "tests" / "fixtures" / "images",
        help="Path to directory containing dataset images and manifest.json.",
    )
    parser.add_argument(
        "--engine",
        "-e",
        choices=["auto", "tesseract", "mock", "ground_truth"],
        default="auto",
        help="OCR engine implementation to evaluate (default: auto).",
    )
    parser.add_argument(
        "--output",
        "-o",
        type=Path,
        default=REPO_ROOT / "reports" / "ocr_evaluation_results.json",
        help="Path to machine-readable JSON output report.",
    )
    parser.add_argument(
        "--tesseract-cmd",
        type=str,
        default=None,
        help="Custom path or command for Tesseract binary.",
    )
    parser.add_argument(
        "--tessdata-dir",
        type=str,
        default=None,
        help="Path to directory containing Tesseract language models (tessdata).",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=10.0,
        help="Timeout in seconds per OCR image processing call (default: 10.0).",
    )
    parser.add_argument(
        "--verbose",
        "-v",
        action="store_true",
        help="Display verbose transcription references and hypotheses.",
    )
    args = parser.parse_args()

    # Safety Guard: Ensure output file cannot overwrite dataset assets or ground truth annotations
    dest_resolved = args.output.resolve()
    dataset_resolved = args.dataset_dir.resolve()
    manifest_resolved = (dataset_resolved / "manifest.json").resolve()

    if dest_resolved == manifest_resolved:
        print(f"[FATAL ERROR] Output path '{args.output}' would overwrite ground truth annotation file 'manifest.json'.")
        return 1

    if dataset_resolved.exists() and dest_resolved.is_relative_to(dataset_resolved) and dest_resolved.exists():
        print(f"[FATAL ERROR] Output path '{args.output}' points to an existing file in dataset directory. Overwrite blocked.")
        return 1

    engine, engine_desc = select_engine(args.engine, args.tesseract_cmd, args.tessdata_dir)

    print("=" * 80)
    print("TERRA AI — REAL-WORLD PACKAGING OCR EVALUATION RUNNER (PHASE 8.2)")
    print(f"Timestamp   : {time.strftime('%Y-%m-%d %H:%M:%S UTC', time.gmtime())}")
    print(f"Dataset Dir : {args.dataset_dir}")
    print(f"Engine      : {engine_desc}")
    print("=" * 80)

    harness = PhysicalOCREvaluationHarness(dataset_dir=args.dataset_dir)
    report: OCREvaluationReport = harness.evaluate_directory(
        folder_path=args.dataset_dir,
        ocr_engine=engine,
        timeout_seconds=args.timeout,
    )

    # Ensure output parent directory exists
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with open(args.output, "w", encoding="utf-8") as f:
        f.write(report.model_dump_json(indent=2))

    # Console tabular presentation
    print("\nEVALUATION SAMPLE BREAKDOWN:")
    print("-" * 80)
    print(
        f"{'Image File':<32} | {'Status':<10} | {'CER':<6} | {'WER':<6} | {'Lot':<5} | {'Barcode':<7} | {'Category'}"
    )
    print("-" * 80)

    if report.per_sample_results:
        for res in report.per_sample_results:
            lot_str = "PASS" if res.lot_match is True else ("FAIL" if res.lot_match is False else "N/A")
            bar_str = "PASS" if res.barcode_match is True else ("FAIL" if res.barcode_match is False else "N/A")
            print(
                f"{res.image_file:<32} | {res.status:<10} | {res.character_error_rate:0.3f}  | {res.word_error_rate:0.3f}  | {lot_str:<5} | {bar_str:<7} | {res.category}"
            )
            if args.verbose and res.error_message:
                print(f"   [ERROR] {res.error_message}")
            if args.verbose and res.hypothesis_text != res.reference_text:
                print(f"   [REF] {res.reference_text[:60]}...")
                print(f"   [HYP] {res.hypothesis_text[:60]}...")
    else:
        print("  (No evaluated samples to display)")

    print("-" * 80)

    # Diagnostic Sections
    if report.missing_samples:
        print(f"\nMISSING ANNOTATED IMAGES ({len(report.missing_samples)}):")
        for m in report.missing_samples:
            print(f"  - [MISSING] {m}")

    if report.invalid_samples:
        print(f"\nINVALID OR CORRUPTED SAMPLES ({len(report.invalid_samples)}):")
        for inv in report.invalid_samples:
            print(f"  - [INVALID] {inv}")

    if report.duplicate_samples:
        print(f"\nDUPLICATE IMAGES DETECTED ({len(report.duplicate_samples)}):")
        for dup in report.duplicate_samples:
            print(f"  - [DUPLICATE] {dup}")

    if report.unreferenced_samples:
        print(f"\nUNREFERENCED IMAGES ON DISK ({len(report.unreferenced_samples)}):")
        for unref in report.unreferenced_samples:
            print(f"  - [UNREFERENCED] {unref}")

    if report.excluded_samples:
        print(f"\nEXCLUDED SAMPLES ({len(report.excluded_samples)}):")
        for exc in report.excluded_samples:
            print(f"  - [EXCLUDED] {exc}")

    if report.ocr_errors:
        print(f"\nOCR ENGINE FAILURES ({len(report.ocr_errors)}):")
        for err in report.ocr_errors:
            print(f"  - [ERROR] {err}")

    # Aggregated Quantitative Metrics
    print("\nAGGREGATED QUANTITATIVE METRICS:")
    print("-" * 80)
    print(f"Evaluation State               : {report.evaluation_state}")
    print(f"Engine Identifier              : {report.engine_name}")
    if report.engine_version:
        print(f"Engine Version                 : {report.engine_version}")
    if report.evaluation_timestamp:
        print(f"Evaluation Timestamp           : {report.evaluation_timestamp}")
    if report.total_processing_time_ms is not None:
        print(f"Total Processing Time          : {report.total_processing_time_ms:.2f} ms")
    print(f"Baseline Check (No OCR Model)  : {report.is_ground_truth_baseline}")
    print(f"Total Physical Images on Disk  : {report.total_images_found}")
    print(f"Eligible Samples Evaluated     : {report.evaluated_samples_count}")
    
    if report.character_error_rate is not None:
        print(f"Macro-Average CER              : {report.character_error_rate * 100:.2f}% (Target: <= 5.00%)")
    else:
        print("Macro-Average CER              : N/A (Evaluation Blocked)")

    if report.corpus_character_error_rate is not None:
        print(f"Corpus-Level (Micro) CER       : {report.corpus_character_error_rate * 100:.2f}%")

    if report.word_error_rate is not None:
        print(f"Macro-Average WER              : {report.word_error_rate * 100:.2f}% (Target: <= 15.00%)")
    else:
        print("Macro-Average WER              : N/A (Evaluation Blocked)")

    if report.corpus_word_error_rate is not None:
        print(f"Corpus-Level (Micro) WER       : {report.corpus_word_error_rate * 100:.2f}%")

    if report.lot_decode_rate is not None:
        print(f"Lot Exact Extraction Rate      : {report.lot_decode_rate * 100:.2f}%")
    else:
        print("Lot Exact Extraction Rate      : N/A")

    if report.barcode_decode_rate is not None:
        print(f"Barcode Exact Extraction Rate  : {report.barcode_decode_rate * 100:.2f}% (Target: >= 98.00%)")
    else:
        print("Barcode Exact Extraction Rate  : N/A")

    print(f"Report JSON Output             : {args.output.resolve()}")
    print("-" * 80)

    # Final Verdict Classification
    if report.evaluation_state == "BENCHMARK_PASSED":
        if report.is_ground_truth_baseline:
            print("\n[VERDICT] ANNOTATION BASELINE PASSED: Ground-truth reference self-consistency verified.")
        else:
            print("\n[VERDICT] BENCHMARK PASSED: All real packaging evaluation criteria certified.")
        return 0
    elif report.evaluation_state == "BENCHMARK_FAILED":
        print(f"\n[VERDICT] BENCHMARK FAILED: {report.block_reason}")
        return 1
    else:
        print(f"\n[VERDICT] BLOCKED [{report.evaluation_state}]: {report.block_reason}")
        return 0


if __name__ == "__main__":
    sys.exit(main())

