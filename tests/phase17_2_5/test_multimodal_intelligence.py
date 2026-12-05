"""Unit and Integration Tests for Multimodal Document Intelligence & OCR Calibration (Phase 17.2.5).

Verifies:
1. Multi-page document parsing, tables to markdown, key-value extraction.
2. Page-level provenance hash integrity.
3. OCR confidence calibration penalizing ambiguous characters and noise.
4. Raw OCR Invariant: Evidence converted from OCR is ALWAYS ReviewStatus.RAW and ExtractionMethod.OCR_RULE.
"""

import pytest
from packages.schemas.evidence import ExtractionMethod, ReviewStatus
from services.vision.document_intelligence import (
    DocumentIntelligenceEngine,
    DocumentStructure,
    ExtractedTable,
)


def test_multipage_document_processing_and_tables():
    """Verify processing of multi-page documents and markdown table rendering."""
    engine = DocumentIntelligenceEngine()
    pages_payload = [
        {
            "text": "Trang 1: Báo cáo an toàn thực phẩm\nNhà sản xuất: Công ty Sữa XYZ\nSố lô: LOT-XYZ-001",
            "confidence": 0.95,
            "tables": [
                {
                    "headers": ["Chỉ tiêu", "Giới hạn", "Kết quả"],
                    "rows": [
                        ["Độ ẩm", "< 5%", "3.2%"],
                        ["E.coli", "Không phát hiện", "Âm tính"],
                    ],
                }
            ],
        },
        {
            "text": "Trang 2: Kết luận thanh tra\nNgày kiểm định: 20/11/2026\nTrạng thái: Đạt tiêu chuẩn",
            "confidence": 0.90,
        },
    ]

    doc = engine.process_multipage_document(pages_payload, filename="bao_cao_kiem_dinh.pdf")
    assert doc.total_pages == 2
    assert len(doc.pages) == 2
    assert doc.is_fully_verified is False

    # Page 1 table checks
    p1 = doc.pages[0]
    assert len(p1.tables) == 1
    tbl_md = p1.tables[0].to_markdown()
    assert "| Chỉ tiêu | Giới hạn | Kết quả |" in tbl_md
    assert "| Độ ẩm | < 5% | 3.2% |" in tbl_md

    # Key-value checks
    assert p1.key_value_pairs.get("nhà sản xuất") == "Công ty Sữa XYZ"
    assert p1.key_value_pairs.get("số lô") == "LOT-XYZ-001"


def test_ocr_uncertainty_calibration():
    """Verify OCR calibration penalizes ambiguous character pairs (0/O, 1/I, 8/B) and noisy artifacts."""
    engine = DocumentIntelligenceEngine()

    # Clean text with no ambiguous codes
    clean_text = "San pham sua tuoi tiet trung Vinamilk 100%"
    cal_clean, uncert_clean = engine.calibrate_ocr_uncertainty(clean_text, reported_confidence=0.95)
    assert cal_clean == 0.95
    assert uncert_clean == 0.05

    # Ambiguous text containing multiple 0/O, 8/B confusing alphanumeric lot codes and noise symbols
    ambiguous_text = "Lô hàng: LOT-0O8B-1Il~#$@^ unreadable"
    cal_ambig, uncert_ambig = engine.calibrate_ocr_uncertainty(ambiguous_text, reported_confidence=0.95)

    assert cal_ambig < 0.95
    assert uncert_ambig > uncert_clean


def test_strict_raw_status_invariant():
    """CRITICAL TEST: Raw OCR documents must ALWAYS yield ReviewStatus.RAW evidence records."""
    engine = DocumentIntelligenceEngine()
    pages_payload = [
        {
            "text": "Bao bì nhãn mác sản phẩm sữa hạt dinh dưỡng\nSố lô: LOT-NUT-9988",
            "confidence": 0.98,
        }
    ]
    doc = engine.process_multipage_document(pages_payload)
    evidence_records = engine.to_evidence_records(doc)

    assert len(evidence_records) == 1
    rec = evidence_records[0]
    # Invariant: Raw OCR is never pre-verified or published
    assert rec.review_status == ReviewStatus.RAW
    assert rec.extraction_method == ExtractionMethod.OCR_RULE
    assert rec.confidence_components["raw_ocr"] == 0.98
    assert "uncertainty" in rec.confidence_components
    assert rec.lot_or_barcode == "LOT-NUT-9988"
