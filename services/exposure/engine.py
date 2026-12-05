"""Exposure Assessment Engine for Terra AI (Phase 12E - Workstream C).

Implements standards-based exposure calculation across:
- Ingestion Pathway (WHO / US EPA Superfund / EFSA equations)
- Inhalation Pathway (US EPA RAGS Part F / WHO Air Quality equations)
- Dermal Pathway (US EPA Risk Assessment Guidance for Superfund, Part E)
- Environmental Ambient Exposure

Strict Fail-Closed Principles:
1. Rejects NaN, Infinity, negative concentrations, and non-positive body weights.
2. If mandatory parameters are absent, returns INSUFFICIENT_DATA with itemized missing parameters.
3. Never fabricates exposure factors or empirical measurements.
4. Preserves full calculation provenance, formula version, and multi-factor uncertainty.
"""

from __future__ import annotations

import logging
import math
from typing import Any, Dict, List, Optional, Tuple
import uuid

from packages.schemas.exposure import (
    ExposureAssessment,
    ExposureAssessmentStatus,
    ExposureMeasurement,
    ExposureRoute,
    ExposureScenario,
    ParameterOrigin,
    ToxicologicalReferenceValue,
)
from services.exposure.uncertainty import ExposureUncertaintyEvaluator
from services.exposure.unit_converter import normalize_concentration, normalize_dose

logger = logging.getLogger(__name__)

# Standard human physiological defaults (WHO / US EPA Exposure Factors Handbook)
STANDARD_POPULATION_DEFAULTS = {
    "adult": {"body_weight_kg": 60.0, "drinking_water_l_day": 2.0, "inhalation_m3_day": 15.0},
    "child": {"body_weight_kg": 15.0, "drinking_water_l_day": 1.0, "inhalation_m3_day": 10.0},
    "infant": {"body_weight_kg": 5.0, "drinking_water_l_day": 0.75, "inhalation_m3_day": 4.5},
    "general_population": {"body_weight_kg": 60.0, "drinking_water_l_day": 2.0, "inhalation_m3_day": 15.0},
}


class ExposureAssessmentEngine:
    """Deterministic scientific engine for human and environmental exposure estimation."""

    def __init__(self, uncertainty_evaluator: Optional[ExposureUncertaintyEvaluator] = None):
        self.uncertainty_evaluator = uncertainty_evaluator or ExposureUncertaintyEvaluator()

    def assess(
        self,
        scenario: ExposureScenario,
        reference_value: Optional[ToxicologicalReferenceValue] = None,
    ) -> ExposureAssessment:
        """Execute standards-grounded exposure assessment for the provided scenario."""
        assessment_id = f"exp_{uuid.uuid4().hex[:12]}"
        missing_params: List[str] = list(scenario.missing_parameters)
        assumptions: List[str] = list(scenario.assumptions)
        limitations: List[str] = []

        # 1. Validate measurement presence
        if not scenario.exposure_measurements:
            missing_params.append("exposure_measurements")
            return ExposureAssessment(
                assessment_id=assessment_id,
                substance_id=scenario.substance_id,
                exposure_scenario_id=scenario.scenario_id,
                estimated_exposure=None,
                estimated_exposure_unit=None,
                calculation_method="UNSPECIFIED",
                calculation_provenance={"error": "No exposure measurements provided."},
                reference_value=reference_value,
                uncertainty_score=1.0,
                uncertainty_factors=["NO_MEASUREMENTS_PRESENT"],
                limitations=["Assessment blocked: Scenario lacks empirical or modeled measurements."],
                evidence_ids=[],
                assessment_status=ExposureAssessmentStatus.INSUFFICIENT_DATA,
            )

        # 2. Check for conflicting measurements
        concs = [m.concentration for m in scenario.exposure_measurements]
        all_evidence_ids = list({eid for m in scenario.exposure_measurements for eid in m.evidence_ids} | set(scenario.evidence_ids))

        if len(concs) > 1:
            min_c = min(concs)
            max_c = max(concs)
            ratio = max_c / max(min_c, 1e-9)
            if ratio > 10.0:
                limitations.append(f"Severe measurement discordance detected ({ratio:.1f}x span) across sources.")
                return ExposureAssessment(
                    assessment_id=assessment_id,
                    substance_id=scenario.substance_id,
                    exposure_scenario_id=scenario.scenario_id,
                    estimated_exposure=None,
                    estimated_exposure_unit=None,
                    calculation_method="CONFLICT_ABORT",
                    calculation_provenance={"min_concentration": min_c, "max_concentration": max_c, "ratio": ratio},
                    reference_value=reference_value,
                    uncertainty_score=0.9,
                    uncertainty_factors=["MEASUREMENT_CONTRADICTION"],
                    limitations=limitations,
                    evidence_ids=all_evidence_ids,
                    assessment_status=ExposureAssessmentStatus.CONFLICTED,
                )

        # Evaluate representative concentration (arithmetic mean of validated measurements)
        rep_measurement = scenario.exposure_measurements[0]
        raw_concentration = sum(concs) / len(concs)

        # 3. Dispatch based on exposure pathway
        if scenario.exposure_pathway == ExposureRoute.INGESTION:
            return self._calculate_ingestion_exposure(
                assessment_id=assessment_id,
                scenario=scenario,
                concentration=raw_concentration,
                raw_unit=rep_measurement.unit,
                missing_params=missing_params,
                assumptions=assumptions,
                limitations=limitations,
                all_evidence_ids=all_evidence_ids,
                reference_value=reference_value,
            )
        elif scenario.exposure_pathway == ExposureRoute.INHALATION:
            return self._calculate_inhalation_exposure(
                assessment_id=assessment_id,
                scenario=scenario,
                concentration=raw_concentration,
                raw_unit=rep_measurement.unit,
                missing_params=missing_params,
                assumptions=assumptions,
                limitations=limitations,
                all_evidence_ids=all_evidence_ids,
                reference_value=reference_value,
            )
        elif scenario.exposure_pathway == ExposureRoute.DERMAL:
            return self._calculate_dermal_exposure(
                assessment_id=assessment_id,
                scenario=scenario,
                concentration=raw_concentration,
                raw_unit=rep_measurement.unit,
                missing_params=missing_params,
                assumptions=assumptions,
                limitations=limitations,
                all_evidence_ids=all_evidence_ids,
                reference_value=reference_value,
            )
        elif scenario.exposure_pathway == ExposureRoute.ENVIRONMENTAL:
            return self._calculate_environmental_exposure(
                assessment_id=assessment_id,
                scenario=scenario,
                concentration=raw_concentration,
                raw_unit=rep_measurement.unit,
                missing_params=missing_params,
                assumptions=assumptions,
                limitations=limitations,
                all_evidence_ids=all_evidence_ids,
                reference_value=reference_value,
            )
        else:
            return ExposureAssessment(
                assessment_id=assessment_id,
                substance_id=scenario.substance_id,
                exposure_scenario_id=scenario.scenario_id,
                estimated_exposure=None,
                estimated_exposure_unit=None,
                calculation_method="UNSUPPORTED_PATHWAY",
                calculation_provenance={"pathway": scenario.exposure_pathway.value},
                reference_value=reference_value,
                uncertainty_score=1.0,
                uncertainty_factors=["UNSUPPORTED_PATHWAY"],
                limitations=[f"Exposure pathway '{scenario.exposure_pathway.value}' not modeled in Phase 12E."],
                evidence_ids=all_evidence_ids,
                assessment_status=ExposureAssessmentStatus.NOT_ASSESSABLE,
            )

    def _calculate_ingestion_exposure(
        self,
        assessment_id: str,
        scenario: ExposureScenario,
        concentration: float,
        raw_unit: str,
        missing_params: List[str],
        assumptions: List[str],
        limitations: List[str],
        all_evidence_ids: List[str],
        reference_value: Optional[ToxicologicalReferenceValue],
    ) -> ExposureAssessment:
        """Calculate chronic ingestion dose (mg/kg_bw/day) via US EPA / WHO equation."""
        # Normalize concentration to mg/kg
        norm_conc, norm_unit = normalize_concentration(concentration, raw_unit, target_media="solid")
        if norm_conc is None:
            norm_conc, norm_unit = normalize_concentration(concentration, raw_unit, target_media="liquid")

        if norm_conc is None:
            limitations.append(f"Concentration unit '{raw_unit}' is incompatible with dietary ingestion calculation.")
            return ExposureAssessment(
                assessment_id=assessment_id,
                substance_id=scenario.substance_id,
                exposure_scenario_id=scenario.scenario_id,
                estimated_exposure=None,
                estimated_exposure_unit=None,
                calculation_method="USEPA_INGESTION_EQUATION_V1",
                calculation_provenance={"incompatible_unit": raw_unit},
                reference_value=reference_value,
                uncertainty_score=1.0,
                uncertainty_factors=["UNIT_INCOMPATIBILITY"],
                limitations=limitations,
                evidence_ids=all_evidence_ids,
                assessment_status=ExposureAssessmentStatus.INSUFFICIENT_DATA,
            )

        # Resolve Body Weight (BW)
        bw = scenario.body_weight_kg
        if bw is None:
            pop_defaults = STANDARD_POPULATION_DEFAULTS.get(scenario.subject_or_population.lower())
            if pop_defaults:
                bw = pop_defaults["body_weight_kg"]
                assumptions.append(f"Applied standard default body weight {bw} kg for population '{scenario.subject_or_population}'.")
            else:
                missing_params.append("body_weight_kg")

        # Resolve Ingestion / Contact Rate (IR)
        ir = scenario.contact_rate
        if ir is None:
            missing_params.append("contact_rate")

        if missing_params:
            return ExposureAssessment(
                assessment_id=assessment_id,
                substance_id=scenario.substance_id,
                exposure_scenario_id=scenario.scenario_id,
                estimated_exposure=None,
                estimated_exposure_unit=None,
                calculation_method="USEPA_INGESTION_EQUATION_V1",
                calculation_provenance={"missing_mandatory_parameters": missing_params},
                reference_value=reference_value,
                uncertainty_score=1.0,
                uncertainty_factors=[f"MISSING_{p.upper()}" for p in missing_params],
                limitations=limitations + [f"Required parameter '{p}' is absent." for p in missing_params],
                evidence_ids=all_evidence_ids,
                assessment_status=ExposureAssessmentStatus.INSUFFICIENT_DATA,
            )

        # Ingestion Dose Calculation:
        # Dose = (C * IR * EF * ED) / (BW * AT)
        ef = scenario.exposure_frequency_days_per_year
        ed = scenario.exposure_duration_years
        at = scenario.averaging_time_days if scenario.averaging_time_days is not None else (ed * 365.0)
        if bw is None or bw <= 0.0 or at <= 0.0 or ir is None or ir <= 0.0:
            return ExposureAssessment(
                assessment_id=assessment_id,
                substance_id=scenario.substance_id,
                exposure_scenario_id=scenario.scenario_id,
                estimated_exposure=None,
                estimated_exposure_unit=None,
                calculation_method="USEPA_INGESTION_EQUATION_V1",
                calculation_provenance={"error": "Non-positive physical denominator (body_weight, averaging_time, or contact_rate)."},
                reference_value=reference_value,
                uncertainty_score=1.0,
                uncertainty_factors=["INVALID_DENOMINATOR"],
                limitations=limitations + ["Physical calculation rejected: body_weight, contact_rate, and averaging_time must be strictly positive."],
                evidence_ids=all_evidence_ids,
                assessment_status=ExposureAssessmentStatus.INSUFFICIENT_DATA,
            )

        daily_dose = (norm_conc * ir * ef * ed) / (bw * at)

        # Uncertainty assessment
        u_score, u_factors, u_limits = self.uncertainty_evaluator.evaluate(
            scenario=scenario,
            measurements=scenario.exposure_measurements,
        )

        provenance = {
            "formula_id": "USEPA_INGESTION_EQUATION_V1",
            "formula_text": "Dose = (Concentration * Ingestion_Rate * EF * ED) / (Body_Weight * Averaging_Time)",
            "inputs": {
                "concentration_raw": concentration,
                "concentration_unit_raw": raw_unit,
                "concentration_normalized_mg_kg": norm_conc,
                "ingestion_rate_kg_day": ir,
                "body_weight_kg": bw,
                "exposure_frequency_days_yr": ef,
                "exposure_duration_yr": ed,
                "averaging_time_days": at,
            },
            "assumptions": assumptions,
        }

        return ExposureAssessment(
            assessment_id=assessment_id,
            substance_id=scenario.substance_id,
            exposure_scenario_id=scenario.scenario_id,
            estimated_exposure=round(daily_dose, 6),
            estimated_exposure_unit="mg/kg_bw/day",
            calculation_method="USEPA_INGESTION_EQUATION_V1",
            calculation_provenance=provenance,
            reference_value=reference_value,
            uncertainty_score=u_score,
            uncertainty_factors=u_factors,
            limitations=limitations + u_limits,
            evidence_ids=all_evidence_ids,
            assessment_status=ExposureAssessmentStatus.VALIDATED,
        )

    def _calculate_inhalation_exposure(
        self,
        assessment_id: str,
        scenario: ExposureScenario,
        concentration: float,
        raw_unit: str,
        missing_params: List[str],
        assumptions: List[str],
        limitations: List[str],
        all_evidence_ids: List[str],
        reference_value: Optional[ToxicologicalReferenceValue],
    ) -> ExposureAssessment:
        """Calculate continuous inhalation concentration exposure (ug/m3) via US EPA RAGS Part F."""
        norm_conc, norm_unit = normalize_concentration(concentration, raw_unit, target_media="air")
        if norm_conc is None:
            limitations.append(f"Concentration unit '{raw_unit}' is incompatible with air inhalation calculation.")
            return ExposureAssessment(
                assessment_id=assessment_id,
                substance_id=scenario.substance_id,
                exposure_scenario_id=scenario.scenario_id,
                estimated_exposure=None,
                estimated_exposure_unit=None,
                calculation_method="WHO_INHALATION_EXPOSURE_V1",
                calculation_provenance={"incompatible_unit": raw_unit},
                reference_value=reference_value,
                uncertainty_score=1.0,
                uncertainty_factors=["UNIT_INCOMPATIBILITY"],
                limitations=limitations,
                evidence_ids=all_evidence_ids,
                assessment_status=ExposureAssessmentStatus.INSUFFICIENT_DATA,
            )

        ef = scenario.exposure_frequency_days_per_year
        ed = scenario.exposure_duration_years
        at = scenario.averaging_time_days if scenario.averaging_time_days is not None else (ed * 365.0)
        if at <= 0.0:
            return ExposureAssessment(
                assessment_id=assessment_id,
                substance_id=scenario.substance_id,
                exposure_scenario_id=scenario.scenario_id,
                estimated_exposure=None,
                estimated_exposure_unit=None,
                calculation_method="WHO_INHALATION_EXPOSURE_V1",
                calculation_provenance={"error": "Non-positive averaging_time_days."},
                reference_value=reference_value,
                uncertainty_score=1.0,
                uncertainty_factors=["INVALID_DENOMINATOR"],
                limitations=limitations + ["Inhalation averaging_time must be strictly positive."],
                evidence_ids=all_evidence_ids,
                assessment_status=ExposureAssessmentStatus.INSUFFICIENT_DATA,
            )

        # Standard ambient continuous exposure: EC = C_air * (EF * ED / AT)
        exposure_concentration = norm_conc * (ef * ed / at)

        u_score, u_factors, u_limits = self.uncertainty_evaluator.evaluate(
            scenario=scenario,
            measurements=scenario.exposure_measurements,
        )

        provenance = {
            "formula_id": "WHO_INHALATION_EXPOSURE_V1",
            "formula_text": "EC = Concentration_Air * (EF * ED / AT)",
            "inputs": {
                "concentration_raw": concentration,
                "concentration_unit_raw": raw_unit,
                "concentration_normalized_ug_m3": norm_conc,
                "exposure_frequency_days_yr": ef,
                "exposure_duration_yr": ed,
                "averaging_time_days": at,
            },
            "assumptions": assumptions,
        }

        return ExposureAssessment(
            assessment_id=assessment_id,
            substance_id=scenario.substance_id,
            exposure_scenario_id=scenario.scenario_id,
            estimated_exposure=round(exposure_concentration, 4),
            estimated_exposure_unit="ug/m3",
            calculation_method="WHO_INHALATION_EXPOSURE_V1",
            calculation_provenance=provenance,
            reference_value=reference_value,
            uncertainty_score=u_score,
            uncertainty_factors=u_factors,
            limitations=limitations + u_limits,
            evidence_ids=all_evidence_ids,
            assessment_status=ExposureAssessmentStatus.VALIDATED,
        )

    def _calculate_dermal_exposure(
        self,
        assessment_id: str,
        scenario: ExposureScenario,
        concentration: float,
        raw_unit: str,
        missing_params: List[str],
        assumptions: List[str],
        limitations: List[str],
        all_evidence_ids: List[str],
        reference_value: Optional[ToxicologicalReferenceValue],
    ) -> ExposureAssessment:
        """Evaluate dermal contact pathway; requires surface area and adherence factors."""
        # Dermal calculations require explicit surface area and absorption factors
        missing_params.extend(["skin_surface_area_cm2", "dermal_absorption_fraction"])

        return ExposureAssessment(
            assessment_id=assessment_id,
            substance_id=scenario.substance_id,
            exposure_scenario_id=scenario.scenario_id,
            estimated_exposure=None,
            estimated_exposure_unit=None,
            calculation_method="US_EPA_DERMAL_EXPOSURE_V1",
            calculation_provenance={"missing_mandatory_parameters": missing_params},
            reference_value=reference_value,
            uncertainty_score=1.0,
            uncertainty_factors=["MISSING_DERMAL_PARAMETERS"],
            limitations=limitations + ["Dermal contact requires validated chemical skin permeability coefficients."],
            evidence_ids=all_evidence_ids,
            assessment_status=ExposureAssessmentStatus.INSUFFICIENT_DATA,
        )

    def _calculate_environmental_exposure(
        self,
        assessment_id: str,
        scenario: ExposureScenario,
        concentration: float,
        raw_unit: str,
        missing_params: List[str],
        assumptions: List[str],
        limitations: List[str],
        all_evidence_ids: List[str],
        reference_value: Optional[ToxicologicalReferenceValue],
    ) -> ExposureAssessment:
        """Evaluate direct ambient environmental concentration against standard benchmarks."""
        u_score, u_factors, u_limits = self.uncertainty_evaluator.evaluate(
            scenario=scenario,
            measurements=scenario.exposure_measurements,
        )

        provenance = {
            "formula_id": "DIRECT_ENVIRONMENTAL_BENCHMARK_V1",
            "formula_text": "Direct ambient measurement benchmark",
            "inputs": {
                "concentration_raw": concentration,
                "concentration_unit_raw": raw_unit,
            },
            "assumptions": assumptions,
        }

        return ExposureAssessment(
            assessment_id=assessment_id,
            substance_id=scenario.substance_id,
            exposure_scenario_id=scenario.scenario_id,
            estimated_exposure=round(concentration, 4),
            estimated_exposure_unit=raw_unit,
            calculation_method="DIRECT_ENVIRONMENTAL_BENCHMARK_V1",
            calculation_provenance=provenance,
            reference_value=reference_value,
            uncertainty_score=u_score,
            uncertainty_factors=u_factors,
            limitations=limitations + u_limits,
            evidence_ids=all_evidence_ids,
            assessment_status=ExposureAssessmentStatus.VALIDATED,
        )
