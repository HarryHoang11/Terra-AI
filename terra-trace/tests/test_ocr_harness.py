"""Verification Suite for Physical OCR Evaluation Harness (Phase 5 Quality Gate).

Validates:
1. Detection of BLOCKED state when evaluating repository without physical images.
2. Character Error Rate (CER) with symmetrical Unicode NFC normalization (including Vietnamese diacritics).
3. Word Error Rate (WER) with word tokenization and Levenshtein alignment.
4. Header magic byte validation for supported raster image formats (PNG, JPEG, WebP, BMP, TIFF).
5. Multi-state evaluation state machine:
   - NO_DIRECTORY
   - NO_IMAGES
   - INVALID_MANIFEST
   - SYNTHETIC_ONLY (strict barrier preventing synthetic smoke assets from faking production pass)
   - INSUFFICIENT_EVIDENCE (< 10 physical samples)
   - BENCHMARK_PASSED / BENCHMARK_FAILED
"""

import json
from pathlib import Path
import tempfile
import pytest

from services.vision.ocr_harness import (
    OCRDatasetManifest,
    OCREvaluationReport,
    OCRSampleAnnotation,
    PhysicalOCREvaluationHarness,
)


def test_ocr_harness_reports_blocked_on_repo_root():
    """Harness must report BLOCKED when evaluating repository with no physical images."""
    repo_root = Path(__file__).parent.parent
    harness = PhysicalOCREvaluationHarness()
    report = harness.evaluate_directory(repo_root)

    assert report.is_blocked is True
    assert report.total_images_found == 0
    assert "BLOCKED" in report.block_reason
    assert "No physical image assets" in report.block_reason
    assert report.evaluation_state == "NO_IMAGES"


def test_ocr_harness_cer_computations():
    """Harness must compute accurate Character Error Rates."""
    # Exact match: CER = 0.0
    cer_exact = PhysicalOCREvaluationHarness.compute_cer("LOT12345", "LOT12345")
    assert cer_exact == 0.0

    # 1 substitution in 8 chars = 1/8 = 0.125
    cer_sub = PhysicalOCREvaluationHarness.compute_cer("LOT12345", "LOT1234S")
    assert pytest.approx(cer_sub, 0.01) == 0.125

    # Completely different
    cer_diff = PhysicalOCREvaluationHarness.compute_cer("ABCDEFGH", "12345678")
    assert cer_diff == 1.0

    # Empty reference vs empty hypothesis
    assert PhysicalOCREvaluationHarness.compute_cer("", "") == 0.0
    assert PhysicalOCREvaluationHarness.compute_cer("", "hello") == 1.0


def test_ocr_harness_wer_computations():
    """Harness must compute accurate Word Error Rates with tokenization."""
    # Exact word match: WER = 0.0
    wer_exact = PhysicalOCREvaluationHarness.compute_wer(
        "TERRA BABY SHAMPOO LOT 100",
        "TERRA BABY SHAMPOO LOT 100",
    )
    assert wer_exact == 0.0

    # 1 word substituted out of 5 words = 1/5 = 0.20
    wer_sub = PhysicalOCREvaluationHarness.compute_wer(
        "TERRA BABY SHAMPOO LOT 100",
        "TERRA BABY LOTION LOT 100",
    )
    assert pytest.approx(wer_sub, 0.01) == 0.20

    # 1 word deleted: 4 words instead of 5 = 1/5 = 0.20
    wer_del = PhysicalOCREvaluationHarness.compute_wer(
        "TERRA BABY SHAMPOO LOT 100",
        "TERRA BABY SHAMPOO 100",
    )
    assert pytest.approx(wer_del, 0.01) == 0.20

    # Completely different words
    wer_diff = PhysicalOCREvaluationHarness.compute_wer("HELLO WORLD", "FOO BAR")
    assert wer_diff == 1.0

    # Empty cases
    assert PhysicalOCREvaluationHarness.compute_wer("", "") == 0.0
    assert PhysicalOCREvaluationHarness.compute_wer("", "word") == 1.0


def test_ocr_harness_vietnamese_unicode_normalization():
    """Harness must symmetrically normalize composite NFD and precomposed NFC Vietnamese text."""
    # Sữa tắm em bé: Composite NFD (S + u + combining tilde + a + ...) vs Precomposed NFC
    nfc_text = "Sữa tắm trẻ em Terra"
    # Create NFD decomposed version manually
    import unicodedata
    nfd_text = unicodedata.normalize("NFD", nfc_text)

    # Without NFC normalization, NFD text has extra combining codepoints
    assert len(nfd_text) > len(nfc_text)

    # With symmetrical normalization, CER and WER MUST be exactly 0.0
    cer = PhysicalOCREvaluationHarness.compute_cer(nfc_text, nfd_text)
    wer = PhysicalOCREvaluationHarness.compute_wer(nfc_text, nfd_text)
    assert cer == 0.0
    assert wer == 0.0


def test_image_file_magic_byte_validation():
    """Harness must validate magic bytes and reject zero-byte or spoofed extension files."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmppath = Path(tmpdir)

        # 1. Valid PNG
        valid_png = tmppath / "valid.png"
        valid_png.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 32)
        is_val, fmt, err = PhysicalOCREvaluationHarness.validate_image_file(valid_png)
        assert is_val is True
        assert fmt == "png"
        assert err is None

        # 2. Valid JPEG
        valid_jpg = tmppath / "valid.jpg"
        valid_jpg.write_bytes(b"\xFF\xD8\xFF\xE0" + b"\x00" * 32)
        is_val, fmt, err = PhysicalOCREvaluationHarness.validate_image_file(valid_jpg)
        assert is_val is True
        assert fmt == "jpeg"

        # 3. Valid BMP
        valid_bmp = tmppath / "valid.bmp"
        valid_bmp.write_bytes(b"BM" + b"\x00" * 32)
        is_val, fmt, err = PhysicalOCREvaluationHarness.validate_image_file(valid_bmp)
        assert is_val is True
        assert fmt == "bmp"

        # 4. Zero-byte file with image extension
        zero_file = tmppath / "empty.png"
        zero_file.write_bytes(b"")
        is_val, fmt, err = PhysicalOCREvaluationHarness.validate_image_file(zero_file)
        assert is_val is False
        assert "empty" in err.lower()

        # 5. Spoofed extension (HTML or text renamed to .jpg)
        fake_jpg = tmppath / "fake.jpg"
        fake_jpg.write_bytes(b"<html><body>Not an image</body></html>")
        is_val, fmt, err = PhysicalOCREvaluationHarness.validate_image_file(fake_jpg)
        assert is_val is False
        assert "magic byte" in err.lower()


def test_ocr_harness_multi_state_synthetic_and_manifest_enforcement():
    """Harness must enforce multi-state transitions: INVALID_MANIFEST, SYNTHETIC_ONLY, INSUFFICIENT_EVIDENCE."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmppath = Path(tmpdir)
        harness = PhysicalOCREvaluationHarness(dataset_dir=tmppath)

        # State 1: NO_IMAGES (empty dir)
        rep1 = harness.evaluate_directory(tmppath)
        assert rep1.is_blocked is True
        assert rep1.evaluation_state == "NO_IMAGES"

        # State 2: INVALID_MANIFEST (Valid image exists, but manifest.json missing)
        img1 = tmppath / "sample_01.png"
        img1.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 64)
        rep2 = harness.evaluate_directory(tmppath)
        assert rep2.is_blocked is True
        assert rep2.evaluation_state == "INVALID_MANIFEST"
        assert "manifest.json" in rep2.block_reason

        # State 3: SYNTHETIC_ONLY (manifest exists but is_synthetic = True)
        manifest_synthetic = OCRDatasetManifest(
            dataset_version="1.0",
            description="Synthetic Smoke Test Label Dataset",
            is_synthetic=True,
            samples=[
                OCRSampleAnnotation(
                    image_file="sample_01.png",
                    ground_truth_text="SYNTHETIC LABEL LOT 99",
                    is_synthetic=True,
                )
            ],
        )
        (tmppath / "manifest.json").write_text(json.dumps(manifest_synthetic.model_dump()), encoding="utf-8")
        rep3 = harness.evaluate_directory(tmppath)
        assert rep3.is_blocked is True
        assert rep3.evaluation_state == "SYNTHETIC_ONLY"
        assert "synthetic" in rep3.block_reason.lower()

        # State 4: INSUFFICIENT_EVIDENCE (physical images, but < 10 samples)
        manifest_few = OCRDatasetManifest(
            dataset_version="1.0",
            description="Physical packaging samples",
            is_synthetic=False,
            samples=[
                OCRSampleAnnotation(
                    image_file="sample_01.png",
                    ground_truth_text="PHYSICAL LABEL LOT 99",
                    is_synthetic=False,
                )
            ],
        )
        (tmppath / "manifest.json").write_text(json.dumps(manifest_few.model_dump()), encoding="utf-8")
        rep4 = harness.evaluate_directory(tmppath)
        assert rep4.is_blocked is True
        assert rep4.evaluation_state == "INSUFFICIENT_EVIDENCE"
        assert "minimum of 10" in rep4.block_reason.lower()


def test_ocr_harness_benchmark_passed_when_ten_real_samples_pass():
    """Harness must yield BENCHMARK_PASSED only when >= 10 physical samples are evaluated and meet criteria."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmppath = Path(tmpdir)
        harness = PhysicalOCREvaluationHarness(dataset_dir=tmppath)

        samples = []
        for i in range(1, 11):
            fname = f"sample_{i:02d}.png"
            (tmppath / fname).write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 64)
            samples.append(
                OCRSampleAnnotation(
                    image_file=fname,
                    ground_truth_text=f"TERRA CERTIFIED PRODUCT SAMPLE {i:02d} LOT-A{i:02d}",
                    is_synthetic=False,
                )
            )

        manifest = OCRDatasetManifest(
            dataset_version="1.0",
            description="10 Verified Physical Packaging Ground Truth Samples",
            is_synthetic=False,
            samples=samples,
        )
        (tmppath / "manifest.json").write_text(json.dumps(manifest.model_dump()), encoding="utf-8")

        report = harness.evaluate_directory(tmppath)
        assert report.is_blocked is False
        assert report.evaluation_state == "BENCHMARK_PASSED"
        assert report.total_images_found == 10
        assert report.character_error_rate == 0.0
        assert report.word_error_rate == 0.0
        assert report.block_reason is None


def test_ocr_harness_path_traversal_rejection():
    """Harness rejects directory traversal in manifest image paths."""
    from pydantic import ValidationError

    # 1. Directory traversal via ..
    with pytest.raises(ValidationError):
        OCRSampleAnnotation(
            image_file="../../escape.jpg",
            ground_truth_text="SECRET LABEL",
        )

    # 2. Absolute Windows path
    with pytest.raises(ValidationError):
        OCRSampleAnnotation(
            image_file="C:/Windows/system32/cmd.exe",
            ground_truth_text="CMD",
        )

    # 3. Absolute Unix path
    with pytest.raises(ValidationError):
        OCRSampleAnnotation(
            image_file="/etc/shadow",
            ground_truth_text="SHADOW",
        )


def test_ocr_harness_insufficient_disk_images_blocks():
    """Harness must report INSUFFICIENT_EVIDENCE if manifest has 12 samples but disk only has 3."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmppath = Path(tmpdir)
        harness = PhysicalOCREvaluationHarness(dataset_dir=tmppath)

        # Create only 3 physical image files on disk
        for i in range(1, 4):
            fname = f"sample_{i:02d}.png"
            (tmppath / fname).write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 64)

        # But manifest defines 12 samples
        samples = []
        for i in range(1, 13):
            samples.append(
                OCRSampleAnnotation(
                    image_file=f"sample_{i:02d}.png",
                    ground_truth_text=f"SAMPLE {i:02d}",
                    is_synthetic=False,
                )
            )

        manifest = OCRDatasetManifest(
            dataset_version="1.0",
            description="12 annotated samples, but only 3 on disk",
            is_synthetic=False,
            samples=samples,
        )
        (tmppath / "manifest.json").write_text(json.dumps(manifest.model_dump()), encoding="utf-8")

        report = harness.evaluate_directory(tmppath)
        assert report.is_blocked is True
        assert report.evaluation_state == "INSUFFICIENT_EVIDENCE"
        assert "only 3 valid" in report.block_reason.lower()


def test_ocr_harness_evaluation_with_ocr_engine():
    """Harness evaluates directory using pluggable BaseOCREngine for prediction hypothesis."""
    from services.vision.extraction import MockOCREngine

    with tempfile.TemporaryDirectory() as tmpdir:
        tmppath = Path(tmpdir)
        harness = PhysicalOCREvaluationHarness(dataset_dir=tmppath)

        samples = []
        canned = {}
        for i in range(1, 11):
            fname = f"sample_{i:02d}.png"
            img_bytes = b"\x89PNG\r\n\x1a\n" + bytes([i]) * 64
            (tmppath / fname).write_bytes(img_bytes)
            import hashlib
            h = hashlib.sha256(img_bytes).hexdigest()
            text = f"PRODUCT SAMPLE {i:02d} LOT-A{i:02d}"
            canned[h] = text
            samples.append(
                OCRSampleAnnotation(
                    image_file=fname,
                    ground_truth_text=text,
                    is_synthetic=False,
                )
            )

        manifest = OCRDatasetManifest(
            dataset_version="1.0",
            description="10 Physical samples tested with MockOCREngine",
            is_synthetic=False,
            samples=samples,
        )
        (tmppath / "manifest.json").write_text(json.dumps(manifest.model_dump()), encoding="utf-8")

        engine = MockOCREngine(canned_responses=canned)
        report = harness.evaluate_directory(tmppath, ocr_engine=engine)
        assert report.is_blocked is False
        assert report.evaluation_state == "BENCHMARK_PASSED"
        assert report.character_error_rate == 0.0
        assert report.word_error_rate == 0.0

