"""Temporal and Spatial Reasoning Module for Cross-Domain Intelligence (Phase 12C - Workstream D).

Enforces:
1. Domain-specific freshness policy compliance.
2. Expired evidence detection (valid_to thresholds).
3. Observation timestamp vs ingestion timestamp distinction.
4. Geographic precision containment and rejection of unsupported spatial extrapolation.
5. Invariant: Never fabricate artificial measurements when temporal or spatial data is missing.
"""

from __future__ import annotations

from datetime import datetime, timezone
import re
from typing import Any, Dict, List, Optional, Tuple

from packages.schemas.domain import DomainID, DomainRegistry, create_default_domain_registry
from packages.schemas.evidence import GeoPoint
from packages.schemas.unified_evidence import UnifiedEvidenceRecord
from services.reasoning.matcher import haversine_distance_km


def parse_freshness_policy(policy_str: str) -> Optional[float]:
    """Parse freshness policy string into maximum permissible age in hours."""
    if not policy_str:
        return None

    # max_age_hours:24
    m_h = re.match(r"^max_age_hours:(\d+)$", policy_str.strip())
    if m_h:
        return float(m_h.group(1))

    # max_age_days:90
    m_d = re.match(r"^max_age_days:(\d+)$", policy_str.strip())
    if m_d:
        return float(m_d.group(1)) * 24.0

    return None


class TemporalSpatialReasoner:
    """Evaluates temporal freshness, validity windows, and spatial bounding constraints."""

    def __init__(self, domain_registry: Optional[DomainRegistry] = None):
        self.domain_registry = domain_registry or create_default_domain_registry()

    def evaluate_temporal_freshness(
        self,
        evidence: UnifiedEvidenceRecord,
        as_of_time: Optional[datetime] = None,
    ) -> Tuple[bool, str, Dict[str, Any]]:
        """Evaluate if evidence is fresh according to its domain policy and expiration date."""
        now = as_of_time or datetime.now(timezone.utc)
        if now.tzinfo is None:
            now = now.replace(tzinfo=timezone.utc)

        # 1. Check explicit expiration (valid_to)
        if evidence.valid_to:
            v_to = evidence.valid_to if evidence.valid_to.tzinfo is not None else evidence.valid_to.replace(tzinfo=timezone.utc)
            if v_to < now:
                return (
                    False,
                    f"Evidence '{evidence.evidence_id}' has expired: valid_to ({v_to.isoformat()}) preceded current time.",
                    {"is_expired": True, "valid_to": v_to.isoformat()},
                )

        # 2. Check domain freshness policy
        domain_def = self.domain_registry.get(evidence.domain)
        max_age_hours = parse_freshness_policy(domain_def.freshness_policy)

        # Determine reference observation timestamp
        ref_time = evidence.observed_at or evidence.fetched_at
        if ref_time.tzinfo is None:
            ref_time = ref_time.replace(tzinfo=timezone.utc)

        age_hours = (now - ref_time).total_seconds() / 3600.0

        if max_age_hours is not None and age_hours > max_age_hours:
            return (
                False,
                f"Evidence '{evidence.evidence_id}' is stale: age {age_hours:.1f}h exceeds domain policy limit of {max_age_hours:.1f}h.",
                {"is_stale": True, "age_hours": age_hours, "max_age_hours": max_age_hours},
            )

        return (
            True,
            f"Evidence '{evidence.evidence_id}' is fresh (age: {age_hours:.1f}h).",
            {"is_fresh": True, "age_hours": age_hours},
        )

    def evaluate_spatial_validity(
        self,
        evidence: UnifiedEvidenceRecord,
        target_location: Optional[GeoPoint] = None,
        max_extrapolation_radius_km: float = 10.0,
    ) -> Tuple[bool, str, Dict[str, Any]]:
        """Verify whether an observation's location can be validly applied to a target location."""
        if not evidence.geo:
            if evidence.domain == DomainID.ENVIRONMENT:
                return (
                    False,
                    f"Environmental evidence '{evidence.evidence_id}' lacks mandatory geographic coordinates.",
                    {"has_geo": False},
                )
            return (
                True,
                "Spatial evaluation not strictly required for non-environmental domain.",
                {"has_geo": False},
            )

        if not target_location:
            return (
                True,
                "Evidence contains valid geographic coordinates; no target query location specified.",
                {"coordinates": evidence.geo.coordinates, "precision_m": evidence.geo.precision_m},
            )

        dist_km = haversine_distance_km(evidence.geo.coordinates, target_location.coordinates)
        sensor_precision_km = (evidence.geo.precision_m or 1000.0) / 1000.0
        allowable_radius_km = min(max_extrapolation_radius_km, max(sensor_precision_km * 2.0, 5.0))

        if dist_km > allowable_radius_km:
            return (
                False,
                f"Geographic extrapolation rejected: distance ({dist_km:.2f}km) exceeds allowable radius ({allowable_radius_km:.2f}km). "
                f"A point sensor cannot represent this location.",
                {"distance_km": dist_km, "allowable_radius_km": allowable_radius_km},
            )

        return (
            True,
            f"Geographic location valid: distance {dist_km:.2f}km is within valid radius {allowable_radius_km:.2f}km.",
            {"distance_km": dist_km, "allowable_radius_km": allowable_radius_km},
        )
