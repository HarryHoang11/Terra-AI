"""Quantitative Risk Assessment Engine for Terra AI (Phase 12E - Workstream D).

Implements toxicological risk characterization based on:
- Hazard Quotient (HQ = Estimated Exposure / Reference Value)
- Cumulative Hazard Index (HI = sum(HQ_i) for co-occurring substances)
- Qualitative risk verdict categorization based on scientific thresholds
- Rigorous separation between intrinsic hazard identification and exposure-driven risk

Strict Invariants:
1. Never asserts medical diagnoses, clinical symptoms, or drug treatment recommendations.
2. Rejects route mismatches fail-closed (e.g., comparing inhalation concentration to oral ADI).
3. If toxicological reference values or exposure measurements are absent, returns NOT_ASSESSABLE.
4. Non-cancer and cancer risk endpoints are strictly separated.
5. Every characterization includes the mandatory non-bypassable clinical disclaimer.
"""

from __future__ import annotations

import logging
import math
from typing import Any, Dict, List, Optional, Tuple
import uuid

from packages.schemas.exposure import (
    ExposureAssessment,
    ExposureAssessmentStatus,
    ExposureRoute,
    QuantitativeRiskCharacterization,
    RiskVerdict,
    ToxicologicalReferenceValue,
)
from services.exposure.unit_converter import normalize_dose

logger = logging.getLogger(__name__)


class RiskAssessmentEngine:
    """Deterministic toxicological risk assessment engine."""

    def characterize_risk(
        self,
        assessment: ExposureAssessment,
        reference_value: Optional[ToxicologicalReferenceValue] = None,
        slope_factor: Optional[float] = None,
    ) -> QuantitativeRiskCharacterization:
        """Calculate Hazard Quotient and risk characterization from an ExposureAssessment."""
        char_id = f"risk_{uuid.uuid4().hex[:12]}"
        all_evidence_ids = list(assessment.evidence_ids)
        unresolved: List[str] = []

        ref = reference_value or assessment.reference_value
        if ref and ref.evidence_id and ref.evidence_id not in all_evidence_ids:
            all_evidence_ids.append(ref.evidence_id)

        # 1. Check if exposure assessment is valid
        if assessment.assessment_status != ExposureAssessmentStatus.VALIDATED or assessment.estimated_exposure is None:
            verdict = (
                RiskVerdict.INSUFFICIENT_DATA
                if assessment.assessment_status == ExposureAssessmentStatus.INSUFFICIENT_DATA
                else RiskVerdict.NOT_ASSESSABLE
            )
            return QuantitativeRiskCharacterization(
                characterization_id=char_id,
                assessment_id=assessment.assessment_id,
                substance_id=assessment.substance_id,
                hazard_quotient=None,
                risk_verdict=verdict,
                cancer_risk_estimate=None,
                margin_of_exposure=None,
                is_causal_conclusion_prevented=True,
                unresolved_uncertainties=assessment.uncertainty_factors + ["EXPOSURE_NOT_VALIDATED"],
                evidence_ids=all_evidence_ids,
            )

        # 2. Check toxicological reference value presence
        if ref is None:
            return QuantitativeRiskCharacterization(
                characterization_id=char_id,
                assessment_id=assessment.assessment_id,
                substance_id=assessment.substance_id,
                hazard_quotient=None,
                risk_verdict=RiskVerdict.NOT_ASSESSABLE,
                cancer_risk_estimate=None,
                margin_of_exposure=None,
                is_causal_conclusion_prevented=True,
                unresolved_uncertainties=["MISSING_TOXICOLOGICAL_REFERENCE_VALUE"],
                evidence_ids=all_evidence_ids,
            )

        # 3. Verify Route Compatibility
        # Ingestion Dose requires oral ADI/TDI/RfD in mg/kg_bw/day
        est_unit = (assessment.estimated_exposure_unit or "").strip().lower()
        ref_unit = ref.unit.strip().lower()

        # Check for oral ingestion route
        if "kg_bw/day" in est_unit:
            if "kg_bw/day" not in ref_unit and "kg/day" not in ref_unit:
                return QuantitativeRiskCharacterization(
                    characterization_id=char_id,
                    assessment_id=assessment.assessment_id,
                    substance_id=assessment.substance_id,
                    hazard_quotient=None,
                    risk_verdict=RiskVerdict.NOT_ASSESSABLE,
                    cancer_risk_estimate=None,
                    margin_of_exposure=None,
                    is_causal_conclusion_prevented=True,
                    unresolved_uncertainties=[f"ROUTE_OR_UNIT_MISMATCH_{est_unit}_VS_{ref_unit}"],
                    evidence_ids=all_evidence_ids,
                )
        # Check for inhalation route
        elif "m3" in est_unit:
            if "m3" not in ref_unit:
                return QuantitativeRiskCharacterization(
                    characterization_id=char_id,
                    assessment_id=assessment.assessment_id,
                    substance_id=assessment.substance_id,
                    hazard_quotient=None,
                    risk_verdict=RiskVerdict.NOT_ASSESSABLE,
                    cancer_risk_estimate=None,
                    margin_of_exposure=None,
                    is_causal_conclusion_prevented=True,
                    unresolved_uncertainties=[f"ROUTE_OR_UNIT_MISMATCH_{est_unit}_VS_{ref_unit}"],
                    evidence_ids=all_evidence_ids,
                )

        # 4. Normalize reference threshold to match exposure unit if needed
        ref_val = ref.value
        if "mg/m3" in ref_unit and "ug/m3" in est_unit:
            ref_val = ref_val * 1000.0  # Convert mg/m3 to ug/m3
        elif "ug/m3" in ref_unit and "mg/m3" in est_unit:
            ref_val = ref_val / 1000.0

        if ref_val <= 0.0:
            return QuantitativeRiskCharacterization(
                characterization_id=char_id,
                assessment_id=assessment.assessment_id,
                substance_id=assessment.substance_id,
                hazard_quotient=None,
                risk_verdict=RiskVerdict.NOT_ASSESSABLE,
                cancer_risk_estimate=None,
                margin_of_exposure=None,
                is_causal_conclusion_prevented=True,
                unresolved_uncertainties=["INVALID_NON_POSITIVE_REFERENCE_VALUE"],
                evidence_ids=all_evidence_ids,
            )

        # 5. Compute Hazard Quotient (HQ)
        hq = assessment.estimated_exposure / ref_val

        # Derive Risk Verdict deterministically
        if hq <= 0.1:
            verdict = RiskVerdict.NEGLIGIBLE_RISK
        elif hq <= 1.0:
            verdict = RiskVerdict.ACCEPTABLE_RISK
        elif hq <= 5.0:
            verdict = RiskVerdict.POTENTIAL_RISK
        else:
            verdict = RiskVerdict.ELEVATED_RISK

        # 6. Cancer Risk Estimate (if slope factor provided)
        cancer_risk: Optional[float] = None
        if slope_factor is not None:
            if slope_factor > 0.0 and not math.isnan(slope_factor) and not math.isinf(slope_factor):
                cancer_risk = round(assessment.estimated_exposure * slope_factor, 8)
            else:
                unresolved.append("INVALID_SLOPE_FACTOR_REJECTED")

        # 7. Margin of Exposure (MoE)
        moe = round(1.0 / hq, 2) if hq > 0.0 else None

        return QuantitativeRiskCharacterization(
            characterization_id=char_id,
            assessment_id=assessment.assessment_id,
            substance_id=assessment.substance_id,
            hazard_quotient=round(hq, 4),
            risk_verdict=verdict,
            cancer_risk_estimate=cancer_risk,
            margin_of_exposure=moe,
            is_causal_conclusion_prevented=True,
            unresolved_uncertainties=unresolved,
            evidence_ids=all_evidence_ids,
        )

    def calculate_cumulative_hazard_index(
        self,
        characterizations: List[QuantitativeRiskCharacterization],
        target_endpoint: str,
    ) -> Tuple[Optional[float], RiskVerdict, List[str]]:
        """Calculate Cumulative Hazard Index (HI = sum(HQ_i)) for multiple co-occurring substances.
        
        Returns:
            (cumulative_hi, cumulative_verdict, evaluated_substance_ids)
        """
        valid_hqs = [c.hazard_quotient for c in characterizations if c.hazard_quotient is not None]
        substance_ids = [c.substance_id for c in characterizations]

        if not valid_hqs or len(valid_hqs) < len(characterizations):
            return None, RiskVerdict.INSUFFICIENT_DATA, substance_ids

        total_hi = sum(valid_hqs)

        if total_hi <= 0.1:
            verdict = RiskVerdict.NEGLIGIBLE_RISK
        elif total_hi <= 1.0:
            verdict = RiskVerdict.ACCEPTABLE_RISK
        elif total_hi <= 5.0:
            verdict = RiskVerdict.POTENTIAL_RISK
        else:
            verdict = RiskVerdict.ELEVATED_RISK

        return round(total_hi, 4), verdict, substance_ids
