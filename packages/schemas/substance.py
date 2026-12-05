"""Shared Substance Intelligence and Entity Foundation Schemas for Terra AI.

Provides standard contracts for:
1. Chemical and biological substances (CAS registry, INS/E-numbers, formulas).
2. Toxicological profiles, GHS hazard codes, and allergen cross-reactivities.
3. Product-to-substance mapping links (ingredient composition, declared allergens, concentrations).
"""

from __future__ import annotations

from enum import Enum
import re
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator


class SubstanceCategory(str, Enum):
    """Broad classification of biological or chemical substance."""
    ALLERGEN = "allergen"
    ADDITIVE = "additive"
    NUTRIENT = "nutrient"
    CHEMICAL_POLLUTANT = "chemical_pollutant"
    ACTIVE_INGREDIENT = "active_ingredient"
    CONTAMINANT = "contaminant"
    PRESERVATIVE = "preservative"


class HazardLevel(str, Enum):
    """Standardized toxicological / safety hazard tier."""
    NONE = "none"
    LOW = "low"
    MODERATE = "moderate"
    HIGH = "high"
    SEVERE = "severe"


# Official Chemical Abstracts Service (CAS) Registry Number format: 2-7 digits, hyphen, 2 digits, hyphen, 1 digit
CAS_REGEX = re.compile(r"^\d{2,7}-\d{2}-\d$")

# International Numbering System (INS) or European E-number format
INS_REGEX = re.compile(r"^(?:INS\s*|E\s*)?\d{3,4}[a-z]?$", re.IGNORECASE)


class SubstanceRecord(BaseModel):
    """Standardized Substance Record representing a single chemical entity, additive, or allergen."""
    model_config = ConfigDict(extra="forbid")

    substance_id: str = Field(
        ...,
        description="Deterministic unique ID for substance (e.g. 'CAS-50-00-0', 'INS-E211', 'SUB-GLUTEN').",
    )
    canonical_name: str = Field(
        ...,
        description="Official IUPAC or scientific canonical name.",
    )
    common_names: List[str] = Field(
        default_factory=list,
        description="Common synonyms, brand names, or colloquial terms.",
    )
    category: SubstanceCategory = Field(
        ...,
        description="Functional or risk category of substance.",
    )
    cas_number: Optional[str] = Field(
        default=None,
        description="Official CAS Registry Number (format: XXXXXXX-YY-Z).",
    )
    ins_number: Optional[str] = Field(
        default=None,
        description="Codex Alimentarius INS or EU E-number (e.g., 'E211', 'INS 211').",
    )
    chemical_formula: Optional[str] = Field(
        default=None,
        description="Molecular formula (e.g., 'C7H5NaO2', 'H2O', 'Pb').",
    )
    hazard_codes: List[str] = Field(
        default_factory=list,
        description="GHS Hazard Statement codes (e.g., ['H319', 'H350']).",
    )
    hazard_level: HazardLevel = Field(
        default=HazardLevel.NONE,
        description="Assessed risk level based on scientific consensus.",
    )
    allergen_cross_reactivity: List[str] = Field(
        default_factory=list,
        description="Known cross-reactive allergen species or substance IDs.",
    )
    daily_intake_limit: Optional[float] = Field(
        default=None,
        ge=0.0,
        description="Acceptable Daily Intake (ADI) threshold if established.",
    )
    daily_intake_unit: Optional[str] = Field(
        default=None,
        description="Unit for daily intake (e.g., 'mg/kg_bw', 'ug/day').",
    )
    description: Optional[str] = Field(
        default=None,
        description="Scientific summary of substance properties and health implications.",
    )

    @field_validator("cas_number")
    @classmethod
    def validate_cas_format(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and v.strip():
            stripped = v.strip()
            if not CAS_REGEX.match(stripped):
                raise ValueError(
                    f"Invalid CAS registry number format '{v}'. Expected pattern 'XXXXXXX-YY-Z'."
                )
            return stripped
        return None

    @field_validator("ins_number")
    @classmethod
    def validate_ins_format(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and v.strip():
            stripped = v.strip()
            if not INS_REGEX.match(stripped):
                raise ValueError(
                    f"Invalid INS/E-number format '{v}'. Expected format like 'E211', 'INS 211', or '102'."
                )
            return stripped
        return None


class ProductSubstanceLink(BaseModel):
    """Relational entity linking a Product to its constituent substances, additives, or contaminants."""
    model_config = ConfigDict(extra="forbid")

    link_id: str = Field(
        ...,
        description="Unique deterministic linkage identifier.",
    )
    product_id: str = Field(
        ...,
        description="Identifier of product (UPC, GTIN, or internal SKU).",
    )
    substance_id: str = Field(
        ...,
        description="Identifier of linked SubstanceRecord.",
    )
    role: str = Field(
        ...,
        description="Role in product: 'active_ingredient', 'preservative', 'allergen', 'coloring', 'contaminant', 'excipient'.",
    )
    concentration_value: Optional[float] = Field(
        default=None,
        ge=0.0,
        description="Measured or declared concentration quantity.",
    )
    concentration_unit: Optional[str] = Field(
        default=None,
        description="Unit of concentration (e.g., 'mg/kg', 'ppm', 'g/100g', '%').",
    )
    is_declared_allergen: bool = Field(
        default=False,
        description="True if explicitly declared as allergen on product packaging/label.",
    )
    hazard_flag: bool = Field(
        default=False,
        description="True if substance exceeds safe thresholds or poses flagged risks.",
    )
    confidence_score: float = Field(
        default=1.0,
        ge=0.0,
        le=1.0,
        description="Extraction or verification confidence score.",
    )
    source_evidence_id: Optional[str] = Field(
        default=None,
        description="EvidenceRecord ID establishing this product-substance link.",
    )
