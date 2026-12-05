"""Tests for Real-World Packaging OCR Evaluation Workflow (Phase 8.2).

Verifies:
1. Detailed per-sample result breakdown in OCREvaluationReport.
2. Accurate accounting of missing, invalid, and excluded samples.
3. Fail-closed penalty enforcement when OCR engine fails on a sample (never silently omitted).
4. Accurate Barcode exact match rate calculation.
5. Preserved SHA-256 evidence digests on evaluated samples.
6. Execution of the scripts/evaluate_ocr.py CLI tool.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import pytest

from services.vision.extraction import (
    BaseOCREngine,
    MockOCREngine,
    OCREngineResult,
    OCREngineUnavailableError,
    OCRToken,
    TesseractOCREngine,
)
from services.vision.ocr_harness import (
    OCRDatasetManifest,
    OCREvaluationReport,
    OCRSampleAnnotation,
    PhysicalOCREvaluationHarness,
)


def _create_mock_png(text: str, width: int = 300, height: int = 300) -> bytes:
    """Generate minimal valid PNG bytes with unique digest based on text."""
    # PNG signature + simple valid chunk layout
    seed = hashlib.sha256(text.encode("utf-8")).digest()
    return b"\x89PNG\r\n\x1a\n" + seed + b"\x00" * 64


def test_per_sample_evaluation_results_populated():
    """Harness must produce detailed, machine-readable per-sample evaluation breakdown."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmppath = Path(tmpdir)
        harness = PhysicalOCREvaluationHarness(dataset_dir=tmppath)

        samples = []
        canned = {}
        for i in range(1, 11):
            fname = f"sample_{i:02d}.png"
            text = (
                f"TERRA PHARMA VIETNAM\n"
                f"Tên sản phẩm: Dung dịch {i:02d}\n"
                f"Lô SX: LOT-2026-{i:03d}\n"
                f"Mã vạch: 89350000000{i:02d}"
            )
            img_bytes = _create_mock_png(text)
            (tmppath / fname).write_bytes(img_bytes)
            img_hash = hashlib.sha256(img_bytes).hexdigest()
            canned[img_hash] = text

            samples.append(
                OCRSampleAnnotation(
                    image_file=fname,
                    ground_truth_text=text,
                    ground_truth_lot=f"LOT-2026-{i:03d}",
                    ground_truth_barcode=f"89350000000{i:02d}",
                    category="carton",
                    is_synthetic=False,
                )
            )

        manifest = OCRDatasetManifest(
            dataset_version="1.0",
            description="10 Verified Physical Test Samples",
            is_synthetic=False,
            samples=samples,
        )
        (tmppath / "manifest.json").write_text(json.dumps(manifest.model_dump()), encoding="utf-8")

        engine = MockOCREngine(canned_responses=canned)
        report = harness.evaluate_directory(tmppath, ocr_engine=engine)

        assert report.is_blocked is False
        assert report.evaluation_state == "BENCHMARK_PASSED"
        assert len(report.per_sample_results) == 10

        first = report.per_sample_results[0]
        assert first.image_file == "sample_01.png"
        assert len(first.image_sha256) == 64
        assert first.status == "evaluated"
        assert first.character_error_rate == 0.0
        assert first.word_error_rate == 0.0
        assert first.lot_match is True
        assert first.barcode_match is True
        assert first.error_message is None
        assert report.barcode_decode_rate == 1.0


def test_harness_records_missing_and_invalid_samples():
    """Harness must explicitly report missing and invalid samples without crash."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmppath = Path(tmpdir)
        harness = PhysicalOCREvaluationHarness(dataset_dir=tmppath)

        samples = []
        # Create 10 valid images on disk
        for i in range(1, 11):
            fname = f"sample_{i:02d}.png"
            text = f"SAMPLE {i:02d}"
            (tmppath / fname).write_bytes(_create_mock_png(text))
            samples.append(
                OCRSampleAnnotation(
                    image_file=fname,
                    ground_truth_text=text,
                    is_synthetic=False,
                )
            )

        # Add 1 missing sample in manifest
        samples.append(
            OCRSampleAnnotation(
                image_file="sample_ghost_11.png",
                ground_truth_text="GHOST SAMPLE",
                is_synthetic=False,
            )
        )

        # Add 1 corrupted sample (0-byte file)
        (tmppath / "sample_corrupt_12.png").write_bytes(b"")
        samples.append(
            OCRSampleAnnotation(
                image_file="sample_corrupt_12.png",
                ground_truth_text="CORRUPT SAMPLE",
                is_synthetic=False,
            )
        )

        manifest = OCRDatasetManifest(
            dataset_version="1.0",
            description="12 Samples with Missing and Corrupt Items",
            is_synthetic=False,
            samples=samples,
        )
        (tmppath / "manifest.json").write_text(json.dumps(manifest.model_dump()), encoding="utf-8")

        report = harness.evaluate_directory(tmppath)
        assert len(report.missing_samples) == 1
        assert "sample_ghost_11.png" in report.missing_samples
        assert len(report.invalid_samples) == 1
        assert "sample_corrupt_12.png" in report.invalid_samples[0]
        assert len(report.per_sample_results) == 10


def test_ocr_engine_failure_penalizes_metrics_and_records_error():
    """OCR engine failures must be recorded and factor into aggregate CER/WER (not omitted)."""
    class CrashingOCREngine(BaseOCREngine):
        def process_image(self, image_bytes: bytes, language: str = "vi", timeout_seconds: float = 10.0) -> OCREngineResult:
            # Crash when payload contains CRASH
            if b"CRASH" in image_bytes:
                raise RuntimeError("Hardware OCR Accelerator Fault")
            return OCREngineResult(
                raw_text="SAMPLE MATCH",
                tokens=[OCRToken(text="SAMPLE", confidence=0.9), OCRToken(text="MATCH", confidence=0.9)],
                engine_name="crashing_mock",
            )

    with tempfile.TemporaryDirectory() as tmpdir:
        tmppath = Path(tmpdir)
        harness = PhysicalOCREvaluationHarness(dataset_dir=tmppath)

        samples = []
        for i in range(1, 11):
            fname = f"sample_{i:02d}.png"
            text = "SAMPLE MATCH"
            payload = b"CRASH" if i == 5 else b"VALID"
            img_bytes = b"\x89PNG\r\n\x1a\n" + payload + bytes([i]) * 64
            (tmppath / fname).write_bytes(img_bytes)
            samples.append(
                OCRSampleAnnotation(
                    image_file=fname,
                    ground_truth_text=text,
                    is_synthetic=False,
                )
            )

        manifest = OCRDatasetManifest(
            dataset_version="1.0",
            description="10 samples with 1 OCR crash",
            is_synthetic=False,
            samples=samples,
        )
        (tmppath / "manifest.json").write_text(json.dumps(manifest.model_dump()), encoding="utf-8")

        engine = CrashingOCREngine()
        report = harness.evaluate_directory(tmppath, ocr_engine=engine)

        assert len(report.ocr_errors) == 1
        assert "sample_05.png" in report.ocr_errors[0]
        assert "Hardware OCR Accelerator Fault" in report.ocr_errors[0]

        # 9 samples had CER=0.0, 1 sample had CER=1.0 -> average CER = 1.0 / 10 = 0.10
        assert report.character_error_rate == pytest.approx(0.10, 0.01)
        assert report.word_error_rate == pytest.approx(0.10, 0.01)
        # CER 0.10 > 0.05 threshold -> BENCHMARK_FAILED
        assert report.evaluation_state == "BENCHMARK_FAILED"


def test_excluded_samples_omitted_from_scoring_but_recorded():
    """Samples with exclude_from_scoring=True must not count in valid_evaluated_samples."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmppath = Path(tmpdir)
        harness = PhysicalOCREvaluationHarness(dataset_dir=tmppath)

        samples = []
        for i in range(1, 10):  # 9 active samples
            fname = f"sample_{i:02d}.png"
            text = f"SAMPLE {i:02d}"
            (tmppath / fname).write_bytes(_create_mock_png(text))
            samples.append(
                OCRSampleAnnotation(
                    image_file=fname,
                    ground_truth_text=text,
                    is_synthetic=False,
                )
            )

        # 10th sample excluded from scoring
        (tmppath / "sample_excluded_10.png").write_bytes(_create_mock_png("EXCLUDED"))
        samples.append(
            OCRSampleAnnotation(
                image_file="sample_excluded_10.png",
                ground_truth_text="EXCLUDED",
                is_synthetic=False,
                exclude_from_scoring=True,
            )
        )

        manifest = OCRDatasetManifest(
            dataset_version="1.0",
            description="9 active + 1 excluded sample",
            is_synthetic=False,
            samples=samples,
        )
        (tmppath / "manifest.json").write_text(json.dumps(manifest.model_dump()), encoding="utf-8")

        report = harness.evaluate_directory(tmppath)
        assert len(report.excluded_samples) == 1
        assert "sample_excluded_10.png" in report.excluded_samples
        # Only 9 active samples < MIN_SAMPLES_FOR_RELEASE (10) -> INSUFFICIENT_EVIDENCE
        assert report.evaluation_state == "INSUFFICIENT_EVIDENCE"
        assert report.is_blocked is True


def test_barcode_exact_match_rate_computation():
    """Harness computes exact barcode match fraction across annotated samples."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmppath = Path(tmpdir)
        harness = PhysicalOCREvaluationHarness(dataset_dir=tmppath)

        samples = []
        canned = {}
        for i in range(1, 11):
            fname = f"sample_{i:02d}.png"
            # In first 5 samples, include barcode in hypothesis; in last 5, exclude it
            expected_barcode = f"89350000000{i:02d}"
            gt_text = f"PRODUCT {i:02d}\nBARCODE: {expected_barcode}"
            img_bytes = _create_mock_png(gt_text)
            (tmppath / fname).write_bytes(img_bytes)
            img_hash = hashlib.sha256(img_bytes).hexdigest()

            if i <= 5:
                canned[img_hash] = gt_text
            else:
                canned[img_hash] = f"PRODUCT {i:02d}\nBARCODE: 0000000000000"

            samples.append(
                OCRSampleAnnotation(
                    image_file=fname,
                    ground_truth_text=gt_text,
                    ground_truth_barcode=expected_barcode,
                    is_synthetic=False,
                )
            )

        manifest = OCRDatasetManifest(
            dataset_version="1.0",
            description="10 samples with 5 matching barcodes",
            is_synthetic=False,
            samples=samples,
        )
        (tmppath / "manifest.json").write_text(json.dumps(manifest.model_dump()), encoding="utf-8")

        engine = MockOCREngine(canned_responses=canned)
        report = harness.evaluate_directory(tmppath, ocr_engine=engine)

        assert report.barcode_decode_rate == 0.50
        assert sum(1 for s in report.per_sample_results if s.barcode_match is True) == 5
        assert sum(1 for s in report.per_sample_results if s.barcode_match is False) == 5


def test_evaluate_ocr_cli_execution():
    """scripts/evaluate_ocr.py CLI runner must execute cleanly and write output JSON."""
    repo_root = Path(__file__).resolve().parent.parent
    cli_path = repo_root / "scripts" / "evaluate_ocr.py"

    with tempfile.TemporaryDirectory() as tmpdir:
        output_json = Path(tmpdir) / "eval_out.json"

        # Run on tests/fixtures/images (which has 0 physical images -> NO_IMAGES)
        proc = subprocess.run(
            [sys.executable, str(cli_path), "--output", str(output_json)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
            cwd=str(repo_root),
        )

        assert proc.returncode == 0
        assert "REAL-WORLD PACKAGING OCR EVALUATION RUNNER" in proc.stdout
        assert "BLOCKED [NO_IMAGES]" in proc.stdout
        assert output_json.exists()

        data = json.loads(output_json.read_text(encoding="utf-8"))
        assert data["evaluation_state"] == "NO_IMAGES"
        assert data["is_blocked"] is True


def test_duplicate_annotation_in_manifest_rejected_by_schema():
    """Manifest with duplicate image_file entries must be rejected by Pydantic validator."""
    from pydantic import ValidationError

    with pytest.raises(ValidationError) as exc:
        OCRDatasetManifest(
            dataset_version="1.0",
            description="Duplicate test",
            samples=[
                OCRSampleAnnotation(image_file="sample_01.png", ground_truth_text="TEXT 1"),
                OCRSampleAnnotation(image_file="sample_01.png", ground_truth_text="TEXT 2"),
            ],
        )
    assert "duplicate image_file" in str(exc.value).lower()


def test_duplicate_image_payloads_detected_by_harness():
    """Harness must detect identical byte payloads across different file names."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmppath = Path(tmpdir)
        harness = PhysicalOCREvaluationHarness(dataset_dir=tmppath)

        samples = []
        identical_png = _create_mock_png("IDENTICAL")
        for i in range(1, 11):
            fname = f"sample_{i:02d}.png"
            # Samples 1 and 2 share identical bytes
            payload = identical_png if i in (1, 2) else _create_mock_png(f"TEXT {i}")
            (tmppath / fname).write_bytes(payload)
            samples.append(
                OCRSampleAnnotation(
                    image_file=fname,
                    ground_truth_text=f"TEXT {i}",
                    is_synthetic=False,
                )
            )

        manifest = OCRDatasetManifest(
            dataset_version="1.0",
            description="Dataset with duplicate image content",
            is_synthetic=False,
            samples=samples,
        )
        (tmppath / "manifest.json").write_text(json.dumps(manifest.model_dump()), encoding="utf-8")

        report = harness.evaluate_directory(tmppath)
        assert len(report.duplicate_samples) == 1
        assert "sample_02.png" in report.duplicate_samples[0]
        assert "sample_01.png" in report.duplicate_samples[0]


def test_unreferenced_images_on_disk_detected_by_harness():
    """Harness must report valid image files present on disk that lack annotations in manifest."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmppath = Path(tmpdir)
        harness = PhysicalOCREvaluationHarness(dataset_dir=tmppath)

        samples = []
        for i in range(1, 11):
            fname = f"sample_{i:02d}.png"
            (tmppath / fname).write_bytes(_create_mock_png(f"TEXT {i}"))
            samples.append(
                OCRSampleAnnotation(
                    image_file=fname,
                    ground_truth_text=f"TEXT {i}",
                    is_synthetic=False,
                )
            )

        # Place an 11th image on disk that is NOT in manifest
        (tmppath / "sample_unreferenced_11.png").write_bytes(_create_mock_png("ORPHAN"))

        manifest = OCRDatasetManifest(
            dataset_version="1.0",
            description="Dataset with unreferenced image",
            is_synthetic=False,
            samples=samples,
        )
        (tmppath / "manifest.json").write_text(json.dumps(manifest.model_dump()), encoding="utf-8")

        report = harness.evaluate_directory(tmppath)
        assert len(report.unreferenced_samples) == 1
        assert "sample_unreferenced_11.png" in report.unreferenced_samples


def test_cli_blocks_overwriting_manifest_or_dataset_files():
    """CLI runner must reject --output targeting manifest.json or existing files in dataset."""
    repo_root = Path(__file__).resolve().parent.parent
    cli_path = repo_root / "scripts" / "evaluate_ocr.py"

    with tempfile.TemporaryDirectory() as tmpdir:
        tmppath = Path(tmpdir)
        manifest_file = tmppath / "manifest.json"
        manifest_file.write_text("{}", encoding="utf-8")

        # Attempt to overwrite manifest.json with --output
        proc = subprocess.run(
            [sys.executable, str(cli_path), "--dataset-dir", str(tmppath), "--output", str(manifest_file)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
            cwd=str(repo_root),
        )

        assert proc.returncode == 1
        assert "would overwrite ground truth annotation file" in proc.stdout
        assert manifest_file.read_text(encoding="utf-8") == "{}"  # Verified not overwritten


def test_zero_barcodes_returns_none_rate():
    """When dataset annotations contain zero barcodes, barcode_decode_rate must be None (not 1.0)."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmppath = Path(tmpdir)
        harness = PhysicalOCREvaluationHarness(dataset_dir=tmppath)

        samples = []
        for i in range(1, 11):
            fname = f"sample_{i:02d}.png"
            (tmppath / fname).write_bytes(_create_mock_png(f"TEXT {i}"))
            samples.append(
                OCRSampleAnnotation(
                    image_file=fname,
                    ground_truth_text=f"TEXT {i}",
                    ground_truth_barcode=None,  # No barcodes declared
                    is_synthetic=False,
                )
            )

        manifest = OCRDatasetManifest(
            dataset_version="1.0",
            description="Dataset with no barcodes",
            is_synthetic=False,
            samples=samples,
        )
        (tmppath / "manifest.json").write_text(json.dumps(manifest.model_dump()), encoding="utf-8")

        report = harness.evaluate_directory(tmppath)
        assert report.barcode_decode_rate is None


def test_micro_corpus_cer_wer_computed_correctly():
    """Harness must accurately compute micro-average (corpus-level) CER and WER."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmppath = Path(tmpdir)
        harness = PhysicalOCREvaluationHarness(dataset_dir=tmppath)

        # 10 samples: 9 short exact matches (10 chars), 1 long sample with 5 char errors (100 chars)
        samples = []
        canned = {}
        for i in range(1, 10):
            fname = f"sample_{i:02d}.png"
            text = "SHORT PASS"
            img_bytes = _create_mock_png(f"{text}_{i}")
            (tmppath / fname).write_bytes(img_bytes)
            canned[hashlib.sha256(img_bytes).hexdigest()] = text
            samples.append(OCRSampleAnnotation(image_file=fname, ground_truth_text=text, is_synthetic=False))

        # Sample 10: 100 characters, 5 character errors
        gt_10 = "A" * 100
        hyp_10 = "A" * 95 + "B" * 5
        fname_10 = "sample_10.png"
        img_bytes_10 = _create_mock_png("SAMPLE_10")
        (tmppath / fname_10).write_bytes(img_bytes_10)
        canned[hashlib.sha256(img_bytes_10).hexdigest()] = hyp_10
        samples.append(OCRSampleAnnotation(image_file=fname_10, ground_truth_text=gt_10, is_synthetic=False))

        manifest = OCRDatasetManifest(
            dataset_version="1.0",
            description="Corpus CER test",
            is_synthetic=False,
            samples=samples,
        )
        (tmppath / "manifest.json").write_text(json.dumps(manifest.model_dump()), encoding="utf-8")

        engine = MockOCREngine(canned_responses=canned)
        report = harness.evaluate_directory(tmppath, ocr_engine=engine)

        assert report.corpus_character_error_rate is not None
        # Total ref chars: 9 * 10 + 100 = 190. Total char dist: 0 + 5 = 5. Corpus CER = 5 / 190 ≈ 0.0263
        assert pytest.approx(report.corpus_character_error_rate, 0.001) == (5.0 / 190.0)
        # Macro CER: (9 * 0.0 + 1 * (5/100)) / 10 = 0.05 / 10 = 0.005
        assert pytest.approx(report.character_error_rate, 0.001) == 0.005
        assert report.engine_name == "MockOCREngine"
        assert report.is_ground_truth_baseline is False


def test_tesseract_engine_cmd_resolution_and_env():
    """TesseractOCREngine must resolve custom paths, environment variables, or fallback."""
    # 1. Explicit command override
    eng = TesseractOCREngine(tesseract_cmd=r"C:\Custom\tesseract.exe")
    assert eng.tesseract_cmd == r"C:\Custom\tesseract.exe"

    # 2. Environment variable override
    orig_env = os.environ.get("TESSERACT_CMD")
    try:
        os.environ["TESSERACT_CMD"] = r"C:\Env\tesseract.exe"
        eng_env = TesseractOCREngine()
        assert eng_env.tesseract_cmd == r"C:\Env\tesseract.exe"
    finally:
        if orig_env is not None:
            os.environ["TESSERACT_CMD"] = orig_env
        else:
            os.environ.pop("TESSERACT_CMD", None)


def test_tesseract_engine_tessdata_dir_configuration():
    """TesseractOCREngine must properly store custom tessdata_dir and fallback to env."""
    custom_dir = r"C:\Custom\tessdata"
    eng = TesseractOCREngine(tessdata_dir=custom_dir)
    assert eng.tessdata_dir == custom_dir

    orig_prefix = os.environ.get("TESSDATA_PREFIX")
    try:
        os.environ["TESSDATA_PREFIX"] = r"C:\Env\tessdata"
        eng_env = TesseractOCREngine()
        assert eng_env.tessdata_dir == r"C:\Env\tessdata"
    finally:
        if orig_prefix is not None:
            os.environ["TESSDATA_PREFIX"] = orig_prefix
        else:
            os.environ.pop("TESSDATA_PREFIX", None)


def test_harness_forwards_timeout_to_ocr_engine():
    """Harness must forward timeout_seconds to ocr_engine.process_image."""
    class SpyOCREngine(BaseOCREngine):
        def __init__(self):
            self.last_timeout: float | None = None

        def process_image(self, image_bytes: bytes, language: str = "vi", timeout_seconds: float = 10.0) -> OCREngineResult:
            self.last_timeout = timeout_seconds
            return OCREngineResult(
                raw_text="SPY TEXT",
                tokens=[OCRToken(text="SPY", confidence=1.0), OCRToken(text="TEXT", confidence=1.0)],
                detected_language=language,
                engine_name="SpyOCR",
                latency_ms=1.0,
                is_mock=True,
            )

    with tempfile.TemporaryDirectory() as tmpdir:
        tmppath = Path(tmpdir)
        harness = PhysicalOCREvaluationHarness(dataset_dir=tmppath)

        samples = []
        for i in range(1, 11):
            fname = f"sample_{i:02d}.png"
            img_bytes = _create_mock_png(f"test_{i}")
            (tmppath / fname).write_bytes(img_bytes)
            samples.append(
                OCRSampleAnnotation(
                    image_file=fname,
                    ground_truth_text="SPY TEXT",
                    is_synthetic=False,
                )
            )

        manifest = OCRDatasetManifest(
            dataset_version="1.0",
            description="Spy timeout test",
            is_synthetic=False,
            samples=samples,
        )
        (tmppath / "manifest.json").write_text(json.dumps(manifest.model_dump()), encoding="utf-8")

        spy = SpyOCREngine()
        report = harness.evaluate_directory(tmppath, ocr_engine=spy, timeout_seconds=45.0)

        assert report.is_blocked is False
        assert report.evaluation_state == "BENCHMARK_PASSED"
        assert spy.last_timeout == 45.0


def test_cli_accepts_timeout_and_tessdata_dir_args():
    """CLI script evaluate_ocr.py must document --timeout and --tessdata-dir."""
    script_path = Path(__file__).resolve().parent.parent / "scripts" / "evaluate_ocr.py"
    proc = subprocess.run(
        [sys.executable, str(script_path), "--help"],
        capture_output=True,
        text=True,
        timeout=15.0,
    )
    assert proc.returncode == 0
    assert "--timeout" in proc.stdout
    assert "--tessdata-dir" in proc.stdout


