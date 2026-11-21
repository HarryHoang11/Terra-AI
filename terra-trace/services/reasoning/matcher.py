"""Deterministic Evidence Matching Engine for Multi-Domain Intelligence (Phase 12C - Workstream C).

Enforces:
1. Exact identifier matching across Product (UPC/GTIN), Substance (CAS, INS), and Entities.
2. Geospatial proximity matching respecting coordinate precision (Haversine distance).
3. Temporal window compatibility checks.
4. Measurement unit compatibility and dimensional conversion guards.
5. Strict anti-hallucination: Rejects matching entities solely by substring or lexical similarity.
"""

from __future__ import annotations

from datetime import datetime, timedelta
import math
import re
from typing import Any, Dict, List, Optional, Set, Tuple

from packages.schemas.evidence import GeoPoint
from packages.schemas.substance import CAS_REGEX, INS_REGEX
from packages.schemas.unified_evidence import StandardMeasurementUnit, UnifiedEvidenceRecord


# Unit conversion factors to base standard representation
# Mass concentration in air (base: ug/m3)
AIR_CONVERSIONS: Dict[str, float] = {
    "ug/m3": 1.0,
    "mg/m3": 1000.0,
    "g/m3": 1000000.0,
}

# Mass concentration in water/liquid (base: mg/L)
LIQUID_CONVERSIONS: Dict[str, float] = {
    "mg/L": 1.0,
    "ug/L": 0.001,
    "g/L": 1000.0,
    "ppm": 1.0,  # ~ 1 mg/L in water
}

# Dimensionless / parts ratio (base: ppm)
RATIO_CONVERSIONS: Dict[str, float] = {
    "ppm": 1.0,
    "ppb": 0.001,
    "%": 10000.0,
}

# Biomarker blood units (base: mg/dL)
BLOOD_CONVERSIONS: Dict[str, float] = {
    "mg/dL": 1.0,
    "g/dL": 1000.0,
}


def normalize_cas_number(cas_str: Optional[str]) -> Optional[str]:
    """Strip and normalize CAS registry string if valid."""
    if not cas_str:
        return None
    cleaned = cas_str.strip()
    if CAS_REGEX.match(cleaned):
        return cleaned
    return None


def normalize_ins_number(ins_str: Optional[str]) -> Optional[str]:
    """Normalize INS / E-number string to canonical 'E<digits>' format."""
    if not ins_str:
        return None
    cleaned = ins_str.strip().upper()
    m = re.match(r"^(?:INS\s*|E\s*)?(\d{3,4}[A-Z]?)$", cleaned)
    if m:
        return f"E{m.group(1)}"
    return None


def haversine_distance_km(coord1: List[float], coord2: List[float]) -> float:
    """Calculate Great Circle distance in kilometers between [lon1, lat1] and [lon2, lat2]."""
    lon1, lat1 = coord1[0], coord1[1]
    lon2, lat2 = coord2[0], coord2[1]

    # Convert degrees to radians
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    delta_phi = math.radians(lat2 - lat1)
    delta_lambda = math.radians(lon2 - lon1)

    a = (
        math.sin(delta_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * (math.sin(delta_lambda / 2.0) ** 2)
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    earth_radius_km = 6371.0
    return earth_radius_km * c


class MatchOutcome:
    """Container holding deterministic matching result and explanation."""

    def __init__(
        self,
        is_matched: bool,
        match_type: str,
        is_uncertain: bool = False,
        confidence: float = 1.0,
        explanation: str = "",
        details: Optional[Dict[str, Any]] = None,
    ):
        self.is_matched = is_matched
        self.match_type = match_type
        self.is_uncertain = is_uncertain
        self.confidence = confidence
        self.explanation = explanation
        self.details = details or {}


class DeterministicMatcher:
    """Deterministic matcher for cross-domain evidence entities and metrics."""

    @classmethod
    def match_entity_identifiers(
        cls,
        rec_a: UnifiedEvidenceRecord,
        rec_b: UnifiedEvidenceRecord,
    ) -> MatchOutcome:
        """Compare explicit identifiers across records. Fails closed if only fuzzy names exist."""
        # 1. Product Identifier Match (UPC, GTIN, or entity_id)
        if rec_a.entity_id and rec_b.entity_id and rec_a.entity_type == rec_b.entity_type:
            if rec_a.entity_id.strip() == rec_b.entity_id.strip():
                return MatchOutcome(
                    is_matched=True,
                    match_type="EXACT_ENTITY_ID",
                    confidence=1.0,
                    explanation=f"Exact match on entity_id '{rec_a.entity_id}'.",
                )

        # 2. Lot or Barcode Match
        if rec_a.lot_or_barcode and rec_b.lot_or_barcode:
            if rec_a.lot_or_barcode.strip() == rec_b.lot_or_barcode.strip():
                return MatchOutcome(
                    is_matched=True,
                    match_type="EXACT_BARCODE_OR_LOT",
                    confidence=1.0,
                    explanation=f"Exact match on lot/barcode '{rec_a.lot_or_barcode}'.",
                )

        # 3. Substance ID Match
        if rec_a.substance_id and rec_b.substance_id:
            if rec_a.substance_id.strip().upper() == rec_b.substance_id.strip().upper():
                return MatchOutcome(
                    is_matched=True,
                    match_type="EXACT_SUBSTANCE_ID",
                    confidence=1.0,
                    explanation=f"Exact match on substance_id '{rec_a.substance_id}'.",
                )

        # 4. CAS Registry Number Match from extracted_fields
        cas_a = normalize_cas_number(rec_a.extracted_fields.get("cas") or rec_a.extracted_fields.get("cas_number"))
        cas_b = normalize_cas_number(rec_b.extracted_fields.get("cas") or rec_b.extracted_fields.get("cas_number"))
        if cas_a and cas_b:
            if cas_a == cas_b:
                return MatchOutcome(
                    is_matched=True,
                    match_type="EXACT_CAS_NUMBER",
                    confidence=1.0,
                    explanation=f"Exact match on official CAS registry number '{cas_a}'.",
                )
            else:
                return MatchOutcome(
                    is_matched=False,
                    match_type="CONFLICTING_CAS_NUMBER",
                    confidence=1.0,
                    explanation=f"Conflicting CAS registry numbers '{cas_a}' vs '{cas_b}'.",
                )

        # 5. INS / E-Number Match
        ins_a = normalize_ins_number(rec_a.extracted_fields.get("ins") or rec_a.extracted_fields.get("e_number"))
        ins_b = normalize_ins_number(rec_b.extracted_fields.get("ins") or rec_b.extracted_fields.get("e_number"))
        if ins_a and ins_b:
            if ins_a == ins_b:
                return MatchOutcome(
                    is_matched=True,
                    match_type="EXACT_INS_NUMBER",
                    confidence=1.0,
                    explanation=f"Exact match on food additive E-number '{ins_a}'.",
                )
            else:
                return MatchOutcome(
                    is_matched=False,
                    match_type="CONFLICTING_INS_NUMBER",
                    confidence=1.0,
                    explanation=f"Conflicting E-numbers '{ins_a}' vs '{ins_b}'.",
                )

        # 6. Absence of shared identifier: Never match on lexical similarity alone
        return MatchOutcome(
            is_matched=False,
            match_type="NO_SHARED_IDENTIFIER",
            is_uncertain=True,
            confidence=0.0,
            explanation="No deterministic shared identifier (UPC, CAS, INS, entity_id) was found.",
        )

    @classmethod
    def match_geospatial(
        cls,
        geo_a: Optional[GeoPoint],
        geo_b: Optional[GeoPoint],
        max_acceptable_distance_km: Optional[float] = None,
    ) -> MatchOutcome:
        """Evaluate spatial proximity respecting coordinate precision."""
        if not geo_a or not geo_b:
            return MatchOutcome(
                is_matched=False,
                match_type="MISSING_GEODATA",
                is_uncertain=True,
                explanation="One or both evidence records lack geospatial coordinates.",
            )

        dist_km = haversine_distance_km(geo_a.coordinates, geo_b.coordinates)

        # Tolerance based on precision_m of sensors
        prec_a_km = (geo_a.precision_m or 1000.0) / 1000.0
        prec_b_km = (geo_b.precision_m or 1000.0) / 1000.0
        combined_tolerance_km = max(prec_a_km, prec_b_km)

        threshold_km = max_acceptable_distance_km if max_acceptable_distance_km is not None else combined_tolerance_km

        if dist_km <= threshold_km:
            return MatchOutcome(
                is_matched=True,
                match_type="SPATIAL_CO_LOCATED",
                confidence=1.0,
                explanation=f"Co-located: distance is {dist_km:.3f}km (within tolerance {threshold_km:.3f}km).",
                details={"distance_km": dist_km, "threshold_km": threshold_km},
            )
        else:
            return MatchOutcome(
                is_matched=False,
                match_type="SPATIAL_MISMATCH",
                is_uncertain=False,
                confidence=1.0,
                explanation=f"Spatial mismatch: distance {dist_km:.3f}km exceeds allowable radius {threshold_km:.3f}km.",
                details={"distance_km": dist_km, "threshold_km": threshold_km},
            )

    @classmethod
    def match_temporal_window(
        cls,
        time_a: Optional[datetime],
        time_b: Optional[datetime],
        max_window_hours: float = 24.0,
    ) -> MatchOutcome:
        """Check if two observations occurred within a compatible temporal window."""
        if not time_a or not time_b:
            return MatchOutcome(
                is_matched=False,
                match_type="MISSING_TIMESTAMPS",
                is_uncertain=True,
                explanation="One or both observations lack timestamps.",
            )

        delta = abs((time_a - time_b).total_seconds()) / 3600.0
        if delta <= max_window_hours:
            return MatchOutcome(
                is_matched=True,
                match_type="TEMPORAL_CONCURRENT",
                confidence=1.0,
                explanation=f"Concurrent: observations occurred within {delta:.2f} hours (limit: {max_window_hours}h).",
                details={"delta_hours": delta},
            )
        else:
            return MatchOutcome(
                is_matched=False,
                match_type="TEMPORAL_DRIFT",
                is_uncertain=False,
                confidence=1.0,
                explanation=f"Temporal drift: observations differ by {delta:.2f} hours (exceeds {max_window_hours}h window).",
                details={"delta_hours": delta},
            )

    @classmethod
    def check_unit_compatibility(cls, unit_a: str, unit_b: str) -> Tuple[bool, Optional[float]]:
        """Check if two units belong to the same dimensional family. Returns (is_compatible, conversion_factor_a_to_b)."""
        u_a = unit_a.strip()
        u_b = unit_b.strip()

        if u_a == u_b:
            return True, 1.0

        for family in (AIR_CONVERSIONS, LIQUID_CONVERSIONS, RATIO_CONVERSIONS, BLOOD_CONVERSIONS):
            if u_a in family and u_b in family:
                factor = family[u_a] / family[u_b]
                return True, factor

        return False, None
