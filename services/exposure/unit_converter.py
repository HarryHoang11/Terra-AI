"""Unit Conversion and Chemical Normalization Utilities for Exposure Assessment (Phase 12E).

Provides deterministic, traceable unit conversions for chemical and physical metrics.
Guarantees fail-closed behavior: incompatible or unmapped dimensions return None.
"""

from __future__ import annotations

import logging
import math
from typing import Optional, Tuple

logger = logging.getLogger(__name__)


# Conversion factors to canonical base units:
# Base unit for solid concentration: mg/kg
SOLID_CONCENTRATION_TO_MG_KG = {
    "mg/kg": 1.0,
    "ug/kg": 0.001,
    "g/kg": 1000.0,
    "mg/g": 1000.0,
    "ug/g": 1.0,
    "%": 10000.0,      # 1% = 10,000 mg/kg
    "ppm": 1.0,        # 1 ppm = 1 mg/kg for solid media
    "ppb": 0.001,      # 1 ppb = 0.001 mg/kg
}

# Base unit for aqueous/liquid concentration: mg/L
LIQUID_CONCENTRATION_TO_MG_L = {
    "mg/l": 1.0,
    "ug/l": 0.001,
    "g/l": 1000.0,
    "ppm": 1.0,        # 1 ppm approx 1 mg/L for water (density ~ 1 g/mL)
    "ppb": 0.001,
}

# Base unit for atmospheric/air concentration: ug/m3
AIR_CONCENTRATION_TO_UG_M3 = {
    "ug/m3": 1.0,
    "mg/m3": 1000.0,
    "g/m3": 1000000.0,
}

# Base unit for daily intake dose: mg/kg_bw/day
DOSE_TO_MG_KG_BW_DAY = {
    "mg/kg_bw/day": 1.0,
    "mg/kg/day": 1.0,
    "ug/kg_bw/day": 0.001,
    "ug/kg/day": 0.001,
    "g/kg_bw/day": 1000.0,
}


def normalize_concentration(
    value: float,
    unit: str,
    target_media: str = "solid",  # "solid", "liquid", "air"
) -> Tuple[Optional[float], Optional[str]]:
    """Convert raw concentration to standard canonical media unit.
    
    Returns:
        (converted_value, canonical_unit) or (None, None) if incompatible or non-finite/negative.
    """
    if not isinstance(value, (int, float)) or math.isnan(value) or math.isinf(value) or value < 0.0:
        logger.warning("Rejecting invalid concentration value %r.", value)
        return None, None
    clean_unit = unit.strip().lower()

    if target_media == "solid":
        factor = SOLID_CONCENTRATION_TO_MG_KG.get(clean_unit)
        if factor is not None:
            return value * factor, "mg/kg"
    elif target_media == "liquid":
        factor = LIQUID_CONCENTRATION_TO_MG_L.get(clean_unit)
        if factor is not None:
            return value * factor, "mg/L"
    elif target_media == "air":
        factor = AIR_CONCENTRATION_TO_UG_M3.get(clean_unit)
        if factor is not None:
            return value * factor, "ug/m3"

    logger.warning("No valid conversion for unit '%s' in media '%s'.", unit, target_media)
    return None, None


def normalize_dose(value: float, unit: str) -> Tuple[Optional[float], Optional[str]]:
    """Convert raw dose to standard canonical unit 'mg/kg_bw/day'."""
    if not isinstance(value, (int, float)) or math.isnan(value) or math.isinf(value) or value < 0.0:
        logger.warning("Rejecting invalid dose value %r.", value)
        return None, None
    clean_unit = unit.strip().lower().replace(" ", "_")
    factor = DOSE_TO_MG_KG_BW_DAY.get(clean_unit)
    if factor is not None:
        return value * factor, "mg/kg_bw/day"
    return None, None
