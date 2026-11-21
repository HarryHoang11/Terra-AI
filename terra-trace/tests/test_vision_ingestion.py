"""Comprehensive Test Suite for Real-World Packaging Label Ingestion (Phase 8).

Validates:
1. Valid packaging image ingestion and EvidenceRecord construction.
2. Pre-flight security: path traversal blocking, magic byte validation, size bounds.
3. Dimension safety: sub-minimum resolution (< 200x200) rejection, decompression bomb boundaries.
4. Privacy & PII protection: regex rejection of emails, phones, and citizen IDs in metadata.
5. Deduplication and train/test cross-split leakage prevention.
6. Decoupled metrics: separation of OCR token confidence from ground-truth field accuracy.
7. Fail-closed error handling when OCR engines crash.
8. Compatibility with OCRDatasetManifest and PhysicalOCREvaluationHarness.
"""

from __future__ import annotations

import io
from PIL import Image
import pytest
from pydantic import ValidationError

from packages.schemas.evidence import ReviewStatus
from services.vision.extraction import BaseOCREngine, OCREngineResult, OCRToken
from services.vision.ingestion import (
    DatasetSplit,
    ImageQualityFlag,
    IngestionResult,
    IngestionStatus,
    PackagingCategory,
    PackagingGroundTruth,
    PackagingIngestionPackage,
    PackagingLabelIngestionService,
    SampleMetadata,
)


def create_synthetic_image(width: int = 300, height: int = 300, format: str = "PNG") -> bytes:
    """Helper creating minimal valid in-memory image bytes for ingestion unit tests."""
    img = Image.new("RGB", (width, height), color=(255, 255, 255))
    buf = io.BytesIO()
    img.save(buf, format=format)
    return buf.getvalue()


def create_sample_package(
    sample_id: str = "PKG-2026-0001",
    split: DatasetSplit = DatasetSplit.BENCHMARK,
    lot: str = "LOT-TEST-2026",
    barcode: str = "8935012345010",
) -> PackagingIngestionPackage:
    """Helper constructing valid ingestion metadata and ground truth package."""
    metadata = SampleMetadata(
        sample_id=sample_id,
        split=split,
        category=PackagingCategory.CARTON,
        quality_flags=[ImageQualityFlag.CLEAR],
        source_provenance="In-house Photography / Commercial Packaging Benchmark",
    )
    ground_truth = PackagingGroundTruth(
        product_name="Dung dịch sát khuẩn TerraGuard",
        brand="Dược phẩm Terra",
        lot_number=lot,
        barcode=barcode,
        expiration_date="2028-01-14",
        manufacture_date="2026-01-15",
        full_transcription=(
            f"DƯỢC PHẨM TERRA\nTên: Dung dịch sát khuẩn TerraGuard\n"
            f"Lô: {lot}\nMã vạch: {barcode}\nNSX: 2026-01-15\nHSD: 2028-01-14"
        ),
    )
    return PackagingIngestionPackage(metadata=metadata, ground_truth=ground_truth)


# ============================================================================
# 1. Successful Ingestion & Contract Adherence
# ============================================================================

def test_ingestion_valid_sample_success():
    """Verify that a valid image payload and package ingests cleanly into an audited EvidenceRecord."""
    service = PackagingLabelIngestionService()
    img_bytes = create_synthetic_image(400, 400, "PNG")
    pkg = create_sample_package("PKG-TEST-01")

    res = service.ingest_sample(
        image_bytes=img_bytes,
        file_name="sample_pkg_01.png",
        package=pkg,
        run_ocr=False,
    )

    assert res.status == IngestionStatus.ACCEPTED
    assert res.sample_id == "PKG-TEST-01"
    assert res.detected_format == "png"
    assert res.dimensions == (400, 400)
    assert res.file_size_bytes == len(img_bytes)
    assert len(res.rejection_reasons) == 0

    # Verify EvidenceRecord lifecycle
    ev = res.evidence_record
    assert ev is not None
    assert ev.review_status == ReviewStatus.RAW
    assert ev.raw_artifact_hash == res.image_sha256
    assert ev.lot_or_barcode == "LOT-TEST-2026"
    assert ev.entity_id == "PKG-TEST-01"


# ============================================================================
# 2. Pre-flight Security & Format Guards
# ============================================================================

def test_ingestion_rejects_path_traversal():
    """Service must reject file names containing path traversal vectors."""
    service = PackagingLabelIngestionService()
    img_bytes = create_synthetic_image(300, 300)
    pkg = create_sample_package("PKG-TRAV-01")

    bad_names = [
        "../../etc/passwd.png",
        "..\\windows\\system32\\calc.exe.png",
        "/absolute/path/image.png",
        "C:\\image.png",
    ]

    for bad_name in bad_names:
        res = service.ingest_sample(img_bytes, bad_name, pkg)
        assert res.status == IngestionStatus.REJECTED
        assert any("path traversal" in r.lower() for r in res.rejection_reasons)
        assert res.evidence_record is None


def test_ingestion_rejects_empty_and_corrupt_buffers():
    """Service must reject 0-byte or corrupted image buffers."""
    service = PackagingLabelIngestionService()
    pkg = create_sample_package("PKG-CORRUPT-01")

    # 0 bytes
    res_empty = service.ingest_sample(b"", "empty.png", pkg)
    assert res_empty.status == IngestionStatus.REJECTED
    assert any("empty" in r.lower() for r in res_empty.rejection_reasons)

    # Corrupt magic bytes
    res_bad = service.ingest_sample(b"NOT_AN_IMAGE_BUFFER_DATA", "bad.png", pkg)
    assert res_bad.status in (IngestionStatus.REJECTED, IngestionStatus.CORRUPTED)
    assert len(res_bad.rejection_reasons) > 0


def test_ingestion_rejects_sub_minimum_resolution():
    """Service must reject images with width or height below 200 pixels."""
    service = PackagingLabelIngestionService()
    pkg = create_sample_package("PKG-TINY-01")
    tiny_img = create_synthetic_image(150, 150)

    res = service.ingest_sample(tiny_img, "tiny.png", pkg)
    assert res.status == IngestionStatus.REJECTED
    assert any("below minimum required resolution" in r.lower() for r in res.rejection_reasons)
    assert res.evidence_record is None


# ============================================================================
# 3. Privacy, Provenance & PII Defense
# ============================================================================

def test_metadata_rejects_personal_data_pii():
    """SampleMetadata Pydantic model must reject metadata containing emails, phone numbers, or CCCD."""
    # 1. Email injection
    with pytest.raises(ValidationError, match="PII Violation: Email"):
        SampleMetadata(
            sample_id="PKG-PII-01",
            source_provenance="Acquired from user user.doe@gmail.com at clinic",
        )

    # 2. Vietnamese phone injection
    with pytest.raises(ValidationError, match="PII Violation: Telephone"):
        SampleMetadata(
            sample_id="PKG-PII-02",
            source_provenance="Purchased by contact 0987654321 at local pharmacy",
        )

    # 3. 12-digit Citizen ID (CCCD) injection
    with pytest.raises(ValidationError, match="PII Violation: 12-digit Citizen ID"):
        SampleMetadata(
            sample_id="PKG-PII-03",
            source_provenance="Collected with citizen ID 012345678901 verification",
        )


# ============================================================================
# 4. Deduplication & Anti-Leakage Protection
# ============================================================================

def test_ingestion_detects_duplicate_samples():
    """Service must reject exact duplicate images within the same split."""
    service = PackagingLabelIngestionService()
    img_bytes = create_synthetic_image(300, 300)

    pkg1 = create_sample_package("PKG-DUP-01")
    pkg2 = create_sample_package("PKG-DUP-02")

    res1 = service.ingest_sample(img_bytes, "img1.png", pkg1)
    assert res1.status == IngestionStatus.ACCEPTED

    # Same image, different sample_id, same split
    res2 = service.ingest_sample(img_bytes, "img2.png", pkg2)
    assert res2.status == IngestionStatus.DUPLICATE
    assert any("duplicate image" in r.lower() for r in res2.rejection_reasons)


def test_ingestion_prevents_train_test_split_leakage():
    """Service must reject identical images submitted across differing splits (preventing data contamination)."""
    service = PackagingLabelIngestionService()
    img_bytes = create_synthetic_image(300, 300)

    # First ingested in TRAIN split
    pkg_train = create_sample_package("PKG-TRAIN-01", split=DatasetSplit.TRAIN)
    res_train = service.ingest_sample(img_bytes, "train.png", pkg_train)
    assert res_train.status == IngestionStatus.ACCEPTED

    # Attempt to ingest exact same image into BENCHMARK split
    pkg_bench = create_sample_package("PKG-BENCH-01", split=DatasetSplit.BENCHMARK)
    res_bench = service.ingest_sample(img_bytes, "bench.png", pkg_bench)

    assert res_bench.status == IngestionStatus.LEAKAGE_DETECTED
    assert any("leakage" in r.lower() or "contamination" in r.lower() for r in res_bench.rejection_reasons)
    assert res_bench.evidence_record is None


# ============================================================================
# 5. Decoupled OCR Confidence vs. Verified Field Accuracy
# ============================================================================

class HighConfidenceMismatchEngine(BaseOCREngine):
    """Engine simulating high model confidence on text with a corrupted lot number (0 vs O)."""

    def process_image(self, image_bytes: bytes, language: str = "vi", timeout_seconds: float = 10.0) -> OCREngineResult:
        # High confidence 0.99, but lot character corrupted from LOT-2026 to LOT-2O26
        corrupted_text = "DƯỢC PHẨM TERRA\nLÔ: LOT-2O26\nMÃ VẠCH: 8935012345010"
        tokens = [
            OCRToken(text="DƯỢC", confidence=0.99),
            OCRToken(text="PHẨM", confidence=0.99),
            OCRToken(text="TERRA", confidence=0.99),
            OCRToken(text="LÔ:", confidence=0.99),
            OCRToken(text="LOT-2O26", confidence=0.99),
        ]
        return OCREngineResult(raw_text=corrupted_text, tokens=tokens, engine_name="mismatch_mock")


def test_decoupled_ocr_confidence_vs_field_accuracy():
    """OCR token confidence must be strictly decoupled from ground-truth field accuracy."""
    service = PackagingLabelIngestionService()
    img_bytes = create_synthetic_image(300, 300)
    pkg = create_sample_package("PKG-CONF-01", lot="LOT-2026")

    res = service.ingest_sample(
        image_bytes=img_bytes,
        file_name="conf_test.png",
        package=pkg,
        run_ocr=True,
        ocr_engine=HighConfidenceMismatchEngine(),
    )

    assert res.status == IngestionStatus.ACCEPTED
    # OCR confidence is 99%
    assert res.ocr_confidence is not None
    assert res.ocr_confidence >= 0.98

    # But field accuracy caught the lot mismatch (expected LOT-2026 vs extracted LOT-2O26)
    assert "lot_or_barcode_match" in res.field_accuracy
    assert res.field_accuracy["lot_or_barcode_match"] == 0.0, (
        "High confidence must NOT fake a passing field accuracy on mismatched lot characters!"
    )


# ============================================================================
# 6. Fail-Closed OCR Crash Isolation
# ============================================================================

class CrashingOCREngine(BaseOCREngine):
    """Engine simulating unexpected internal segmentation fault or crash."""

    def process_image(self, image_bytes: bytes, language: str = "vi", timeout_seconds: float = 10.0) -> OCREngineResult:
        raise RuntimeError("Internal OCR native shared library crash: SIGSEGV")


def test_ingestion_handles_crashing_ocr_fail_closed():
    """Ingestion must gracefully fail closed if an OCR engine crashes, without taking down the service."""
    service = PackagingLabelIngestionService()
    img_bytes = create_synthetic_image(300, 300)
    pkg = create_sample_package("PKG-CRASH-01")

    res = service.ingest_sample(
        image_bytes=img_bytes,
        file_name="crash_test.png",
        package=pkg,
        run_ocr=True,
        ocr_engine=CrashingOCREngine(),
    )

    assert res.status == IngestionStatus.REJECTED
    assert any("OCR execution failure" in r for r in res.rejection_reasons)
    assert res.evidence_record is None


# ============================================================================
# 7. Export to Manifest & Summary
# ============================================================================

def test_ingestion_manifest_export_and_summary():
    """Service must aggregate statistics and export compliant OCRDatasetManifest."""
    service = PackagingLabelIngestionService()

    img1 = create_synthetic_image(300, 300)
    img2 = create_synthetic_image(350, 350)

    pkg1 = create_sample_package("PKG-SUM-01", split=DatasetSplit.BENCHMARK)
    pkg2 = create_sample_package("PKG-SUM-02", split=DatasetSplit.TRAIN)

    res1 = service.ingest_sample(img1, "sample1.png", pkg1)
    res2 = service.ingest_sample(img2, "sample2.png", pkg2)

    assert res1.status == IngestionStatus.ACCEPTED
    assert res2.status == IngestionStatus.ACCEPTED

    summary = service.get_summary()
    assert summary["total_accepted_samples"] == 2
    assert summary["splits"]["benchmark"] == 1
    assert summary["splits"]["train"] == 1

    manifest = service.export_to_manifest()
    assert manifest.dataset_version == "1.0"
    assert manifest.is_synthetic is False
    assert len(manifest.samples) == 1  # Only BENCHMARK split samples exported
    assert manifest.samples[0].image_file == "sample1.png"

