"""Tests for Vision OCR Extractor Prompt and Official JSON Schema."""

import json
from pathlib import Path
import pytest
from pydantic import ValidationError

from packages.schemas.extraction import (
    EvidenceSpan,
    ExtractedFieldsContainer,
    ExtractionField,
    ExtractionLanguage,
    FieldConfidence,
    OCRExtractionResult,
)

BASE_DIR = Path(__file__).resolve().parent.parent.parent
PROMPT_PATH = BASE_DIR / "services" / "vision" / "prompts" / "ocr_extractor.v1.txt"
FIXTURES_PATH = BASE_DIR / "tests" / "fixtures" / "evidence_cases.jsonl"


def test_ocr_extractor_prompt_file_contents():
    """Verify OCR extractor prompt contains all required preservation, ambiguity, and confidence rules."""
    assert PROMPT_PATH.exists(), f"Prompt file missing at {PROMPT_PATH}"
    prompt_text = PROMPT_PATH.read_text(encoding="utf-8")

    # Core sections
    assert "OBJECTIVE" in prompt_text
    assert "UNTRUSTED INPUT" in prompt_text
    assert "PRESERVATION RULES" in prompt_text
    assert "AMBIGUOUS CHARACTERS" in prompt_text
    assert "DATES AND NUMBERS" in prompt_text
    assert "EVIDENCE PROVENANCE" in prompt_text
    assert "CONFIDENCE" in prompt_text
    assert "OUTPUT" in prompt_text

    # Preservation directives
    assert "Preserve raw OCR text exactly as supplied" in prompt_text
    assert "Do not silently correct ambiguous characters" in prompt_text
    assert "Keep raw_value separate from normalized_value" in prompt_text
    assert "Never claim a barcode was successfully decoded" in prompt_text
    assert "Never invent missing brand names" in prompt_text

    # Specific character confusions
    assert "0/O, 1/I/l, 2/Z, 5/S, 6/G, and 8/B" in prompt_text

    # Qualitative ordinal confidence
    assert "high, medium, low, or unknown" in prompt_text


def test_ocr_extraction_valid_schema():
    """Verify OCRExtractionResult validates a complete label extraction payload."""
    payload = {
        "schema_version": "1.0",
        "language": "en",
        "raw_ocr_text": "TERRA BABY SHAMPOO\nLOT: VN-2026-B89\nEXP: 2028/01/14",
        "extracted_fields": {
            "brand": {
                "raw_value": "TERRA",
                "normalized_value": "Terra",
                "confidence": "high",
                "ambiguities": [],
                "evidence_spans": [{"start": 0, "end": 5}],
            },
            "product_name": {
                "raw_value": "TERRA BABY SHAMPOO",
                "normalized_value": "Terra Baby Shampoo",
                "confidence": "high",
                "ambiguities": [],
                "evidence_spans": [{"start": 0, "end": 18}],
            },
            "lot_or_barcode": {
                "raw_value": "VN-2026-B89",
                "normalized_value": "VN-2026-B89",
                "confidence": "high",
                "ambiguities": [],
                "evidence_spans": [{"start": 24, "end": 35}],
            },
            "expiration_date": {
                "raw_value": "2028/01/14",
                "normalized_value": "2028-01-14",
                "confidence": "high",
                "ambiguities": [],
                "evidence_spans": [{"start": 41, "end": 51}],
            },
        },
        "warnings": [],
        "needs_human_review": False,
    }
    result = OCRExtractionResult.model_validate(payload)
    assert result.schema_version == "1.0"
    assert result.language == ExtractionLanguage.EN
    assert result.extracted_fields.brand.normalized_value == "Terra"
    assert result.extracted_fields.lot_or_barcode.normalized_value == "VN-2026-B89"
    assert result.needs_human_review is False


def test_ocr_extraction_forbids_extra_properties():
    """Verify OCRExtractionResult forbids extra keys on root and nested definitions."""
    invalid_root = {
        "schema_version": "1.0",
        "language": "en",
        "raw_ocr_text": "sample text",
        "extracted_fields": {},
        "warnings": [],
        "needs_human_review": False,
        "hallucinated_model_version": "v1.2",  # Illegal extra key
    }
    with pytest.raises(ValidationError):
        OCRExtractionResult.model_validate(invalid_root)

    invalid_field = {
        "schema_version": "1.0",
        "language": "en",
        "raw_ocr_text": "sample text",
        "extracted_fields": {
            "brand": {
                "raw_value": "Brand",
                "normalized_value": "Brand",
                "confidence": "high",
                "ambiguities": [],
                "evidence_spans": [],
                "illegal_score": 0.95,  # Illegal extra key in field
            }
        },
        "warnings": [],
        "needs_human_review": False,
    }
    with pytest.raises(ValidationError):
        OCRExtractionResult.model_validate(invalid_field)


def test_ocr_schema_version_fixed_at_1_0():
    """Verify schema_version must be exactly '1.0'."""
    invalid_version = {
        "schema_version": "2.0",  # Must be const "1.0"
        "language": "en",
        "raw_ocr_text": "sample",
        "extracted_fields": {},
        "warnings": [],
        "needs_human_review": False,
    }
    with pytest.raises(ValidationError):
        OCRExtractionResult.model_validate(invalid_version)


def test_ambiguous_character_preservation():
    """Verify preserving character confusions (e.g. 0 vs O, 8 vs B) in ambiguities list."""
    # When OCR reads 'LOT: VN-2O26-B89' where 'O' might be '0'
    field = ExtractionField(
        raw_value="VN-2O26-B89",
        normalized_value=None,  # Do not choose a replacement merely because it looks plausible
        confidence=FieldConfidence.MEDIUM,
        ambiguities=["Char at index 4: 'O' (letter) vs '0' (digit)"],
        evidence_spans=[EvidenceSpan(start=5, end=16)],
    )
    assert field.normalized_value is None
    assert len(field.ambiguities) == 1
    assert "letter" in field.ambiguities[0]


def test_date_ambiguity_triggers_null_normalization():
    """Verify date ambiguity prevents assuming day/month order."""
    # '05/06/26' could be May 6, 2026 or June 5, 2026
    field = ExtractionField(
        raw_value="05/06/26",
        normalized_value=None,  # Do not assume date format when day/month order is ambiguous
        confidence=FieldConfidence.LOW,
        ambiguities=["Ambiguous date format: MM/DD/YY vs DD/MM/YY", "Two-digit year: 26"],
        evidence_spans=[EvidenceSpan(start=10, end=18)],
    )
    result = OCRExtractionResult(
        schema_version="1.0",
        language=ExtractionLanguage.EN,
        raw_ocr_text="EXP: 05/06/26",
        extracted_fields=ExtractedFieldsContainer(expiration_date=field),
        warnings=["Expiration date day/month order ambiguous."],
        needs_human_review=True,
    )
    assert result.extracted_fields.expiration_date.normalized_value is None
    assert result.needs_human_review is True
    assert len(result.warnings) == 1


def test_empty_or_malformed_input():
    """Verify empty/malformed OCR input returns a valid empty extraction with warnings."""
    result = OCRExtractionResult(
        schema_version="1.0",
        language=ExtractionLanguage.UNKNOWN,
        raw_ocr_text="",
        extracted_fields=ExtractedFieldsContainer(),
        warnings=["Empty raw OCR text supplied.", "No extractable fields identified."],
        needs_human_review=True,
    )
    assert result.schema_version == "1.0"
    assert result.language == ExtractionLanguage.UNKNOWN
    assert result.raw_ocr_text == ""
    assert result.needs_human_review is True
    assert len(result.warnings) == 2


def test_ocr_fixture_parsing():
    """Verify OCR extractor test fixture from evidence_cases.jsonl conforms to schema."""
    ocr_case = None
    with open(FIXTURES_PATH, "r", encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            item = json.loads(line)
            if item.get("case_id") == "ocr_label_extraction_08":
                ocr_case = item
                break

    assert ocr_case is not None
    expected = ocr_case["expected_extraction"]

    # Validate against OCRExtractionResult
    result = OCRExtractionResult.model_validate(expected)
    assert result.schema_version == "1.0"
    assert result.language == ExtractionLanguage.EN
    assert result.extracted_fields.brand.normalized_value == "Terra"
    assert result.extracted_fields.lot_or_barcode.normalized_value == "VN-2026-B89"
    assert result.extracted_fields.barcode.normalized_value == "8936012345678"
    assert result.needs_human_review is False
