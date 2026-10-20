"""Evidence schema definitions for Terra AI (terra-trace).

Standard data contracts for source ingestion, normalized evidence records,
provenance tracking, and verification ledgers.
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field


class ReviewStatus(str, Enum):
    """Review and publication lifecycle status for evidence."""
    RAW = "raw"
    NORMALIZED = "normalized"
    REVIEWED = "reviewed"
    PUBLISHED = "published"
    REJECTED = "rejected"


class ExtractionMethod(str, Enum):
    """Method by which the evidence fields were extracted."""
    OCR_RULE = "ocr_rule"
    VLM_EXTRACTOR = "vlm_extractor"
    STRUCTURED_API = "structured_api"
    MANUAL_AUDIT = "manual_audit"
    HYBRID = "hybrid"


class GeoPoint(BaseModel):
    """Geospatial coordinates and precision."""
    model_config = ConfigDict(extra="forbid")

    type: Literal["Point"] = "Point"
    coordinates: List[float] = Field(
        ...,
        min_length=2,
        max_length=2,
        description="[longitude, latitude] coordinates.",
    )
    precision_m: Optional[float] = Field(
        default=None,
        description="Geographic accuracy/precision in meters.",
    )


class EvidenceRecord(BaseModel):
    """Standard EvidenceRecord contract specified in Terra AI Architecture.
    
    Guarantees reproducibility, provenance, license attribution,
    and audit trails for grounded RAG and domain verification.
    """
    model_config = ConfigDict(extra="forbid")

    evidence_id: str = Field(
        ...,
        description="Deterministic unique ID for this evidence record (e.g. SHA-256 derived or UUID).",
    )
    source_id: str = Field(
        ...,
        description="Source identifier (e.g. 'cpsc_recall_api', 'epa_water_quality', 'label_ocr').",
    )
    source_url: Optional[str] = Field(
        default=None,
        description="Original source URL or canonical reference link.",
    )
    publisher: str = Field(
        ...,
        description="Publisher or authority (e.g., CPSC, FDA, EPA, Manufacturer, Ministry of Health).",
    )
    published_at: Optional[datetime] = Field(
        default=None,
        description="Official publication or announcement timestamp.",
    )
    fetched_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="Timestamp when data was ingested or captured.",
    )
    valid_from: Optional[datetime] = Field(
        default=None,
        description="Effective start date/time of validity.",
    )
    valid_to: Optional[datetime] = Field(
        default=None,
        description="Expiration or supersession timestamp if applicable.",
    )
    geo: Optional[GeoPoint] = Field(
        default=None,
        description="Geographic location if spatially relevant.",
    )
    entity_type: str = Field(
        ...,
        description="Type of entity: 'product', 'recall_notice', 'chemical_hazard', 'water_quality', etc.",
    )
    entity_id: Optional[str] = Field(
        default=None,
        description="Primary identifier for the entity (e.g., SKU, UPC, Case Number).",
    )
    lot_or_barcode: Optional[str] = Field(
        default=None,
        description="Lot number, batch ID, or barcode (GTIN, UPC, EAN).",
    )
    extracted_fields: Dict[str, Any] = Field(
        default_factory=dict,
        description="Structured key-value fields extracted from raw artifact.",
    )
    raw_artifact_hash: str = Field(
        ...,
        description="Cryptographic hash (e.g., sha256) of raw artifact for tamper verification.",
    )
    license: Optional[str] = Field(
        default=None,
        description="Data usage license (e.g., 'CC-BY-4.0', 'Open Government License', 'Proprietary').",
    )
    extraction_method: ExtractionMethod = Field(
        default=ExtractionMethod.STRUCTURED_API,
        description="Pipeline component responsible for extraction.",
    )
    model_version: Optional[str] = Field(
        default=None,
        description="Version string of extractor/model used.",
    )
    confidence_components: Dict[str, float] = Field(
        default_factory=dict,
        description="Component-wise confidence scores (e.g. {'ocr': 0.95, 'freshness': 1.0}).",
    )
    review_status: ReviewStatus = Field(
        default=ReviewStatus.RAW,
        description="Audit/review status in the ingestion ledger.",
    )
