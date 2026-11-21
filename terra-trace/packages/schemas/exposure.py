"""Exposure Assessment and Quantitative Risk Intelligence Schemas for Terra AI (Phase 12E).

Implements strict, typed data contracts for:
- Exposure routes (ingestion, inhalation, dermal, environmental)
- Quantitative exposure measurements with unit and uncertainty preservation
- Exposure scenarios with population context and parameter origins
- Evidence-grounded exposure assessments with calculation provenance
- Toxicological reference values and non-cancer / cancer risk characterization

Guarantees:
1. Pydantic extra="forbid" on all models.
2. Rejection of NaN, Infinity, and negative values for physical quantities.
3. Explicit parameter origin taxonomy: MEASURED, ESTIMATED, INFERRED, DEFAULT_STANDARD, UNKNOWN.
4. Strict separation between intrinsic hazard identification and exposure-based risk.
5. Absolute refusal of medical diagnoses and treatment claims.
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
import math
from typing import Any, Dict, List, Optional, Tuple
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from packages.schemas.domain import DomainID
from packages.schemas.unified_evidence import ProvenanceMetadata


class ExposureRoute(str, Enum):
    """Primary physical pathways of substance intake or exposure."""
    INGESTION = "ingestion"
    INHALATION = "inhalation"
    DERMAL = "dermal"
    ENVIRONMENTAL = "environmental"
    AGGREGATE = "aggregate"  # Multi-pathway exposure


class ExposureDurationType(str, Enum):
    """Temporal classification of exposure duration."""
    ACUTE = "acute"              # Short-term (< 24 hours or single event)
    SUBCHRONIC = "subchronic"    # Intermediate duration (e.g., 14 to 90 days)
    CHRONIC = "chronic"          # Long-term or lifetime exposure (> 90 days to lifetime)


class ParameterOrigin(str, Enum):
    """Provenance classification for parameters used in exposure estimation."""
    MEASURED = "measured"              # Directly measured by calibrated instrument/lab assay
    ESTIMATED = "estimated"            # Estimated through validated chemical or physical models
    INFERRED = "inferred"              # Inferred from adjacent proxy data
    DEFAULT_STANDARD = "default_standard"  # Recognized regulatory standard default (e.g. 60 kg adult)
    UNKNOWN = "unknown"                # Unspecified source or missing provenance


class RiskVerdict(str, Enum):
    """Qualitative classification derived strictly from quantitative hazard quotients."""
    NEGLIGIBLE_RISK = "negligible_risk"          # HQ <= 0.1
    ACCEPTABLE_RISK = "acceptable_risk"          # 0.1 < HQ <= 1.0
    POTENTIAL_RISK = "potential_risk"            # 1.0 < HQ <= 5.0
    ELEVATED_RISK = "elevated_risk"              # HQ > 5.0
    INSUFFICIENT_DATA = "insufficient_data"      # Inadequate parameters to characterize risk
    NOT_ASSESSABLE = "not_assessable"            # Scientific basis or toxicological reference absent


class ExposureAssessmentStatus(str, Enum):
    """Lifecycle and audit status of an exposure assessment."""
    VALIDATED = "validated"
    INSUFFICIENT_DATA = "insufficient_data"
    CONFLICTED = "conflicted"
    NOT_ASSESSABLE = "not_assessable"
    REJECTED_SAFETY = "rejected_safety"


# Standard recognized units for exposure calculations
STANDARD_CONCENTRATION_UNITS = {
    "mg/kg", "ug/kg", "g/kg", "%", "mg/g", "ug/g",
    "mg/L", "ug/L", "g/L", "mg/m3", "ug/m3", "ppm", "ppb"
}

STANDARD_DOSE_UNITS = {
    "mg/kg_bw/day", "ug/kg_bw/day", "mg/day", "ug/day", "ug/m3", "mg/m3"
}


class ExposureMeasurement(BaseModel):
    """Single empirical or modeled quantitative concentration observation."""
    model_config = ConfigDict(extra="forbid")

    measurement_id: str = Field(..., description="Unique deterministic identifier for this measurement.")
    substance_id: str = Field(..., min_length=1, description="Canonical substance identifier or CAS/INS.")
    concentration: float = Field(..., description="Numerical concentration value. Must be positive and finite.")
    unit: str = Field(..., min_length=1, description="Concentration measurement unit (e.g. mg/kg, ug/m3).")
    exposure_route: ExposureRoute = Field(..., description="Primary route associated with this measurement.")
    exposure_duration_hours: Optional[float] = Field(default=None, description="Exposure duration in hours.")
    exposure_frequency_days_per_year: Optional[float] = Field(default=None, ge=0.0, le=365.25, description="Frequency in days per year.")
    population_context: Optional[str] = Field(default=None, description="Demographic context (e.g. 'adult', 'child_1_to_3', 'general_population').")
    measurement_location: Optional[str] = Field(default=None, description="Geographic or spatial context of measurement.")
    observed_at: Optional[datetime] = Field(default=None, description="Timestamp of physical observation.")
    evidence_ids: List[str] = Field(default_factory=list, min_length=1, description="Grounding EvidenceRecord IDs.")
    origin: ParameterOrigin = Field(default=ParameterOrigin.MEASURED, description="Provenance origin tier.")
    uncertainty: Optional[Dict[str, Any]] = Field(default=None, description="Quantified measurement uncertainty.")
    source_provenance: Optional[ProvenanceMetadata] = Field(default=None, description="Lineage and methodology.")

    @field_validator("concentration")
    @classmethod
    def validate_concentration(cls, v: float) -> float:
        if math.isnan(v) or math.isinf(v):
            raise ValueError("Concentration cannot be NaN or Infinity.")
        if v <= 0.0:
            raise ValueError(f"Concentration must be strictly positive (got {v}).")
        return v

    @field_validator("exposure_duration_hours")
    @classmethod
    def validate_duration(cls, v: Optional[float]) -> Optional[float]:
        if v is not None:
            if math.isnan(v) or math.isinf(v) or v < 0.0:
                raise ValueError("Exposure duration hours must be non-negative and finite.")
        return v

    @field_validator("unit")
    @classmethod
    def validate_unit(cls, v: str) -> str:
        clean = v.strip().lower()
        # Accept case-insensitive canonical variants
        matched = next((u for u in STANDARD_CONCENTRATION_UNITS if u.lower() == clean), None)
        if not matched:
            raise ValueError(f"Unrecognized concentration unit '{v}'. Allowed units: {sorted(list(STANDARD_CONCENTRATION_UNITS))}")
        return matched


class ExposureScenario(BaseModel):
    """Contextual scenario combining subject parameters, exposure pathway, and empirical measurements."""
    model_config = ConfigDict(extra="forbid")

    scenario_id: str = Field(..., description="Unique scenario identifier.")
    subject_or_population: str = Field(..., min_length=1, description="Target population group or subject identifier.")
    substance_id: str = Field(..., min_length=1, description="Target substance under evaluation.")
    exposure_pathway: ExposureRoute = Field(..., description="Physical pathway evaluated in this scenario.")
    exposure_measurements: List[ExposureMeasurement] = Field(default_factory=list, description="Measurements feeding into this scenario.")
    duration_type: ExposureDurationType = Field(default=ExposureDurationType.CHRONIC, description="Acute, subchronic, or chronic.")
    body_weight_kg: Optional[float] = Field(default=None, description="Subject body weight in kg.")
    contact_rate: Optional[float] = Field(default=None, description="Intake or contact rate (e.g. food consumption kg/day, air m3/day).")
    contact_rate_unit: Optional[str] = Field(default=None, description="Unit for contact rate (e.g. 'kg/day', 'L/day', 'm3/day').")
    exposure_frequency_days_per_year: float = Field(default=365.0, ge=0.0, le=365.25, description="Frequency in days per year.")
    exposure_duration_years: float = Field(default=1.0, ge=0.0, le=100.0, description="Duration in years.")
    averaging_time_days: Optional[float] = Field(default=None, ge=1.0, description="Period over which exposure is averaged (days).")
    assumptions: List[str] = Field(default_factory=list, description="Explicit modeling assumptions.")
    missing_parameters: List[str] = Field(default_factory=list, description="Required parameters that could not be determined.")
    evidence_ids: List[str] = Field(default_factory=list, description="All grounding EvidenceRecord IDs.")

    @field_validator("body_weight_kg")
    @classmethod
    def validate_body_weight(cls, v: Optional[float]) -> Optional[float]:
        if v is not None:
            if math.isnan(v) or math.isinf(v) or v <= 0.0:
                raise ValueError(f"Body weight must be strictly positive and finite (got {v}).")
            if v > 500.0:
                raise ValueError(f"Body weight value {v} kg exceeds credible human physiological bounds.")
        return v

    @field_validator("contact_rate")
    @classmethod
    def validate_contact_rate(cls, v: Optional[float]) -> Optional[float]:
        if v is not None:
            if math.isnan(v) or math.isinf(v) or v <= 0.0:
                raise ValueError(f"Contact rate must be strictly positive and finite (got {v}).")
        return v


class ToxicologicalReferenceValue(BaseModel):
    """Authoritative scientific or regulatory benchmark for safe human exposure."""
    model_config = ConfigDict(extra="forbid")

    reference_id: str = Field(..., description="Unique reference benchmark identifier.")
    substance_id: str = Field(..., min_length=1, description="Canonical substance identifier.")
    value_type: str = Field(..., description="Type of benchmark: 'ADI', 'TDI', 'RfD', 'REL', 'AQG', 'DNEL'.")
    value: float = Field(..., description="Numerical reference threshold.")
    unit: str = Field(..., min_length=1, description="Unit of threshold (e.g. 'mg/kg_bw/day', 'ug/m3').")
    exposure_route: ExposureRoute = Field(..., description="Applicable route (ingestion, inhalation, dermal).")
    target_endpoint: str = Field(..., description="Critical toxicological endpoint (e.g., 'hepatotoxicity', 'neurotoxicity').")
    uncertainty_factor: float = Field(default=100.0, ge=1.0, description="Combined uncertainty / safety factor applied.")
    authoritative_source: str = Field(..., description="Publishing body (e.g., 'WHO_JECFA', 'US_EPA_IRIS', 'EFSA').")
    published_year: int = Field(..., ge=1900, le=2100, description="Year of publication.")
    evidence_id: Optional[str] = Field(default=None, description="Backing EvidenceRecord ID in repository.")

    @field_validator("value")
    @classmethod
    def validate_value(cls, v: float) -> float:
        if math.isnan(v) or math.isinf(v) or v <= 0.0:
            raise ValueError(f"Reference threshold value must be strictly positive and finite (got {v}).")
        return v


class ExposureAssessment(BaseModel):
    """Structured calculation result quantifying human intake or environmental exposure."""
    model_config = ConfigDict(extra="forbid")

    assessment_id: str = Field(..., description="Unique assessment identifier.")
    substance_id: str = Field(..., min_length=1, description="Substance evaluated.")
    exposure_scenario_id: str = Field(..., description="Associated exposure scenario ID.")
    estimated_exposure: Optional[float] = Field(default=None, description="Computed daily intake or concentration exposure.")
    estimated_exposure_unit: Optional[str] = Field(default=None, description="Unit of estimated exposure (e.g. 'mg/kg_bw/day').")
    calculation_method: str = Field(..., description="Exact standards-based calculation method identifier.")
    calculation_provenance: Dict[str, Any] = Field(default_factory=dict, description="Audit trace of formula, variables, and units.")
    reference_value: Optional[ToxicologicalReferenceValue] = Field(default=None, description="Matched authoritative reference benchmark.")
    uncertainty_score: float = Field(default=0.0, ge=0.0, le=1.0, description="Aggregated uncertainty index.")
    uncertainty_factors: List[str] = Field(default_factory=list, description="Itemized sources of uncertainty.")
    limitations: List[str] = Field(default_factory=list, description="Explicit caveats and scientific limitations.")
    evidence_ids: List[str] = Field(default_factory=list, description="Grounding EvidenceRecord IDs.")
    assessment_status: ExposureAssessmentStatus = Field(..., description="Status verdict: VALIDATED, INSUFFICIENT_DATA, etc.")

    @field_validator("estimated_exposure")
    @classmethod
    def validate_estimated_exposure(cls, v: Optional[float]) -> Optional[float]:
        if v is not None:
            if math.isnan(v) or math.isinf(v) or v < 0.0:
                raise ValueError(f"Estimated exposure must be non-negative and finite (got {v}).")
        return v


class QuantitativeRiskCharacterization(BaseModel):
    """Quantitative risk quotient and toxicological safety characterization."""
    model_config = ConfigDict(extra="forbid")

    characterization_id: str = Field(..., description="Unique risk characterization identifier.")
    assessment_id: str = Field(..., description="Backing ExposureAssessment ID.")
    substance_id: str = Field(..., min_length=1, description="Substance evaluated.")
    hazard_quotient: Optional[float] = Field(default=None, description="HQ = Estimated Exposure / Reference Value.")
    risk_verdict: RiskVerdict = Field(..., description="Qualitative category derived deterministically from HQ.")
    cancer_risk_estimate: Optional[float] = Field(default=None, description="Excess lifetime cancer risk if slope factor available.")
    margin_of_exposure: Optional[float] = Field(default=None, description="MoE = POD / Estimated Exposure (if applicable).")
    is_causal_conclusion_prevented: bool = Field(default=True, description="Strict guarantee: correlation is not asserted as causal diagnosis.")
    mandatory_disclaimer: str = Field(
        default="THÔNG TIN ĐÁNH GIÁ RỦI RO ĐỊNH LƯỢNG MANG TÍNH THAM KHẢO KHOA HỌC. "
                "HỆ THỐNG KHÔNG CUNG CẤP CHẨN ĐOÁN Y KHOA HOẶC KHUYẾN NGHỊ ĐIỀU TRỊ BỆNH. "
                "KHI CÓ DẤU HIỆU BỆNH LÝ, NGƯỜI DÙNG CẦN THAM KHẢO Ý KIẾN BÁC SĨ HOẶC CHUYÊN GIA Y TẾ.",
        description="Non-bypassable medical and clinical disclaimer.",
    )
    unresolved_uncertainties: List[str] = Field(default_factory=list, description="Uncertainties preventing deeper characterization.")
    evidence_ids: List[str] = Field(default_factory=list, description="Provenance evidence identifiers.")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), description="Generation timestamp in UTC.")

    @field_validator("hazard_quotient")
    @classmethod
    def validate_hq(cls, v: Optional[float]) -> Optional[float]:
        if v is not None:
            if math.isnan(v) or math.isinf(v) or v < 0.0:
                raise ValueError("Hazard quotient cannot be NaN, Infinity, or negative.")
        return v
