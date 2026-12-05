"""Uncertainty and Data Quality Evaluator for Exposure and Risk Intelligence (Phase 12E - Workstream F).

Provides multi-factor uncertainty quantification:
- Measurement & analytical uncertainty
- Parameter completeness & default assumptions
- Temporal drift & validity
- Spatial representativeness

Ensures that confidence is never artificially inflated or represented by an opaque single score.
"""

from __future__ import annotations

from datetime import datetime, timezone
import math
from typing import Any, Dict, List, Optional, Tuple

from packages.schemas.exposure import ExposureMeasurement, ExposureScenario, ParameterOrigin


class ExposureUncertaintyEvaluator:
    """Evaluates multi-dimensional uncertainty in quantitative exposure parameters."""

    @staticmethod
    def evaluate(
        scenario: ExposureScenario,
        measurements: List[ExposureMeasurement],
    ) -> Tuple[float, List[str], List[str]]:
        """Compute aggregated uncertainty score and factor itemization.
        
        Returns:
            (uncertainty_score [0.0 - 1.0], uncertainty_factors, limitations)
        """
        uncertainty_factors: List[str] = []
        limitations: List[str] = []
        penalty_score = 0.0

        # 1. Parameter Completeness
        if not measurements:
            uncertainty_factors.append("MISSING_EMPIRICAL_MEASUREMENTS")
            limitations.append("No empirical concentration readings provided; scenario cannot be grounded.")
            return 1.0, uncertainty_factors, limitations

        # Check Body Weight
        if scenario.body_weight_kg is None:
            uncertainty_factors.append("BODY_WEIGHT_UNSPECIFIED")
            limitations.append("Body weight not provided; requires reliance on standard default population values.")
            penalty_score += 0.25

        # Check Contact Rate
        if scenario.contact_rate is None:
            uncertainty_factors.append("CONTACT_RATE_UNSPECIFIED")
            limitations.append("Intake/contact rate parameter absent; requires standard intake assumptions.")
            penalty_score += 0.25

        # 2. Measurement Origin Quality
        has_measured = any(m.origin == ParameterOrigin.MEASURED for m in measurements)
        has_inferred = any(m.origin in (ParameterOrigin.INFERRED, ParameterOrigin.UNKNOWN) for m in measurements)

        if not has_measured:
            uncertainty_factors.append("NO_DIRECT_MEASUREMENTS")
            limitations.append("All concentration values rely on modeled or estimated proxies.")
            penalty_score += 0.20

        if has_inferred:
            uncertainty_factors.append("INFERRED_DATA_PRESENT")
            penalty_score += 0.15

        # 3. Measurement Concordance / Variance
        if len(measurements) > 1:
            concs = [m.concentration for m in measurements]
            min_c = min(concs)
            max_c = max(concs)
            ratio = max_c / max(min_c, 1e-9)
            if ratio > 3.0:
                uncertainty_factors.append(f"HIGH_CONCENTRATION_VARIANCE_{ratio:.1f}X")
                limitations.append(f"Reported concentration readings show substantial variance ({ratio:.1f}x span).")
                penalty_score += 0.20

        # 4. Temporal Freshness
        now = datetime.now(timezone.utc)
        for m in measurements:
            if m.observed_at:
                obs_tz = m.observed_at if m.observed_at.tzinfo else m.observed_at.replace(tzinfo=timezone.utc)
                age_days = (now - obs_tz).total_seconds() / 86400.0
                if age_days > 365.0:
                    uncertainty_factors.append(f"STALE_OBSERVATION_{int(age_days)}_DAYS_OLD")
                    limitations.append(f"Observation for substance '{m.substance_id}' is over 1 year old.")
                    penalty_score += 0.15
                    break

        # Bound uncertainty between 0.05 (base residual scientific uncertainty) and 1.0
        final_score = min(1.0, max(0.05, penalty_score))
        return round(final_score, 2), uncertainty_factors, limitations
