"""Tests for Vision Extraction Service & Input Validation (Phase 5 Quality Gate).

Validates:
1. SafeImageValidator:
   - Header magic byte inspection for PNG, JPEG, WebP, BMP, TIFF.
   - Controlled rejection of corrupted, truncated, or zero-byte buffers.
   - Enforcement of 20MB safety ceiling.
   - Non-leaking exception messages (no sensitive paths).
2. VisionExtractionService:
   - Preservation of raw OCR text and character ambiguities (0 vs O, 1 vs I).
   - Vietnamese diacritics and Unicode NFC normalization.
   - Conservative null normalization when ambiguous.
   - Graceful fallback on empty or unreadable streams.
3. Downstream EvidenceRecord & PolicyGate Integration:
   - Cryptographic SHA-256 artifact hashing.
   - ReviewStatus lifecycle invariant: unreviewed raw extraction defaults to RAW.
   - Verification that raw OCR evidence is strictly BLOCKED by PolicyGateEngine from publication.
"""

import hashlib
from pathlib import Path
import tempfile
import pytest

from packages.schemas.answer import GroundedAnswer, GroundedCitation, MatchStatus, SynthesizedClaim
from packages.schemas.evidence import EvidenceRecord, ExtractionMethod, ReviewStatus
from packages.schemas.extraction import ExtractionLanguage, FieldConfidence
from packages.schemas.verification import IssueCode, VerifierDecision
from services.verifier.policy_gate import PolicyGateEngine
from services.vision.extraction import (
    BaseOCREngine,
    ImageValidationError,
    MockOCREngine,
    OCREngineResult,
    OCREngineUnavailableError,
    SafeImageValidator,
    TesseractOCREngine,
    VisionExtractionService,
    compute_field_accuracy,
)


def test_safe_image_validator_valid_headers():
    """Validator accepts valid raster headers for all supported image formats."""
    # PNG
    assert SafeImageValidator.validate_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 32) == "png"
    # JPEG
    assert SafeImageValidator.validate_bytes(b"\xFF\xD8\xFF\xE0" + b"\x00" * 32) == "jpeg"
    # BMP
    assert SafeImageValidator.validate_bytes(b"BM" + b"\x00" * 32) == "bmp"
    # WebP (RIFF....WEBP)
    assert SafeImageValidator.validate_bytes(b"RIFF\x00\x00\x00\x00WEBP" + b"\x00" * 16) == "webp"
    # TIFF
    assert SafeImageValidator.validate_bytes(b"II*\x00" + b"\x00" * 32) == "tiff"


def test_safe_image_validator_rejects_empty_and_corrupt():
    """Validator rejects empty, truncated, or invalid header payloads with controlled exceptions."""
    # Empty buffer
    with pytest.raises(ImageValidationError) as exc:
        SafeImageValidator.validate_bytes(b"")
    assert "empty" in str(exc.value).lower()

    # Truncated header
    with pytest.raises(ImageValidationError) as exc:
        SafeImageValidator.validate_bytes(b"BM")  # < 4 bytes
    assert "truncated" in str(exc.value).lower()

    # Corrupt / spoofed payload (HTML or ASCII text)
    with pytest.raises(ImageValidationError) as exc:
        SafeImageValidator.validate_bytes(b"<html><body>test</body></html>")
    assert "unsupported" in str(exc.value).lower() or "magic byte" in str(exc.value).lower()


def test_safe_image_validator_rejects_oversized_payload():
    """Validator enforces maximum 20MB file safety ceiling."""
    oversized = b"\x89PNG\r\n\x1a\n" + b"\x00" * (SafeImageValidator.MAX_IMAGE_SIZE_BYTES + 1)
    with pytest.raises(ImageValidationError) as exc:
        SafeImageValidator.validate_bytes(oversized)
    assert "exceeds safety ceiling" in str(exc.value).lower()


def test_safe_image_validator_sanitizes_missing_file_error():
    """File validator error does not leak absolute system directory paths."""
    with pytest.raises(ImageValidationError) as exc:
        SafeImageValidator.validate_file(Path("C:/sensitive/internal/path/sample.jpg"))
    err = str(exc.value)
    assert "sample.jpg" in err
    assert "sensitive/internal/path" not in err


def test_vision_extraction_from_raw_ocr_with_vietnamese_diacritics():
    """Extraction service parses Vietnamese product packaging label with diacritics."""
    raw_ocr = (
        "CÔNG TY DƯỢC PHẨM TERRA VIỆT NAM\n"
        "Tên sản phẩm: Nước súc miệng thảo dược\n"
        "Lô SX: LOT-VN2026-A1\n"
        "HSD: 2028-12-31\n"
        "Mã vạch: 8936012345678\n"
        "Thành phần: Nước tinh khiết, Tinh dầu bạc hà, Xylitol\n"
    )
    result = VisionExtractionService.extract_from_raw_ocr(raw_ocr, language=ExtractionLanguage.VI)

    assert result.schema_version == "1.0"
    assert result.language == ExtractionLanguage.VI
    assert "Nước súc miệng thảo dược" in result.raw_ocr_text
    assert result.extracted_fields.lot_or_barcode is not None
    assert result.extracted_fields.lot_or_barcode.normalized_value == "LOT-VN2026-A1"
    assert result.extracted_fields.barcode is not None
    assert result.extracted_fields.barcode.normalized_value == "8936012345678"
    assert result.extracted_fields.expiration_date is not None
    assert result.extracted_fields.expiration_date.normalized_value == "2028-12-31"
    assert result.needs_human_review is False


def test_vision_extraction_ambiguity_preservation():
    """Extraction service preserves ambiguous characters (e.g. 0 vs O) without guessing."""
    raw_ocr = (
        "TERRA HEALTHCARE\n"
        "LOT: VN-2O26-B89\n"  # 'O' letter among numbers
        "BARCODE: 8936012345678\n"
    )
    result = VisionExtractionService.extract_from_raw_ocr(raw_ocr)

    lot_field = result.extracted_fields.lot_or_barcode
    assert lot_field is not None
    assert lot_field.raw_value == "VN-2O26-B89"
    # Invariant: Ambiguity changes identity -> normalized_value must be None, not silently corrected
    assert lot_field.normalized_value is None
    assert lot_field.confidence == FieldConfidence.MEDIUM
    assert len(lot_field.ambiguities) > 0
    assert "ambiguity" in lot_field.ambiguities[0].lower()
    assert result.needs_human_review is True


def test_vision_extraction_empty_or_unreadable_fallback():
    """Empty or unreadable OCR text returns safe empty extraction with needs_human_review=True."""
    res_empty = VisionExtractionService.extract_from_raw_ocr("")
    assert res_empty.schema_version == "1.0"
    assert res_empty.needs_human_review is True
    assert len(res_empty.warnings) >= 1

    res_spaces = VisionExtractionService.extract_from_raw_ocr("   \n\t  ")
    assert res_spaces.needs_human_review is True


def test_build_evidence_record_downstream_integration():
    """Verified EvidenceRecord generation from OCR extraction and PolicyGate enforcement."""
    raw_ocr = (
        "TERRA BABY FOOD\n"
        "LOT: LOT-SAFE-100\n"
        "BARCODE: 8931234567890\n"
        "EXP: 2027-10-10\n"
    )
    extraction = VisionExtractionService.extract_from_raw_ocr(raw_ocr)
    dummy_image_bytes = b"\x89PNG\r\n\x1a\n" + b"\xAA" * 128

    evidence_rec = VisionExtractionService.build_evidence_record(
        extraction=extraction,
        source_id="vision_ocr_pipeline",
        publisher="Packaging Inspection Scanner",
        raw_image_bytes=dummy_image_bytes,
        entity_id="SKU-TERRA-01",
    )

    # Invariants
    assert evidence_rec.evidence_id.startswith("ev-ocr-")
    assert evidence_rec.extraction_method == ExtractionMethod.VLM_EXTRACTOR
    # Invariant: ReviewStatus must be RAW
    assert evidence_rec.review_status == ReviewStatus.RAW
    expected_hash = hashlib.sha256(dummy_image_bytes).hexdigest()
    assert evidence_rec.raw_artifact_hash == expected_hash
    assert evidence_rec.lot_or_barcode == "LOT-SAFE-100"

    # Integration with PolicyGate: Raw evidence CANNOT back published answers (Finding F-02)
    candidate_answer = GroundedAnswer(
        schema_version="1.0",
        answer_id="ans-ocr-test",
        summary="Sản phẩm an toàn theo nhãn bao bì.",
        claims=[
            SynthesizedClaim(
                claim_id="C1",
                text="Sản phẩm kiểm tra nhãn an toàn.",
                evidence_ids=[evidence_rec.evidence_id],
            )
        ],
        citations=[
            GroundedCitation(
                evidence_id=evidence_rec.evidence_id,
                source_id="vision_ocr_pipeline",
                publisher="Packaging Inspection Scanner",
                excerpt="TERRA BABY FOOD LOT: LOT-SAFE-100",
            )
        ],
        match_status=MatchStatus.POSSIBLE_MATCH,
        confidence_score=0.90,
        abstention=False,
    )

    gate = PolicyGateEngine()
    verdict = gate.evaluate(
        candidate_answer=candidate_answer,
        evidence_registry=[evidence_rec],
    )
    # Must be BLOCKED because review_status is RAW
    assert verdict.decision == VerifierDecision.BLOCK
    assert any(i.issue_code == IssueCode.SOURCE_INVALID for i in verdict.issues)

    # When reviewed by auditor, the exact lot match is permitted
    reviewed_rec = evidence_rec.model_copy(update={"review_status": ReviewStatus.REVIEWED})
    verdict_reviewed = gate.evaluate(
        candidate_answer=candidate_answer,
        evidence_registry=[reviewed_rec],
        user_query_context={"user_lot": "LOT-SAFE-100"},
    )
    # Source is valid once reviewed
    assert not any(i.issue_code == IssueCode.SOURCE_INVALID for i in verdict_reviewed.issues)


def test_mock_ocr_engine_execution_and_canned_responses():
    """MockOCREngine executes deterministically and supports hash-keyed canned responses."""
    image_bytes = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
    img_hash = hashlib.sha256(image_bytes).hexdigest()

    custom_text = "TERRA PHARMA\nLÔ SX: LOT-CUSTOM-01\nMÃ VẠCH: 8935000000001"
    engine = MockOCREngine(
        default_response="DEFAULT TEXT",
        canned_responses={img_hash: custom_text},
        simulate_latency_ms=5.0,
    )

    # 1. Image matching canned hash
    res = engine.process_image(image_bytes, language="vi")
    assert res.raw_text == custom_text
    assert res.is_mock is True
    assert res.engine_name == "mock_ocr"
    assert res.latency_ms >= 5.0
    assert len(res.tokens) == len(custom_text.split())

    # 2. Image not matching canned hash uses default_response
    other_img = b"\xFF\xD8\xFF\xE0" + b"\x00" * 32
    res_other = engine.process_image(other_img)
    assert res_other.raw_text == "DEFAULT TEXT"

    # 3. Invalid image bytes rejected by pre-flight validation
    with pytest.raises(ImageValidationError):
        engine.process_image(b"not_an_image")


def test_tesseract_ocr_engine_detection_and_fallback():
    """TesseractOCREngine detects availability and raises OCREngineUnavailableError when missing."""
    engine = TesseractOCREngine(tesseract_cmd="__nonexistent_ocr_binary__")
    assert engine.is_available is False

    valid_jpeg = b"\xFF\xD8\xFF\xE0" + b"\x00" * 32
    with pytest.raises(OCREngineUnavailableError) as exc:
        engine.process_image(valid_jpeg)
    assert "__nonexistent_ocr_binary__" in str(exc.value)
    assert "not installed" in str(exc.value).lower() or "not in path" in str(exc.value).lower()


def test_vision_extraction_from_image_end_to_end():
    """VisionExtractionService.extract_from_image coordinates validation, engine, and schema parsing."""
    valid_png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
    canned_label = (
        "TERRA ORGANICS\n"
        "Tên sản phẩm: Trà gừng thảo mộc\n"
        "Lô SX: LOT-GNG2026-01\n"
        "HSD: 2028-05-20\n"
        "Mã vạch: 8936011112222\n"
    )
    mock_engine = MockOCREngine(default_response=canned_label)

    extraction, engine_res = VisionExtractionService.extract_from_image(
        image_bytes=valid_png,
        engine=mock_engine,
        language=ExtractionLanguage.VI,
    )

    # Invariants
    assert engine_res.raw_text == canned_label
    assert extraction.schema_version == "1.0"
    assert extraction.extracted_fields.lot_or_barcode is not None
    assert extraction.extracted_fields.lot_or_barcode.normalized_value == "LOT-GNG2026-01"
    assert extraction.extracted_fields.barcode is not None
    assert extraction.extracted_fields.barcode.normalized_value == "8936011112222"
    assert extraction.extracted_fields.expiration_date is not None
    assert extraction.extracted_fields.expiration_date.normalized_value == "2028-05-20"
    assert extraction.needs_human_review is False

    # Invalid image fails fast before engine execution
    with pytest.raises(ImageValidationError):
        VisionExtractionService.extract_from_image(b"corrupted_bytes", engine=mock_engine)


def test_compute_field_accuracy_exact_match():
    """compute_field_accuracy calculates exact-match score per critical field."""
    ground_truth = {
        "lot_or_barcode": "LOT-2026-A1",
        "barcode": "8935012345010",
        "expiration_date": "2028-01-14",
        "brand": "Terra Pharma",
    }

    # Perfect match
    extracted_perfect = {
        "lot_or_barcode": {"normalized_value": "LOT-2026-A1", "raw_value": "LOT-2026-A1"},
        "barcode": {"normalized_value": "8935012345010", "raw_value": "8935012345010"},
        "expiration_date": {"normalized_value": "2028-01-14", "raw_value": "2028-01-14"},
        "brand": {"normalized_value": "Terra Pharma", "raw_value": "Terra Pharma"},
    }
    scores_perfect = compute_field_accuracy(ground_truth, extracted_perfect)
    assert scores_perfect["lot_or_barcode_match"] == 1.0
    assert scores_perfect["barcode_match"] == 1.0
    assert scores_perfect["expiration_date_match"] == 1.0
    assert scores_perfect["brand_match"] == 1.0

    # Partial mismatch
    extracted_partial = {
        "lot_or_barcode": {"normalized_value": "LOT-2026-A2", "raw_value": "LOT-2026-A2"},  # mismatch
        "barcode": {"normalized_value": "8935012345010", "raw_value": "8935012345010"},      # match
        # expiration_date missing
        "brand": {"normalized_value": "Terra Pharma", "raw_value": "Terra Pharma"},          # match
    }
    scores_partial = compute_field_accuracy(ground_truth, extracted_partial)
    assert scores_partial["lot_or_barcode_match"] == 0.0
    assert scores_partial["barcode_match"] == 1.0
    assert scores_partial["expiration_date_match"] == 0.0
    assert scores_partial["brand_match"] == 1.0


def test_vision_extraction_ambiguity_1_vs_i():
    """Extraction service identifies letter 'I' vs digit '1' ambiguity in lot identifier."""
    raw_ocr = (
        "TERRA CALCIUM D3\n"
        "Lô SX: LOT-MED1I98\n"
        "HSD: 2027-12-31\n"
        "Mã vạch: 8937009876066\n"
    )
    result = VisionExtractionService.extract_from_raw_ocr(raw_ocr)

    lot_field = result.extracted_fields.lot_or_barcode
    assert lot_field is not None
    assert lot_field.raw_value == "LOT-MED1I98"
    assert lot_field.normalized_value is None
    assert lot_field.confidence == FieldConfidence.MEDIUM
    assert any("ambiguity" in a.lower() and "'I'" in a for a in lot_field.ambiguities)
    assert result.needs_human_review is True


def test_tesseract_ocr_engine_language_listing_and_env():
    """TesseractOCREngine queries installed language packs and respects environment variables."""
    engine = TesseractOCREngine(tesseract_cmd="__nonexistent_ocr__")
    assert engine.is_available is False
    assert engine.get_available_languages() == []


def test_sanitize_error_message_scrubs_secrets():
    """sanitize_error_message scrubs passwords from PostgreSQL exception strings."""
    from services.retrieval.repository_contract import sanitize_error_message

    dirty = "OperationalError: connection to 'postgresql://admin:MySecretPassword123@127.0.0.1:2402/prod_db' failed."
    clean = sanitize_error_message(dirty)
    assert "MySecretPassword123" not in clean
    assert "postgresql://admin:***@127.0.0.1:2402/prod_db" in clean



