"""Extraction schema definitions for Terra AI (terra-trace).

Defines the conservative schema-conforming extraction contract for OCR output,
field-level provenance, character ambiguity preservation, and evidence spans.
Matches the official Terra AI OCR JSON Schema specification.
"""

from __future__ import annotations

from enum import Enum
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field


class ExtractionLanguage(str, Enum):
    """Supported OCR language tags."""
    VI = "vi"
    EN = "en"
    MIXED = "mixed"
    UNKNOWN = "unknown"


class FieldConfidence(str, Enum):
    """Qualitative ordinal confidence levels for extracted fields."""
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    UNKNOWN = "unknown"


class EvidenceSpan(BaseModel):
    """Character span offset inside raw_ocr_text for provenance tracing."""
    model_config = ConfigDict(extra="forbid")

    start: int = Field(..., ge=0, description="Start character offset (0-indexed).")
    end: int = Field(..., ge=0, description="End character offset (exclusive).")


class ExtractionField(BaseModel):
    """Schema for individual extracted label or packaging fields.
    
    Adheres to PRESERVATION RULES:
    - raw_value kept separate from normalized_value.
    - Competing candidates preserved in ambiguities when characters are confused (0/O, 1/I, etc.).
    - Traceable to one or more evidence_spans in raw_ocr_text.
    - Ordinal confidence (high, medium, low, unknown).
    """
    model_config = ConfigDict(extra="forbid")

    raw_value: Optional[str] = Field(
        ...,
        description="Exact raw OCR text snippet observed on label, or null if unobserved.",
    )
    normalized_value: Optional[str] = Field(
        ...,
        description="Conservative normalized value, or null if unresolved or ambiguous.",
    )
    confidence: FieldConfidence = Field(
        ...,
        description="Qualitative ordinal confidence (high, medium, low, unknown).",
    )
    ambiguities: List[str] = Field(
        default_factory=list,
        max_length=10,
        description="Competing interpretations or OCR character confusions (e.g. ['0', 'O']).",
    )
    evidence_spans: List[EvidenceSpan] = Field(
        default_factory=list,
        description="Exact character offsets in raw_ocr_text backing this field.",
    )


class ExtractedFieldsContainer(BaseModel):
    """Known label fields supported by Terra AI extraction schema.
    
    All properties are optional field definitions conforming to $defs/field.
    """
    model_config = ConfigDict(extra="forbid")

    brand: Optional[ExtractionField] = Field(default=None, description="Manufacturer or brand name.")
    product_name: Optional[ExtractionField] = Field(default=None, description="Official product title.")
    model_number: Optional[ExtractionField] = Field(default=None, description="Model, SKU, or catalog identifier.")
    barcode: Optional[ExtractionField] = Field(default=None, description="Decoded 1D/2D barcode value.")
    lot_or_barcode: Optional[ExtractionField] = Field(default=None, description="Batch, lot code, or combined identifier.")
    ingredients: Optional[ExtractionField] = Field(default=None, description="Ingredient list or formulation summary.")
    material: Optional[ExtractionField] = Field(default=None, description="Material or textile composition.")
    country_of_origin: Optional[ExtractionField] = Field(default=None, description="Country of manufacture or origin.")
    manufacture_date: Optional[ExtractionField] = Field(default=None, description="Production/manufacture date.")
    expiration_date: Optional[ExtractionField] = Field(default=None, description="Expiry date.")
    best_before_date: Optional[ExtractionField] = Field(default=None, description="Best-before or shelf-life date.")
    care_symbols: Optional[ExtractionField] = Field(default=None, description="Textile care instructions / symbols.")
    certification_marks: Optional[ExtractionField] = Field(default=None, description="Regulatory, organic, or safety marks.")


class OCRExtractionResult(BaseModel):
    """Complete output contract from the OCR and Schema Extraction component.
    
    Matches the official Terra AI JSON schema:
    - schema_version == "1.0"
    - language in ["vi", "en", "mixed", "unknown"]
    - raw_ocr_text preserved verbatim (up to 30,000 chars)
    - extracted_fields conforming to field defs
    - warnings array (max 30 items, each max 240 chars)
    - needs_human_review boolean
    - additionalProperties: false
    """
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["1.0"] = Field(
        ...,
        description="Schema contract version, fixed at '1.0'.",
    )
    language: ExtractionLanguage = Field(
        ...,
        description="Detected document language: 'vi', 'en', 'mixed', or 'unknown'.",
    )
    raw_ocr_text: str = Field(
        ...,
        max_length=30000,
        description="Raw OCR stream preserved exactly as supplied.",
    )
    extracted_fields: ExtractedFieldsContainer = Field(
        ...,
        description="Container of extracted label fields.",
    )
    warnings: List[str] = Field(
        ...,
        max_length=30,
        description="Diagnostic warnings regarding quality, ambiguity, or truncation (max 240 chars each).",
    )
    needs_human_review: bool = Field(
        ...,
        description="Flag set when low confidence, conflicting fields, or severe ambiguity is detected.",
    )


# Domain classification helpers for downstream analysis
class BarcodeFormat(str, Enum):
    """Recognized barcode formats for decoders."""
    EAN_13 = "EAN-13"
    EAN_8 = "EAN-8"
    UPC_A = "UPC-A"
    UPC_E = "UPC-E"
    QR_CODE = "QR_CODE"
    CODE_128 = "CODE_128"
    DATA_MATRIX = "DATA_MATRIX"
    UNKNOWN = "UNKNOWN"


class CareSymbolCategory(str, Enum):
    """Textile care symbol classifications (ISO 3758 / ASTM D5489)."""
    WASHING = "washing"
    BLEACHING = "bleaching"
    DRYING = "drying"
    IRONING = "ironing"
    PROFESSIONAL_CARE = "professional_care"
