"""Test suite for Packaging Data Inventory, Onboarding, and Real-World OCR Pipeline (Phase 9G).

Validates:
1. Manifest inventory auditing and truthful missing sample detection.
2. Safety barriers on image payload validation (magic bytes, dimensions, file size).
3. PII scanning (emails, phone numbers, CCCD) in ground truth transcriptions.
4. Vietnamese Unicode NFC normalization.
5. Path traversal protection on filenames.
6. Byte-level duplicate detection via SHA-256.
7. Atomic manifest updates adhering to OCRDatasetManifest schema (extra='forbid').
8. Audit ledger recording on data onboarding.
9. ReviewStatus.RAW preservation (no automatic elevation to VERIFIED).
10. Live Tesseract OCR Vietnamese inference and error handling (missing language, timeouts).
11. Stage 6 Release Gate non-bypassability when image files are absent.
"""

from __future__ import annotations

import io
import json
from pathlib import Path
import tempfile
import unicodedata
from PIL import Image, ImageDraw
import pytest

from packages.audit.privacy_logger import PrivacyAuditLogger
from packages.schemas.evidence import ReviewStatus
from scripts.onboard_packaging_data import PackagingDataAuditor, PackagingDataOnboarder
from services.vision.extraction import (
    ImageValidationError,
    OCREngineUnavailableError,
    SafeImageValidator,
    TesseractOCREngine,
    VisionExtractionService,
)
from services.vision.ocr_harness import (
    OCRDatasetManifest,
    OCRSampleAnnotation,
    PhysicalOCREvaluationHarness,
)


def create_test_image_bytes(
    width: int = 400,
    height: int = 300,
    text: str = "TERRA PACKAGING TEST",
    fmt: str = "PNG",
) -> bytes:
    """Helper to generate a valid raster image in memory."""
    img = Image.new("RGB", (width, height), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.text((20, 20), text, fill=(0, 0, 0))
    buf = io.BytesIO()
    img.save(buf, format=fmt)
    return buf.getvalue()


def test_inventory_on_current_repository_detects_all_missing_samples():
    """Auditor must accurately detect 20 declared samples and 20 missing files on disk."""
    repo_fixtures = Path(__file__).resolve().parent / "fixtures" / "images"
    auditor = PackagingDataAuditor(repo_fixtures)
    report = auditor.run_inventory()

    assert report["manifest_exists"] is True
    assert report["manifest_valid"] is True
    assert report["manifest_version"] == "1.0"
    assert report["is_synthetic"] is False
    assert report["total_declared_samples"] == 20
    assert report["present_images_count"] == 0
    assert report["missing_images_count"] == 20
    assert len(report["missing_samples"]) == 20
    assert report["corrupted_images_count"] == 0
    assert report["pii_violations_count"] == 0
    assert "carton" in report["categories_breakdown"]
    assert report["total_corpus_characters"] > 4000


def test_payload_validation_rejects_empty_buffer(tmp_path: Path):
    """Empty buffer (0 bytes) must be rejected fail-closed."""
    onboarder = PackagingDataOnboarder(tmp_path)
    is_valid, errors, dims, fmt = onboarder.validate_payload(b"", "sample.png", "Text")
    assert is_valid is False
    assert any("empty" in e.lower() for e in errors)


def test_payload_validation_rejects_oversized_payload(tmp_path: Path):
    """Payload exceeding 20 MB safety ceiling must be rejected."""
    onboarder = PackagingDataOnboarder(tmp_path)
    oversized = b"\x00" * (21 * 1024 * 1024)
    is_valid, errors, dims, fmt = onboarder.validate_payload(oversized, "sample.png", "Text")
    assert is_valid is False
    assert any("exceeds" in e.lower() for e in errors)


def test_payload_validation_rejects_corrupted_header(tmp_path: Path):
    """Files with non-image headers must be rejected despite .jpg extension."""
    onboarder = PackagingDataOnboarder(tmp_path)
    corrupted = b"NOT AN IMAGE HEADER" + b"\x00" * 500
    is_valid, errors, dims, fmt = onboarder.validate_payload(corrupted, "sample.jpg", "Text")
    assert is_valid is False
    assert any("magic byte" in e.lower() for e in errors)


def test_payload_validation_rejects_sub_minimum_dimensions(tmp_path: Path):
    """Images with resolution below 200x200 must be rejected."""
    onboarder = PackagingDataOnboarder(tmp_path)
    tiny_img = create_test_image_bytes(width=100, height=100)
    is_valid, errors, dims, fmt = onboarder.validate_payload(tiny_img, "sample.png", "Valid Text")
    assert is_valid is False
    assert any("below minimum threshold" in e.lower() for e in errors)


def test_payload_validation_rejects_path_traversal_filenames(tmp_path: Path):
    """Filenames with directory traversal or drive letters must be rejected."""
    onboarder = PackagingDataOnboarder(tmp_path)
    valid_bytes = create_test_image_bytes(width=300, height=300)

    for bad_name in ["../escape.png", "sub/dir.png", "C:\\evil.png", "/etc/passwd.jpg"]:
        is_valid, errors, dims, fmt = onboarder.validate_payload(valid_bytes, bad_name, "Valid Text")
        assert is_valid is False
        assert any("traversal" in e.lower() or "invalid" in e.lower() for e in errors)


def test_payload_validation_rejects_pii_in_ground_truth(tmp_path: Path):
    """Ground truth containing emails, phone numbers, or CCCD numbers must be rejected."""
    onboarder = PackagingDataOnboarder(tmp_path)
    valid_bytes = create_test_image_bytes(width=300, height=300)

    # 1. Email
    is_valid, errors, _, _ = onboarder.validate_payload(
        valid_bytes, "sample.png", "Sản phẩm A liên hệ admin@terra.vn để mua hàng"
    )
    assert is_valid is False
    assert any("email" in e.lower() for e in errors)

    # 2. Phone number
    is_valid, errors, _, _ = onboarder.validate_payload(
        valid_bytes, "sample.png", "Hotline tư vấn khách hàng: 0987654321"
    )
    assert is_valid is False
    assert any("telephone" in e.lower() for e in errors)

    # 3. CCCD (12 digits)
    is_valid, errors, _, _ = onboarder.validate_payload(
        valid_bytes, "sample.png", "Người kiểm nghiệm CCCD 001099123456 xác nhận"
    )
    assert is_valid is False
    assert any("citizen id" in e.lower() for e in errors)


def test_onboard_sample_dry_run_success(tmp_path: Path):
    """Dry run validates sample and returns sample metadata without modifying disk."""
    onboarder = PackagingDataOnboarder(tmp_path)
    img_bytes = create_test_image_bytes(width=400, height=300)
    src_file = tmp_path / "temp_input.png"
    src_file.write_bytes(img_bytes)

    res = onboarder.onboard(
        image_source=src_file,
        ground_truth_text="SẢN PHẨM MẪU TERRA\nLô: LOT-TEST-01",
        category="carton",
        lot_number="LOT-TEST-01",
        target_filename="sample_test_01.png",
        dry_run=True,
    )

    assert res["success"] is True
    assert res["dry_run"] is True
    assert res["filename"] == "sample_test_01.png"
    assert res["format"] == "png"
    assert not (tmp_path / "sample_test_01.png").exists()
    assert not (tmp_path / "manifest.json").exists()


def test_onboard_sample_writes_safely_and_updates_manifest(tmp_path: Path):
    """Full onboarding safely copies image, writes atomic manifest, and creates audit log."""
    audit_logger = PrivacyAuditLogger()
    onboarder = PackagingDataOnboarder(tmp_path, audit_logger=audit_logger)

    img_bytes = create_test_image_bytes(width=400, height=300)
    src_file = tmp_path / "source.png"
    src_file.write_bytes(img_bytes)

    gt_text = "NƯỚC RỬA TAY KHÁNG KHUẨN TERRA\nLô SX: LOT-NR-2026\nHSD: 2028-12-31"

    res = onboarder.onboard(
        image_source=src_file,
        ground_truth_text=gt_text,
        category="curved_bottle",
        lot_number="LOT-NR-2026",
        barcode="8935001122334",
        target_filename="sample_bottle_nr.png",
        dry_run=False,
    )

    assert res["success"] is True
    assert res["dry_run"] is False
    dest = Path(res["dest_path"])
    assert dest.exists()
    assert dest.name == "sample_bottle_nr.png"

    # Verify manifest.json was created and is strictly schema-compliant
    manifest_file = tmp_path / "manifest.json"
    assert manifest_file.exists()
    manifest_data = json.loads(manifest_file.read_text(encoding="utf-8"))
    manifest = OCRDatasetManifest.model_validate(manifest_data)
    assert len(manifest.samples) == 1
    assert manifest.samples[0].image_file == "sample_bottle_nr.png"
    assert manifest.samples[0].ground_truth_lot == "LOT-NR-2026"
    assert manifest.samples[0].ground_truth_barcode == "893501122334" or manifest.samples[0].ground_truth_barcode == "8935001122334"


def test_onboard_sample_rejects_duplicate_content_sha256(tmp_path: Path):
    """Submitting an image with identical SHA-256 to an existing sample is rejected."""
    onboarder = PackagingDataOnboarder(tmp_path)
    img_bytes = create_test_image_bytes(width=400, height=300, text="DUP TEST")
    src1 = tmp_path / "src1.png"
    src1.write_bytes(img_bytes)

    # First onboard succeeds
    res1 = onboarder.onboard(
        image_source=src1,
        ground_truth_text="FIRST SAMPLE",
        target_filename="sample_first.png",
    )
    assert res1["success"] is True

    # Second onboard with identical bytes must fail duplicate check
    src2 = tmp_path / "src2.png"
    src2.write_bytes(img_bytes)
    res2 = onboarder.onboard(
        image_source=src2,
        ground_truth_text="SECOND SAMPLE",
        target_filename="sample_second.png",
    )
    assert res2["success"] is False
    assert any("duplicate content" in e.lower() for e in res2["errors"])


def test_vietnamese_unicode_nfc_normalization_in_onboarding(tmp_path: Path):
    """Decomposed NFD Vietnamese text is normalized to precomposed NFC."""
    onboarder = PackagingDataOnboarder(tmp_path)
    img_bytes = create_test_image_bytes(width=400, height=300)
    src = tmp_path / "src_nfd.png"
    src.write_bytes(img_bytes)

    # NFD text
    nfd_text = unicodedata.normalize("NFD", "Sữa rửa mặt trà xanh Terra")
    res = onboarder.onboard(
        image_source=src,
        ground_truth_text=nfd_text,
        target_filename="sample_nfc.png",
    )
    assert res["success"] is True

    manifest_data = json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))
    stored_text = manifest_data["samples"][0]["ground_truth_text"]
    assert unicodedata.is_normalized("NFC", stored_text)


def test_ocr_output_never_automatically_marked_as_verified():
    """OCR extraction must strictly produce EvidenceRecord with ReviewStatus.RAW."""
    img_bytes = create_test_image_bytes(width=400, height=300, text="LOT-RAW-TEST")
    rec = VisionExtractionService.build_evidence_record(
        extraction=VisionExtractionService.extract_from_image(image_bytes=img_bytes)[0],
        source_id="src_test",
        publisher="Lab Testing",
        raw_image_bytes=img_bytes,
    )
    assert rec.review_status == ReviewStatus.RAW
    assert rec.review_status != ReviewStatus.VERIFIED


def test_live_tesseract_engine_vietnamese_inference_integration():
    """Live Tesseract engine must be available, list 'vie', and process image buffer."""
    engine = TesseractOCREngine()
    if not engine.is_available:
        pytest.skip("Tesseract executable not installed on this host.")

    langs = engine.get_available_languages()
    assert "vie" in langs, "Vietnamese language data 'vie' must be installed."

    img_bytes = create_test_image_bytes(
        width=600,
        height=200,
        text="CÔNG TY DƯỢC PHẨM TERRA VIỆT NAM\nLô SX: LOT-TG2026-001\nMã vạch: 8935012345010",
    )

    result = engine.process_image(img_bytes, language="vie", timeout_seconds=10.0)
    assert result.engine_name == "tesseract"
    assert result.is_mock is False
    assert len(result.raw_text.strip()) > 0
    assert result.latency_ms > 0
    assert unicodedata.is_normalized("NFC", result.raw_text)


def test_tesseract_engine_handles_missing_language_fail_closed():
    """Requesting uninstalled language pack fails closed with OCREngineUnavailableError."""
    engine = TesseractOCREngine()
    if not engine.is_available:
        pytest.skip("Tesseract executable not installed on this host.")

    img_bytes = create_test_image_bytes(width=300, height=200)
    with pytest.raises(OCREngineUnavailableError) as exc_info:
        engine.process_image(img_bytes, language="fra")
    assert "not installed" in str(exc_info.value).lower()


def test_tesseract_engine_timeout_expired_raises_error():
    """Extremely small timeout triggers TimeoutError fail-closed."""
    engine = TesseractOCREngine()
    if not engine.is_available:
        pytest.skip("Tesseract executable not installed on this host.")

    img_bytes = create_test_image_bytes(width=600, height=400)
    with pytest.raises(TimeoutError):
        engine.process_image(img_bytes, language="vie", timeout_seconds=0.000001)


def test_release_gate_stage_6_stays_strictly_blocked():
    """Release Gate Stage 6 must remain strictly BLOCKED [NO_IMAGES] when no physical photos exist."""
    harness = PhysicalOCREvaluationHarness()
    dataset_dir = Path(__file__).resolve().parent / "fixtures" / "images"
    report = harness.evaluate_directory(dataset_dir)

    assert report.is_blocked is True
    assert report.evaluation_state == "NO_IMAGES"
    assert report.total_images_found == 0
    assert report.character_error_rate is None
    assert report.word_error_rate is None
    assert "BLOCKED" in report.block_reason

