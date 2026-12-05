"""Unified Polymorphic Evidence Foundation for Terra AI (Phase 12B).

Extends the core EvidenceRecord contract to support multi-domain intelligence:
- Product Intelligence: products, ingredients, recalls, traceability.
- Health Intelligence: user biomarkers, clinical findings, health profiles.
- Environmental Intelligence: air quality, water quality, pollutant monitoring.
- Substance Intelligence: chemical compounds, food additives, allergens.

Guarantees 100% backwards compatibility with existing EvidenceRecord instances
while maintaining strict data validation (extra="forbid") and temporal integrity.
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
import math
from typing import Any, Dict, List, Optional, Tuple
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from packages.schemas.domain import DataSensitivityLevel, DomainID
from packages.schemas.evidence import (
    EvidenceRecord,
    ExtractionMethod,
    GeoPoint,
    ReviewStatus,
    validate_review_status_transition,
)


class StandardMeasurementUnit(str, Enum):
    """Recognized standard measurement units for environmental and health data."""
    # Environmental / Atmospheric
    UG_M3 = "ug/m3"
    MG_M3 = "mg/m3"
    AQI = "aqi"
    PPM = "ppm"
    PPB = "ppb"

    # Water & Liquid Concentrations
    MG_L = "mg/L"
    UG_L = "ug/L"
    PH = "pH"
    NTU = "NTU"

    # Health & Biomarkers
    MG_DL = "mg/dL"
    MMOL_L = "mmol/L"
    G_DL = "g/dL"
    IU_L = "IU/L"
    BPM = "bpm"
    MMHG = "mmHg"

    # Food & Chemical Composition
    G_100G = "g/100g"
    MG_KG = "mg/kg"
    PERCENT = "%"

    # Generic
    COUNT = "count"
    INDEX = "index"
    BOOLEAN = "bool"


class QuantitativeMeasurement(BaseModel):
    """Standardized representation of a single numerical metric observation."""
    model_config = ConfigDict(extra="forbid")

    metric: str = Field(
        ...,
        min_length=1,
        description="Name of the physical, chemical, or biological metric (e.g. 'PM2.5', 'blood_glucose', 'lead').",
    )
    value: float = Field(
        ...,
        description="Numerical measured value. Must be a finite number.",
    )
    unit: str = Field(
        ...,
        min_length=1,
        description="Measurement unit string (e.g. 'ug/m3', 'mg/dL', 'ppm', '%').",
    )
    uncertainty_interval: Optional[Tuple[float, float]] = Field(
        default=None,
        description="Confidence interval [lower_bound, upper_bound] for this measurement.",
    )
    standard_deviation: Optional[float] = Field(
        default=None,
        ge=0.0,
        description="Standard deviation or margin of error.",
    )
    limit_of_detection: Optional[float] = Field(
        default=None,
        description="Lower limit of detection (LOD) for the analytical instrument.",
    )
    methodology: Optional[str] = Field(
        default=None,
        description="Analytical or sensing methodology (e.g. 'beta_attenuation_monitor', 'hplc').",
    )

    @field_validator("value")
    @classmethod
    def validate_finite_value(cls, v: float) -> float:
        if math.isnan(v) or math.isinf(v):
            raise ValueError(f"Measurement value must be a finite number, got {v}")
        return v

    @field_validator("uncertainty_interval")
    @classmethod
    def validate_interval(cls, v: Optional[Tuple[float, float]]) -> Optional[Tuple[float, float]]:
        if v is not None:
            low, high = v
            if math.isnan(low) or math.isnan(high) or low > high:
                raise ValueError(
                    f"Invalid uncertainty interval: lower bound {low} cannot exceed upper bound {high}."
                )
        return v


class ProvenanceMetadata(BaseModel):
    """Detailed lineage and methodology trail for grounded multi-domain evidence."""
    model_config = ConfigDict(extra="forbid")

    parent_evidence_ids: List[str] = Field(
        default_factory=list,
        description="Evidence IDs of upstream source records contributing to this evidence.",
    )
    collection_methodology: Optional[str] = Field(
        default=None,
        description="Description of gathering or extraction process.",
    )
    instrument_or_sensor: Optional[str] = Field(
        default=None,
        description="Model or identification of sensor or lab equipment used.",
    )
    limitations: List[str] = Field(
        default_factory=list,
        description="Known limitations, sensor drift, or data qualification notes.",
    )
    chain_hash: Optional[str] = Field(
        default=None,
        description="Cryptographic hash chaining parent evidence hashes.",
    )


class UnifiedEvidenceRecord(EvidenceRecord):
    """Polymorphic Evidence Record supporting Product, Health, Environment, and Substance domains.
    
    Subclasses and extends legacy EvidenceRecord, ensuring seamless backwards compatibility
    with existing repositories, verifiers, and test suites.
    """
    model_config = ConfigDict(extra="forbid")

    domain: DomainID = Field(
        default=DomainID.PRODUCT,
        description="Knowledge domain this evidence belongs to.",
    )
    observed_at: Optional[datetime] = Field(
        default=None,
        description="Physical or clinical timestamp when the observation or reading actually occurred.",
    )
    measurements: List[QuantitativeMeasurement] = Field(
        default_factory=list,
        description="Structured quantitative readings associated with this record.",
    )
    provenance: Optional[ProvenanceMetadata] = Field(
        default=None,
        description="Explicit provenance trail, upstream parents, and sensor methodology.",
    )
    user_id: Optional[str] = Field(
        default=None,
        description="User correlation identifier for sensitive health and personalized records.",
    )
    substance_id: Optional[str] = Field(
        default=None,
        description="Canonical substance identifier if this evidence pertains to a substance/chemical.",
    )
    sensitivity: DataSensitivityLevel = Field(
        default=DataSensitivityLevel.PUBLIC,
        description="Information security sensitivity classification.",
    )

    @model_validator(mode="after")
    def validate_temporal_and_domain_invariants(self) -> "UnifiedEvidenceRecord":
        now = datetime.now(timezone.utc)
        clock_skew_margin_sec = 60.0
        future_limit_sec = 300.0

        # Invariant 1: observed_at cannot be later than fetched_at + clock skew
        if self.observed_at is not None:
            # Ensure timezone awareness for safe comparison
            obs = self.observed_at if self.observed_at.tzinfo is not None else self.observed_at.replace(tzinfo=timezone.utc)
            fet = self.fetched_at if self.fetched_at.tzinfo is not None else self.fetched_at.replace(tzinfo=timezone.utc)

            delta = (obs - fet).total_seconds()
            if delta > clock_skew_margin_sec:
                raise ValueError(
                    f"Temporal invariant violation: observed_at ({obs.isoformat()}) cannot be later "
                    f"than fetched_at ({fet.isoformat()}) by more than {clock_skew_margin_sec}s."
                )

            # Invariant 2: observed_at cannot be far into the future
            if (obs - now).total_seconds() > future_limit_sec:
                raise ValueError(
                    f"Temporal invariant violation: observed_at ({obs.isoformat()}) is set in the future."
                )

        # Invariant 3: valid_to cannot be earlier than valid_from
        if self.valid_from is not None and self.valid_to is not None:
            v_from = self.valid_from if self.valid_from.tzinfo is not None else self.valid_from.replace(tzinfo=timezone.utc)
            v_to = self.valid_to if self.valid_to.tzinfo is not None else self.valid_to.replace(tzinfo=timezone.utc)
            if v_to < v_from:
                raise ValueError(
                    f"Temporal invariant violation: valid_to ({v_to.isoformat()}) cannot precede valid_from ({v_from.isoformat()})."
                )

        # Invariant 4: Provenance parents cannot contain self-reference
        if self.provenance is not None:
            if self.evidence_id in self.provenance.parent_evidence_ids:
                raise ValueError(
                    f"Provenance circularity violation: evidence_id '{self.evidence_id}' cannot list itself as parent."
                )

        # Invariant 5: Health domain defaults to RESTRICTED_HEALTH_PII
        if self.domain == DomainID.HEALTH and self.sensitivity == DataSensitivityLevel.PUBLIC:
            # Personal health data should not default to PUBLIC
            if self.user_id:
                object.__setattr__(self, "sensitivity", DataSensitivityLevel.RESTRICTED_HEALTH_PII)

        return self

    @classmethod
    def from_legacy(
        cls,
        legacy: EvidenceRecord,
        domain: DomainID = DomainID.PRODUCT,
        observed_at: Optional[datetime] = None,
        measurements: Optional[List[QuantitativeMeasurement]] = None,
        provenance: Optional[ProvenanceMetadata] = None,
        user_id: Optional[str] = None,
        substance_id: Optional[str] = None,
        sensitivity: Optional[DataSensitivityLevel] = None,
    ) -> "UnifiedEvidenceRecord":
        """Convert a legacy EvidenceRecord into a UnifiedEvidenceRecord safely."""
        data = legacy.model_dump()
        data["domain"] = domain
        data["observed_at"] = observed_at
        data["measurements"] = measurements or []
        data["provenance"] = provenance
        data["user_id"] = user_id
        data["substance_id"] = substance_id
        if sensitivity is not None:
            data["sensitivity"] = sensitivity
        elif domain == DomainID.HEALTH:
            data["sensitivity"] = DataSensitivityLevel.RESTRICTED_HEALTH_PII
        else:
            data["sensitivity"] = DataSensitivityLevel.PUBLIC
        return cls(**data)

    def to_legacy(self) -> EvidenceRecord:
        """Export core fields back to a legacy EvidenceRecord instance."""
        base_keys = set(EvidenceRecord.model_fields.keys())
        dumped = self.model_dump()
        legacy_data = {k: v for k, v in dumped.items() if k in base_keys}
        return EvidenceRecord(**legacy_data)
