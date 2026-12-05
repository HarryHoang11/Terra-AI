"""Multimodal Document Intelligence Engine & Calibrated OCR (Phase 17.2.5).

Provides:
1. Multi-page document representation (pages, bounding boxes, table structures).
2. Explicit page-level provenance tracking.
3. Calibrated OCR Uncertainty (detecting OCR ambiguity, character confusions like 0/O, 1/I).
4. Strict Invariant: Raw OCR output is ALWAYS treated as ReviewStatus.RAW and NEVER
   promoted directly to verified truth without independent verification.
"""

from __future__ import annotations

import hashlib
import logging
import re
import uuid
from typing import Any, Dict, List, Optional, Set, Tuple
from pydantic import BaseModel, ConfigDict, Field

from packages.schemas.evidence import EvidenceRecord, ExtractionMethod, ReviewStatus

logger = logging.getLogger(__name__)


class BoundingBox(BaseModel):
    """Normalized spatial coordinates for extracted document elements."""
    model_config = ConfigDict(extra="forbid")

    x0: float = Field(..., ge=0.0, le=1.0)
    y0: float = Field(..., ge=0.0, le=1.0)
    x1: float = Field(..., ge=0.0, le=1.0)
    y1: float = Field(..., ge=0.0, le=1.0)


class TableCell(BaseModel):
    """Individual cell within an extracted document table."""
    model_config = ConfigDict(extra="forbid")

    row_index: int = Field(..., ge=0)
    col_index: int = Field(..., ge=0)
    text: str = Field(...)
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    bbox: Optional[BoundingBox] = Field(default=None)


class ExtractedTable(BaseModel):
    """Structured tabular representation extracted from document pages."""
    model_config = ConfigDict(extra="forbid")

    table_id: str = Field(default_factory=lambda: f"tbl_{uuid.uuid4().hex[:8]}")
    page_number: int = Field(..., ge=1)
    headers: List[str] = Field(default_factory=list)
    rows: List[List[str]] = Field(default_factory=list)
    cells: List[TableCell] = Field(default_factory=list)
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)

    def to_markdown(self) -> str:
        """Render table to standard GitHub Flavored Markdown."""
        if not self.headers and not self.rows:
            return ""
        lines = []
        if self.headers:
            lines.append("| " + " | ".join(self.headers) + " |")
            lines.append("| " + " | ".join(["---"] * len(self.headers)) + " |")
        for row in self.rows:
            # Pad row if shorter than headers
            padded = row + [""] * max(0, len(self.headers) - len(row))
            lines.append("| " + " | ".join(padded[:len(self.headers)]) + " |")
        return "\n".join(lines)


class DocumentPage(BaseModel):
    """Individual page of a multi-page document with provenance and layout."""
    model_config = ConfigDict(extra="forbid")

    page_number: int = Field(..., ge=1)
    text: str = Field(...)
    raw_confidence: float = Field(..., ge=0.0, le=1.0)
    calibrated_confidence: float = Field(..., ge=0.0, le=1.0)
    uncertainty_score: float = Field(..., ge=0.0, le=1.0)
    tables: List[ExtractedTable] = Field(default_factory=list)
    key_value_pairs: Dict[str, str] = Field(default_factory=dict)
    provenance_hash: str = Field(...)


class DocumentStructure(BaseModel):
    """Complete multi-page document representation."""
    model_config = ConfigDict(extra="forbid")

    doc_id: str = Field(default_factory=lambda: f"doc_{uuid.uuid4().hex[:8]}")
    filename: Optional[str] = Field(default=None)
    total_pages: int = Field(..., ge=1)
    pages: List[DocumentPage] = Field(..., min_length=1)
    metadata: Dict[str, Any] = Field(default_factory=dict)
    is_fully_verified: bool = Field(default=False)


class DocumentIntelligenceEngine:
    """Multimodal document analysis engine with calibrated uncertainty."""

    AMBIGUOUS_CHAR_PAIRS = [
        (r"[0O]", "0/O confusion"),
        (r"[1Il|]", "1/I/l confusion"),
        (r"[8B]", "8/B confusion"),
        (r"[5S]", "5/S confusion"),
    ]

    def calibrate_ocr_uncertainty(self, text: str, reported_confidence: float) -> Tuple[float, float]:
        """Calibrate raw OCR confidence based on text length, character confusion, and noisiness.

        Returns:
            (calibrated_confidence, uncertainty_score)
        """
        if not text or not text.strip():
            return 0.0, 1.0

        penalty = 0.0

        # Check for ambiguous character occurrences in alphanumeric codes
        lot_or_codes = re.findall(r"\b[A-Z0-9_-]{4,}\b", text)
        for code in lot_or_codes:
            for pat, _ in self.AMBIGUOUS_CHAR_PAIRS:
                if re.search(pat, code):
                    penalty += 0.05

        # Check for unreadable artifact symbols
        noise_chars = len(re.findall(r"[^\w\s\.,;:/\-–—\(\)%\$]", text))
        if noise_chars > 0:
            penalty += min(0.25, noise_chars * 0.03)

        calibrated = max(0.0, min(1.0, reported_confidence - penalty))
        uncertainty = round(1.0 - calibrated, 4)
        return round(calibrated, 4), uncertainty

    def process_multipage_document(
        self,
        pages_payload: List[Dict[str, Any]],
        filename: Optional[str] = None,
    ) -> DocumentStructure:
        """Process multi-page document raw data into structured layout with calibrated metrics."""
        parsed_pages: List[DocumentPage] = []

        for p_idx, p_data in enumerate(pages_payload):
            page_num = p_idx + 1
            raw_text = str(p_data.get("text", "")).strip()
            raw_conf = float(p_data.get("confidence", 0.9))

            cal_conf, uncertainty = self.calibrate_ocr_uncertainty(raw_text, raw_conf)

            # Compute page content hash for provenance
            prov_hash = hashlib.sha256(f"page_{page_num}_{raw_text}".encode("utf-8")).hexdigest()

            # Process tables if present
            tables: List[ExtractedTable] = []
            for t_raw in p_data.get("tables", []):
                tbl = ExtractedTable(
                    page_number=page_num,
                    headers=t_raw.get("headers", []),
                    rows=t_raw.get("rows", []),
                    confidence=float(t_raw.get("confidence", cal_conf)),
                )
                tables.append(tbl)

            # Extract simple key-value pairs (e.g. "HSD: 12/2026", "Lô: LOT123")
            kv_pairs: Dict[str, str] = {}
            for line in raw_text.splitlines():
                if ":" in line:
                    k, v = line.split(":", 1)
                    if 2 <= len(k.strip()) <= 30 and len(v.strip()) > 0:
                        kv_pairs[k.strip().lower()] = v.strip()

            parsed_pages.append(
                DocumentPage(
                    page_number=page_num,
                    text=raw_text,
                    raw_confidence=raw_conf,
                    calibrated_confidence=cal_conf,
                    uncertainty_score=uncertainty,
                    tables=tables,
                    key_value_pairs=kv_pairs,
                    provenance_hash=prov_hash,
                )
            )

        return DocumentStructure(
            filename=filename,
            total_pages=len(parsed_pages),
            pages=parsed_pages,
            is_fully_verified=False,  # Raw OCR must never be pre-verified
        )

    def to_evidence_records(
        self,
        doc: DocumentStructure,
        publisher: str = "Multimodal OCR Ingestion",
    ) -> List[EvidenceRecord]:
        """Convert multi-page document into EvidenceRecord instances.
        
        INVARIANT:
        ReviewStatus is ALWAYS ReviewStatus.RAW and extraction_method is ExtractionMethod.OCR_RULE.
        """
        records: List[EvidenceRecord] = []

        for page in doc.pages:
            eid = f"ev_ocr_{doc.doc_id}_p{page.page_number}"
            lot_match = re.search(r"(?:lô|lot)[\s:#-]*([A-Za-z0-9_-]+)", page.text, re.IGNORECASE)
            extracted_lot = lot_match.group(1).strip() if lot_match else None

            rec = EvidenceRecord(
                evidence_id=eid,
                source_id="document_intelligence_ocr",
                publisher=publisher,
                entity_type="packaging_label",
                lot_or_barcode=extracted_lot,
                extracted_fields={
                    "page_number": page.page_number,
                    "total_pages": doc.total_pages,
                    "filename": doc.filename,
                    "excerpt": page.text[:300],
                    "key_values": page.key_value_pairs,
                    "table_count": len(page.tables),
                },
                confidence_components={
                    "raw_ocr": page.raw_confidence,
                    "calibrated": page.calibrated_confidence,
                    "uncertainty": page.uncertainty_score,
                },
                raw_artifact_hash=page.provenance_hash,
                extraction_method=ExtractionMethod.OCR_RULE,
                review_status=ReviewStatus.RAW,  # STRICT INVARIANT
            )
            records.append(rec)

        return records
