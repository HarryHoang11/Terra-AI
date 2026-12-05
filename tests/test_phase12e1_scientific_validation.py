"""
Phase 12E.1 Independent Scientific Validation Test Suite.

Executes rigorous independent validation using Python's decimal.Decimal
to verify scientific calculations without copying production code line-for-line:
1. Oral Ingestion Average Daily Dose (ADD)
2. Inhalation Exposure Concentration (EC)
3. Dermal Pathway Fail-Closed Policy
4. Hazard Quotient (HQ) and Hazard Index (HI)
5. Intrinsic Hazard Identification vs Exposure Risk Decoupling
6. Route Compatibility Bounds
7. Unit Normalization & Parameter Origin Uncertainty Propagation
"""

from decimal import Decimal, ROUND_HALF_UP
import math
import pytest
from packages.schemas.domain import DomainID
from packages.schemas.exposure import (
    ExposureAssessment,
    ExposureAssessmentStatus,
    ExposureDurationType,
    ExposureMeasurement,
    ExposureRoute,
    ExposureScenario,
    ParameterOrigin,
    QuantitativeRiskCharacterization,
    RiskVerdict,
    ToxicologicalReferenceValue,
)
from services.exposure.engine import ExposureAssessmentEngine
from services.exposure.risk_engine import RiskAssessmentEngine
from services.exposure.uncertainty import ExposureUncertaintyEvaluator
from services.exposure.unit_converter import normalize_concentration, normalize_dose


def independent_reference_ingestion_dose(
    conc_mg_per_unit: Decimal,
    intake_rate: Decimal,
    exposure_freq_days: Decimal,
    exposure_dur_years: Decimal,
    body_weight_kg: Decimal,
    averaging_time_days: Decimal,
) -> Decimal:
    """Independent reference calculation for ingestion intake dose using Decimal arithmetic."""
    numerator = conc_mg_per_unit * intake_rate * exposure_freq_days * exposure_dur_years
    denominator = body_weight_kg * averaging_time_days
    return (numerator / denominator).quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)


def independent_reference_inhalation_ec(
    c_air_ug_per_m3: Decimal,
    exposure_freq_days: Decimal,
    exposure_dur_years: Decimal,
    averaging_time_days: Decimal,
) -> Decimal:
    """Independent reference calculation for inhalation concentration using Decimal arithmetic.
    Formula: EC = C_air * (EF * ED / AT)
    """
    fraction = (exposure_freq_days * exposure_dur_years) / averaging_time_days
    return (c_air_ug_per_m3 * fraction).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)


class TestScientificIngestionCalculations:
    def test_standard_adult_ingestion_decimal_precision(self):
        """Verify ingestion dose against independent Decimal calculation:
        C = 150 mg/L, IR = 0.5 L/day, EF = 350, ED = 1 yr, BW = 60 kg, AT = 350 days
        Independent Decimal: (150 * 0.5 * 350 * 1) / (60 * 350) = 75 / 60 = 1.250000 mg/kg_bw/day
        """
        ref_val = independent_reference_ingestion_dose(
            conc_mg_per_unit=Decimal("150.0"),
            intake_rate=Decimal("0.5"),
            exposure_freq_days=Decimal("350"),
            exposure_dur_years=Decimal("1"),
            body_weight_kg=Decimal("60.0"),
            averaging_time_days=Decimal("350"),
        )
        assert ref_val == Decimal("1.250000")

        scenario = ExposureScenario(
            scenario_id="sc_ingest_dec",
            subject_or_population="adult",
            substance_id="sub_e211",
            exposure_pathway=ExposureRoute.INGESTION,
            exposure_measurements=[
                ExposureMeasurement(
                    measurement_id="m_01",
                    substance_id="sub_e211",
                    concentration=150.0,
                    unit="mg/L",
                    exposure_route=ExposureRoute.INGESTION,
                    origin=ParameterOrigin.MEASURED,
                )
            ],
            body_weight_kg=60.0,
            contact_rate=0.5,
            contact_rate_unit="L/day",
            exposure_frequency_days_per_year=350.0,
            exposure_duration_years=1.0,
            averaging_time_days=350.0,
        )

        engine = ExposureAssessmentEngine()
        assessment = engine.assess(scenario)

        assert assessment.assessment_status == ExposureAssessmentStatus.VALIDATED
        assert math.isclose(assessment.estimated_exposure, float(ref_val), rel_tol=1e-5)

    def test_child_heavy_metal_ingestion_boundary(self):
        """Verify child (BW = 15 kg) lead exposure in solid food:
        C = 0.8 mg/kg, IR = 0.05 kg/day, EF = 365, ED = 1 yr, BW = 15 kg, AT = 365 days
        Independent Decimal: (0.8 * 0.05 * 365 * 1) / (15 * 365) = 0.04 / 15 = 0.002667 mg/kg_bw/day
        """
        ref_val = independent_reference_ingestion_dose(
            conc_mg_per_unit=Decimal("0.8"),
            intake_rate=Decimal("0.05"),
            exposure_freq_days=Decimal("365"),
            exposure_dur_years=Decimal("1"),
            body_weight_kg=Decimal("15.0"),
            averaging_time_days=Decimal("365"),
        )
        assert ref_val == Decimal("0.002667")

        scenario = ExposureScenario(
            scenario_id="sc_child_pb",
            subject_or_population="child",
            substance_id="sub_lead",
            exposure_pathway=ExposureRoute.INGESTION,
            exposure_measurements=[
                ExposureMeasurement(
                    measurement_id="m_pb",
                    substance_id="sub_lead",
                    concentration=0.8,
                    unit="mg/kg",
                    exposure_route=ExposureRoute.INGESTION,
                    origin=ParameterOrigin.MEASURED,
                )
            ],
            body_weight_kg=15.0,
            contact_rate=0.05,
            contact_rate_unit="kg/day",
            exposure_frequency_days_per_year=365.0,
            exposure_duration_years=1.0,
            averaging_time_days=365.0,
        )

        engine = ExposureAssessmentEngine()
        assessment = engine.assess(scenario)

        assert assessment.assessment_status == ExposureAssessmentStatus.VALIDATED
        assert math.isclose(assessment.estimated_exposure, float(ref_val), rel_tol=1e-4)


class TestScientificInhalationCalculations:
    def test_occupational_inhalation_concentration_decimal(self):
        """Verify subchronic occupational inhalation:
        C_air = 25.0 ug/m3, EF = 250 days/yr, ED = 2 yrs, AT = 2 * 365 = 730 days
        Independent Decimal: 25.0 * (250 * 2 / 730) = 25.0 * (500 / 730) = 17.1233 ug/m3
        """
        ref_ec = independent_reference_inhalation_ec(
            c_air_ug_per_m3=Decimal("25.0"),
            exposure_freq_days=Decimal("250.0"),
            exposure_dur_years=Decimal("2.0"),
            averaging_time_days=Decimal("730.0"),
        )
        assert ref_ec == Decimal("17.1233")

        scenario = ExposureScenario(
            scenario_id="sc_worker_inhale",
            subject_or_population="worker",
            substance_id="sub_voc",
            exposure_pathway=ExposureRoute.INHALATION,
            exposure_measurements=[
                ExposureMeasurement(
                    measurement_id="m_voc",
                    substance_id="sub_voc",
                    concentration=25.0,
                    unit="ug/m3",
                    exposure_route=ExposureRoute.INHALATION,
                    origin=ParameterOrigin.MEASURED,
                )
            ],
            exposure_frequency_days_per_year=250.0,
            exposure_duration_years=2.0,
            averaging_time_days=2.0 * 365.0,
        )

        engine = ExposureAssessmentEngine()
        assessment = engine.assess(scenario)

        assert assessment.assessment_status == ExposureAssessmentStatus.VALIDATED
        assert math.isclose(assessment.estimated_exposure, float(ref_ec), rel_tol=1e-4)


class TestDermalFailClosedScientificBoundary:
    def test_dermal_strictly_fails_closed_without_absorption_constants(self):
        """Chemical skin absorption requires validated permeability coefficients (Kp).
        The engine must refuse to fabricate Kp or substitute oral absorption factors.
        """
        scenario = ExposureScenario(
            scenario_id="sc_dermal_test",
            subject_or_population="adult",
            substance_id="sub_pesticide",
            exposure_pathway=ExposureRoute.DERMAL,
            exposure_measurements=[
                ExposureMeasurement(
                    measurement_id="m_pest",
                    substance_id="sub_pesticide",
                    concentration=5.0,
                    unit="mg/kg",
                    exposure_route=ExposureRoute.DERMAL,
                    origin=ParameterOrigin.MEASURED,
                )
            ],
            body_weight_kg=60.0,
        )

        engine = ExposureAssessmentEngine()
        assessment = engine.assess(scenario)

        assert assessment.assessment_status == ExposureAssessmentStatus.INSUFFICIENT_DATA
        assert assessment.estimated_exposure is None
        assert any("permeability" in lim.lower() for lim in assessment.limitations)


class TestHazardVsExposureRiskDecoupling:
    def test_high_hazard_chemical_with_negligible_exposure_is_acceptable(self):
        """Fundamental Toxicological Invariant:
        Hazard (intrinsic toxicity) does NOT equal Risk (empirical exposure * toxicity).
        A Group 1 Carcinogen (e.g., Arsenic) at negligible exposure (HQ <= 0.1) MUST yield NEGLIGIBLE_RISK.
        """
        # Exposure = 0.00001 mg/kg_bw/day, Oral RfD = 0.0003 mg/kg_bw/day
        # HQ = 0.00001 / 0.0003 = 0.0333 <= 0.1 -> NEGLIGIBLE_RISK
        scenario = ExposureScenario(
            scenario_id="sc_trace_arsenic",
            subject_or_population="adult",
            substance_id="sub_arsenic",
            exposure_pathway=ExposureRoute.INGESTION,
            exposure_measurements=[
                ExposureMeasurement(
                    measurement_id="m_as_trace",
                    substance_id="sub_arsenic",
                    concentration=0.0012,
                    unit="mg/L",
                    exposure_route=ExposureRoute.INGESTION,
                    origin=ParameterOrigin.MEASURED,
                )
            ],
            body_weight_kg=60.0,
            contact_rate=0.5,
            contact_rate_unit="L/day",
        )
        # Exposure = (0.0012 * 0.5) / 60 = 0.00001 mg/kg_bw/day
        engine = ExposureAssessmentEngine()
        assessment = engine.assess(scenario)

        trv = ToxicologicalReferenceValue(
            reference_id="ref_arsenic_rfd",
            substance_id="sub_arsenic",
            value_type="RfD",
            value=0.0003,
            unit="mg/kg_bw/day",
            exposure_route=ExposureRoute.INGESTION,
            target_endpoint="skin_hyperpigmentation",
            uncertainty_factor=3.0,
            authoritative_source="US_EPA_IRIS",
            published_year=2021,
        )

        risk_engine = RiskAssessmentEngine()
        char = risk_engine.characterize_risk(assessment, trv)

        assert char.risk_verdict == RiskVerdict.NEGLIGIBLE_RISK
        assert math.isclose(char.hazard_quotient, 0.0333, rel_tol=1e-2)
        assert char.is_causal_conclusion_prevented is True
        assert "KHÔNG CUNG CẤP CHẨN ĐOÁN Y KHOA" in char.mandatory_disclaimer

    def test_route_mismatch_prevents_risk_characterization(self):
        """Inhalation RfC cannot be evaluated against an oral ingestion dose."""
        scenario = ExposureScenario(
            scenario_id="sc_oral_route",
            subject_or_population="adult",
            substance_id="sub_benzene",
            exposure_pathway=ExposureRoute.INGESTION,
            exposure_measurements=[
                ExposureMeasurement(
                    measurement_id="m_oral",
                    substance_id="sub_benzene",
                    concentration=10.0,
                    unit="mg/kg",
                    exposure_route=ExposureRoute.INGESTION,
                )
            ],
            body_weight_kg=60.0,
            contact_rate=0.1,
            contact_rate_unit="kg/day",
        )
        assessment = ExposureAssessmentEngine().assess(scenario)

        mismatched_trv = ToxicologicalReferenceValue(
            reference_id="ref_inhalation_rfc",
            substance_id="sub_benzene",
            value_type="RfC",
            value=30.0,
            unit="ug/m3",  # Inhalation unit
            exposure_route=ExposureRoute.INHALATION,
            target_endpoint="hematological",
            uncertainty_factor=300.0,
            authoritative_source="US_EPA",
            published_year=2022,
        )

        risk_engine = RiskAssessmentEngine()
        char = risk_engine.characterize_risk(assessment, mismatched_trv)

        assert char.risk_verdict == RiskVerdict.NOT_ASSESSABLE
        assert char.hazard_quotient is None
        assert any("MISMATCH" in u for u in char.unresolved_uncertainties)


class TestCumulativeHazardIndexValidation:
    def test_cumulative_hazard_index_endpoint_aggregation(self):
        """Cumulative HI = sum(HQ_i) across co-occurring substances affecting common endpoint."""
        risk_engine = RiskAssessmentEngine()

        c1 = QuantitativeRiskCharacterization(
            characterization_id="c_01",
            assessment_id="a_01",
            substance_id="sub_phthalate_dep",
            hazard_quotient=0.45,
            risk_verdict=RiskVerdict.ACCEPTABLE_RISK,
        )
        c2 = QuantitativeRiskCharacterization(
            characterization_id="c_02",
            assessment_id="a_02",
            substance_id="sub_phthalate_dehp",
            hazard_quotient=0.75,
            risk_verdict=RiskVerdict.ACCEPTABLE_RISK,
        )

        total_hi, verdict, subs = risk_engine.calculate_cumulative_hazard_index(
            characterizations=[c1, c2],
            target_endpoint="endocrine_disruption",
        )

        # HI = 0.45 + 0.75 = 1.20 -> POTENTIAL_RISK (> 1.0)
        assert math.isclose(total_hi, 1.20, rel_tol=1e-4)
        assert verdict == RiskVerdict.POTENTIAL_RISK
        assert len(subs) == 2


class TestUnitConversionAndUncertaintyTracking:
    def test_solid_unit_normalization(self):
        val, unit = normalize_concentration(500.0, "ug/kg", "solid")
        assert math.isclose(val, 0.5)
        assert unit == "mg/kg"

        val_ppm, unit_ppm = normalize_concentration(2.5, "ppm", "solid")
        assert math.isclose(val_ppm, 2.5)
        assert unit_ppm == "mg/kg"

    def test_liquid_unit_normalization(self):
        val, unit = normalize_concentration(1500.0, "ug/L", "liquid")
        assert math.isclose(val, 1.5)
        assert unit == "mg/L"

    def test_incompatible_unit_fails_closed(self):
        # Cannot convert ug/m3 in solid media
        val, unit = normalize_concentration(10.0, "ug/m3", "solid")
        assert val is None
        assert unit is None

    def test_uncertainty_score_reflects_parameter_origin(self):
        """Uncertainty evaluator penalizes DEFAULT_STANDARD and UNKNOWN higher than MEASURED."""
        evaluator = ExposureUncertaintyEvaluator()

        scenario = ExposureScenario(
            scenario_id="sc_meas",
            subject_or_population="adult",
            substance_id="sub_test",
            exposure_pathway=ExposureRoute.INGESTION,
            body_weight_kg=60.0,
            contact_rate=0.5,
        )
        meas_record = ExposureMeasurement(
            measurement_id="m_meas",
            substance_id="sub_test",
            concentration=10.0,
            unit="mg/kg",
            exposure_route=ExposureRoute.INGESTION,
            origin=ParameterOrigin.MEASURED,
        )
        u_score_meas, _, _ = evaluator.evaluate(scenario, [meas_record])

        meas_unk = ExposureMeasurement(
            measurement_id="m_unk",
            substance_id="sub_test",
            concentration=10.0,
            unit="mg/kg",
            exposure_route=ExposureRoute.INGESTION,
            origin=ParameterOrigin.UNKNOWN,
        )
        u_score_unk, _, _ = evaluator.evaluate(scenario, [meas_unk])

        # Measured data must produce lower uncertainty score than unknown data
        assert u_score_meas < u_score_unk
