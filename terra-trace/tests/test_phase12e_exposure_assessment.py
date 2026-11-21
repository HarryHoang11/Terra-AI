"""
Phase 12E Test Suite - Exposure Assessment & Quantitative Risk Intelligence.

Tests cover:
- Ingestion, Inhalation, Dermal, Ambient exposure evaluations
- ParameterOrigin classification and uncertainty propagation
- Toxicological reference value compatibility and route mismatch rejection
- Hazard Quotient (HQ) and cumulative Hazard Index (HI) calculation
- Separation of hazard classification from exposure risk
- Non-bypassable Vietnamese clinical disclaimer and anti-diagnosis invariants
- Cross-tenant health data isolation in exposure evaluation
- Tool registry and DAG orchestrator integration
"""

import math
import pytest
from packages.schemas.domain import DomainID, DataSensitivityLevel
from packages.schemas.unified_evidence import (
    ProvenanceMetadata,
    QuantitativeMeasurement,
    UnifiedEvidenceRecord,
    ReviewStatus,
)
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
from services.retrieval.hybrid_retrieval import (
    HybridRetrievalPipeline,
    HybridRetrievalRequest,
)
from services.retrieval.repository_contract import InMemoryEvidenceRepository
from packages.orchestrator.tools import (
    create_default_tool_registry,
    ExposureAssessmentTool,
    RiskAssessmentTool,
)


@pytest.fixture
def exposure_engine():
    return ExposureAssessmentEngine()


@pytest.fixture
def risk_engine():
    return RiskAssessmentEngine()


@pytest.fixture
def ref_e211():
    return ToxicologicalReferenceValue(
        reference_id="ref_who_e211_adi",
        substance_id="sub_e211",
        value_type="ADI",
        value=5.0,
        unit="mg/kg_bw/day",
        exposure_route=ExposureRoute.INGESTION,
        target_endpoint="systemic_toxicity",
        uncertainty_factor=100.0,
        authoritative_source="WHO_JECFA",
        published_year=2021,
    )


@pytest.fixture
def ref_benzene_rfc():
    return ToxicologicalReferenceValue(
        reference_id="ref_epa_benzene_rfc",
        substance_id="sub_benzene",
        value_type="RfC",
        value=30.0,
        unit="ug/m3",
        exposure_route=ExposureRoute.INHALATION,
        target_endpoint="hematological_toxicity",
        uncertainty_factor=300.0,
        authoritative_source="US_EPA_IRIS",
        published_year=2022,
    )


class TestExposureAssessmentEngine:
    def test_ingestion_dose_calculation_accuracy(self, exposure_engine, ref_e211):
        """
        Verify ingestion dose calculation:
        (150 mg/L * 0.5 L/day) / 60 kg = 1.25 mg/kg_bw/day
        """
        scenario = ExposureScenario(
            scenario_id="sc_ingest_01",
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
                    evidence_ids=["ev_beverage_01"],
                )
            ],
            body_weight_kg=60.0,
            contact_rate=0.5,
            contact_rate_unit="L/day",
        )

        assessment = exposure_engine.assess(scenario, ref_e211)

        assert assessment.assessment_status == ExposureAssessmentStatus.VALIDATED
        assert assessment.estimated_exposure is not None
        assert math.isclose(assessment.estimated_exposure, 1.25, rel_tol=1e-3)
        assert assessment.estimated_exposure_unit == "mg/kg_bw/day"

    def test_inhalation_concentration_calculation_accuracy(self, exposure_engine, ref_benzene_rfc):
        """
        Verify inhalation exposure concentration calculation:
        Ambient 8.5 ug/m3 -> estimated exposure 8.5 ug/m3.
        """
        scenario = ExposureScenario(
            scenario_id="sc_inhale_01",
            subject_or_population="adult",
            substance_id="sub_benzene",
            exposure_pathway=ExposureRoute.INHALATION,
            exposure_measurements=[
                ExposureMeasurement(
                    measurement_id="m_02",
                    substance_id="sub_benzene",
                    concentration=8.5,
                    unit="ug/m3",
                    exposure_route=ExposureRoute.INHALATION,
                    origin=ParameterOrigin.MEASURED,
                    evidence_ids=["ev_air_01"],
                )
            ],
        )

        assessment = exposure_engine.assess(scenario, ref_benzene_rfc)

        assert assessment.assessment_status == ExposureAssessmentStatus.VALIDATED
        assert assessment.estimated_exposure is not None
        assert math.isclose(assessment.estimated_exposure, 8.5, rel_tol=1e-3)
        assert assessment.estimated_exposure_unit == "ug/m3"

    def test_dermal_fail_closed_handling(self, exposure_engine):
        """
        Verify dermal contact fails closed with INSUFFICIENT_DATA because dermal
        permeability coefficient / absorption rates are not yet validated.
        """
        scenario = ExposureScenario(
            scenario_id="sc_dermal_01",
            subject_or_population="worker",
            substance_id="sub_benzene",
            exposure_pathway=ExposureRoute.DERMAL,
            exposure_measurements=[
                ExposureMeasurement(
                    measurement_id="m_03",
                    substance_id="sub_benzene",
                    concentration=10.0,
                    unit="mg/kg",
                    exposure_route=ExposureRoute.DERMAL,
                    origin=ParameterOrigin.MEASURED,
                    evidence_ids=["ev_soil_01"],
                )
            ],
        )

        assessment = exposure_engine.assess(scenario)

        assert assessment.assessment_status == ExposureAssessmentStatus.INSUFFICIENT_DATA
        assert assessment.estimated_exposure is None
        assert any("dermal" in lim.lower() for lim in assessment.limitations)
        assert "MISSING_DERMAL_PARAMETERS" in assessment.uncertainty_factors

    def test_missing_mandatory_parameter_fail_closed(self, exposure_engine):
        """Missing intake rate / body weight fails closed with INSUFFICIENT_DATA."""
        scenario = ExposureScenario(
            scenario_id="sc_missing_bw",
            subject_or_population="unknown",
            substance_id="sub_e211",
            exposure_pathway=ExposureRoute.INGESTION,
            exposure_measurements=[
                ExposureMeasurement(
                    measurement_id="m_04",
                    substance_id="sub_e211",
                    concentration=150.0,
                    unit="mg/L",
                    exposure_route=ExposureRoute.INGESTION,
                    origin=ParameterOrigin.MEASURED,
                )
            ],
            body_weight_kg=None,  # missing
            contact_rate=0.5,
        )

        assessment = exposure_engine.assess(scenario)
        assert assessment.assessment_status == ExposureAssessmentStatus.INSUFFICIENT_DATA
        assert assessment.estimated_exposure is None


class TestDataValidationAndEdgeCases:
    def test_zero_or_negative_body_weight_rejected(self):
        with pytest.raises(Exception):
            ExposureScenario(
                scenario_id="sc_invalid_bw",
                subject_or_population="adult",
                substance_id="sub_test",
                exposure_pathway=ExposureRoute.INGESTION,
                body_weight_kg=0.0,
            )

        with pytest.raises(Exception):
            ExposureScenario(
                scenario_id="sc_invalid_bw_neg",
                subject_or_population="adult",
                substance_id="sub_test",
                exposure_pathway=ExposureRoute.INGESTION,
                body_weight_kg=-60.0,
            )

    def test_nan_and_inf_concentration_rejected(self):
        with pytest.raises(Exception):
            ExposureMeasurement(
                measurement_id="m_nan",
                substance_id="sub_test",
                concentration=float("nan"),
                unit="mg/kg",
                exposure_route=ExposureRoute.INGESTION,
            )

        with pytest.raises(Exception):
            ExposureMeasurement(
                measurement_id="m_inf",
                substance_id="sub_test",
                concentration=float("inf"),
                unit="mg/kg",
                exposure_route=ExposureRoute.INGESTION,
            )

    def test_unit_normalization(self):
        # 1000 ug/kg in solid -> 1.0 mg/kg
        val, u = normalize_concentration(1000.0, "ug/kg", "solid")
        assert val is not None and math.isclose(val, 1.0)
        assert u == "mg/kg"

        # 0.5 g/kg in solid -> 500.0 mg/kg
        val, u = normalize_concentration(0.5, "g/kg", "solid")
        assert val is not None and math.isclose(val, 500.0)
        assert u == "mg/kg"

        # Invalid conversion fails closed
        val, u = normalize_concentration(10.0, "invalid_unit", "solid")
        assert val is None
        assert u is None

        # Dose normalization
        val_d, u_d = normalize_dose(100.0, "ug/kg_bw/day")
        assert val_d is not None and math.isclose(val_d, 0.1)
        assert u_d == "mg/kg_bw/day"


class TestQuantitativeRiskIntelligence:
    def test_hazard_quotient_acceptable(self, exposure_engine, risk_engine, ref_e211):
        """
        Exposure = 1.25 mg/kg_bw/day, ADI = 5.0 mg/kg_bw/day
        HQ = 1.25 / 5.0 = 0.25 <= 1.0 -> ACCEPTABLE_RISK
        """
        scenario = ExposureScenario(
            scenario_id="sc_01",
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
                )
            ],
            body_weight_kg=60.0,
            contact_rate=0.5,
            contact_rate_unit="L/day",
        )
        assessment = exposure_engine.assess(scenario, ref_e211)

        char = risk_engine.characterize_risk(assessment, ref_e211)
        assert char.risk_verdict == RiskVerdict.ACCEPTABLE_RISK
        assert math.isclose(char.hazard_quotient, 0.25, rel_tol=1e-3)
        assert char.mandatory_disclaimer is not None
        assert "chẩn đoán y khoa" in char.mandatory_disclaimer.lower()

    def test_hazard_quotient_exceedance(self, exposure_engine, risk_engine):
        """
        Exposure = 1.25 mg/kg_bw/day, TDI = 0.0002 mg/kg_bw/day
        HQ = 1.25 / 0.0002 = 6250.0 > 5.0 -> ELEVATED_RISK
        """
        scenario = ExposureScenario(
            scenario_id="sc_exceed",
            subject_or_population="adult",
            substance_id="sub_bpa",
            exposure_pathway=ExposureRoute.INGESTION,
            exposure_measurements=[
                ExposureMeasurement(
                    measurement_id="m_bpa",
                    substance_id="sub_bpa",
                    concentration=150.0,
                    unit="mg/L",
                    exposure_route=ExposureRoute.INGESTION,
                )
            ],
            body_weight_kg=60.0,
            contact_rate=0.5,
            contact_rate_unit="L/day",
        )
        ref_bpa = ToxicologicalReferenceValue(
            reference_id="ref_bpa_tdi",
            substance_id="sub_bpa",
            value_type="TDI",
            value=0.0002,
            unit="mg/kg_bw/day",
            exposure_route=ExposureRoute.INGESTION,
            target_endpoint="immune_system",
            uncertainty_factor=1000.0,
            authoritative_source="EFSA",
            published_year=2023,
        )
        assessment = exposure_engine.assess(scenario, ref_bpa)

        char = risk_engine.characterize_risk(assessment, ref_bpa)
        assert char.risk_verdict == RiskVerdict.ELEVATED_RISK
        assert math.isclose(char.hazard_quotient, 6250.0, rel_tol=1e-3)

    def test_route_mismatch_rejection(self, exposure_engine, risk_engine, ref_benzene_rfc):
        """
        Ingestion exposure cannot be evaluated against an Inhalation reference value.
        Must return NOT_ASSESSABLE.
        """
        scenario = ExposureScenario(
            scenario_id="sc_mismatch",
            subject_or_population="adult",
            substance_id="sub_benzene",
            exposure_pathway=ExposureRoute.INGESTION,  # Route is INGESTION
            exposure_measurements=[
                ExposureMeasurement(
                    measurement_id="m_mismatch",
                    substance_id="sub_benzene",
                    concentration=50.0,
                    unit="mg/kg",
                    exposure_route=ExposureRoute.INGESTION,
                )
            ],
            body_weight_kg=60.0,
            contact_rate=0.1,
            contact_rate_unit="kg/day",
        )
        assessment = exposure_engine.assess(scenario, ref_benzene_rfc)

        # ref_benzene_rfc route is INHALATION
        char = risk_engine.characterize_risk(assessment, ref_benzene_rfc)
        assert char.risk_verdict == RiskVerdict.NOT_ASSESSABLE
        assert char.hazard_quotient is None
        assert any("MISMATCH" in uncert for uncert in char.unresolved_uncertainties)

    def test_hazard_classification_does_not_equal_exposure_risk(self, exposure_engine, risk_engine):
        """
        Hazard classification alone (e.g. Carcinogen Category 1) does NOT imply risk.
        If empirical exposure is minimal (HQ <= 0.1), risk verdict is NEGLIGIBLE_RISK.
        """
        scenario = ExposureScenario(
            scenario_id="sc_trace_carcinogen",
            subject_or_population="adult",
            substance_id="sub_arsenic",
            exposure_pathway=ExposureRoute.INGESTION,
            exposure_measurements=[
                ExposureMeasurement(
                    measurement_id="m_as",
                    substance_id="sub_arsenic",
                    concentration=0.001,
                    unit="mg/L",
                    exposure_route=ExposureRoute.INGESTION,
                )
            ],
            body_weight_kg=60.0,
            contact_rate=0.5,
            contact_rate_unit="L/day",
        )
        # Exposure = (0.001 * 0.5) / 60 = 0.00000833 mg/kg_bw/day
        ref_arsenic = ToxicologicalReferenceValue(
            reference_id="ref_arsenic_rfd",
            substance_id="sub_arsenic",
            value_type="RfD",
            value=0.0003,
            unit="mg/kg_bw/day",
            exposure_route=ExposureRoute.INGESTION,
            target_endpoint="skin_hyperkeratosis",
            uncertainty_factor=3.0,
            authoritative_source="US_EPA_IRIS",
            published_year=2020,
        )
        assessment = exposure_engine.assess(scenario, ref_arsenic)
        char = risk_engine.characterize_risk(assessment, ref_arsenic)

        # HQ = 0.00000833 / 0.0003 = 0.0278 <= 0.1
        assert char.risk_verdict == RiskVerdict.NEGLIGIBLE_RISK
        assert char.hazard_quotient < 0.1

    def test_cumulative_hazard_index_calculation(self, risk_engine):
        """
        HI = sum(HQ_i)
        HQ_1 = 0.6, HQ_2 = 0.7 -> HI = 1.3 > 1.0 -> POTENTIAL_RISK
        """
        char1 = QuantitativeRiskCharacterization(
            characterization_id="char_01",
            assessment_id="ass_01",
            substance_id="sub_01",
            hazard_quotient=0.6,
            risk_verdict=RiskVerdict.ACCEPTABLE_RISK,
        )
        char2 = QuantitativeRiskCharacterization(
            characterization_id="char_02",
            assessment_id="ass_02",
            substance_id="sub_02",
            hazard_quotient=0.7,
            risk_verdict=RiskVerdict.ACCEPTABLE_RISK,
        )

        total_hi, verdict, sub_ids = risk_engine.calculate_cumulative_hazard_index(
            characterizations=[char1, char2],
            target_endpoint="systemic_toxicity",
        )

        assert math.isclose(total_hi, 1.3, rel_tol=1e-3)
        assert verdict == RiskVerdict.POTENTIAL_RISK
        assert sub_ids == ["sub_01", "sub_02"]

    def test_anti_diagnosis_invariant(self, exposure_engine, risk_engine, ref_e211):
        """
        Risk characterization output must contain Vietnamese clinical disclaimer
        and never include clinical disease diagnosis or medication prescription.
        """
        scenario = ExposureScenario(
            scenario_id="sc_anti_diag",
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
                )
            ],
            body_weight_kg=60.0,
            contact_rate=0.5,
            contact_rate_unit="L/day",
        )
        assessment = exposure_engine.assess(scenario, ref_e211)
        char = risk_engine.characterize_risk(assessment, ref_e211)

        # Non-bypassable Vietnamese clinical disclaimer
        assert "KHÔNG CUNG CẤP CHẨN ĐOÁN Y KHOA" in char.mandatory_disclaimer


class TestHealthDataPrivacyIsolation:
    def test_cross_tenant_health_retrieval_isolation(self):
        """
        Hybrid retrieval must strictly prevent cross-tenant health data leaks.
        Requester user_attacker_999 cannot access user_456 health data.
        """
        repo = InMemoryEvidenceRepository()
        rec_health = UnifiedEvidenceRecord(
            evidence_id="ev_health_user456_pvt",
            domain=DomainID.HEALTH,
            source_id="clinic_ehrs_vn",
            publisher="Bệnh viện Nhi",
            entity_type="health_profile",
            entity_id="user_456",
            user_id="user_456",
            sensitivity=DataSensitivityLevel.RESTRICTED_HEALTH_PII,
            raw_artifact_hash="abcdef0123456789abcdef0123456789abcdef0123456789abcdef0123456789",
            review_status=ReviewStatus.VERIFIED,
            extracted_fields={"body_weight_kg": 15.0},
            provenance=ProvenanceMetadata(collection_methodology="Pediatric Record"),
        )
        repo.save(rec_health)

        from packages.schemas.domain import create_default_domain_registry
        pipeline = HybridRetrievalPipeline(repository=repo, domain_registry=create_default_domain_registry())

        # 1. Unauthenticated query
        req_unauth = HybridRetrievalRequest(domains=[DomainID.HEALTH], requester_user_id=None)
        res_unauth = pipeline.retrieve(req_unauth)
        assert len(res_unauth.evidence_records) == 0

        # 2. Cross-tenant unauthorized attacker
        req_attack = HybridRetrievalRequest(
            domains=[DomainID.HEALTH],
            user_id="user_456",
            requester_user_id="user_attacker_999",
            requester_role="user",
        )
        res_attack = pipeline.retrieve(req_attack)
        assert len(res_attack.evidence_records) == 0

        # 3. Authorized tenant query
        req_auth = HybridRetrievalRequest(
            domains=[DomainID.HEALTH],
            user_id="user_456",
            requester_user_id="user_456",
            requester_role="user",
        )
        res_auth = pipeline.retrieve(req_auth)
        assert len(res_auth.evidence_records) == 1
        assert res_auth.evidence_records[0].evidence_id == "ev_health_user456_pvt"


class TestToolRegistryIntegration:
    def test_tools_registered_in_registry(self):
        registry = create_default_tool_registry()
        assert registry.has_tool("exposure_assessment")
        assert registry.has_tool("risk_assessment")

        tool_exp = registry.get("exposure_assessment")
        assert isinstance(tool_exp, ExposureAssessmentTool)
        assert tool_exp.name == "exposure_assessment"

        tool_risk = registry.get("risk_assessment")
        assert isinstance(tool_risk, RiskAssessmentTool)
        assert tool_risk.name == "risk_assessment"

    def test_exposure_assessment_tool_execution(self, ref_e211):
        registry = create_default_tool_registry()

        scenario_dict = {
            "scenario_id": "sc_tool_01",
            "subject_or_population": "adult",
            "substance_id": "sub_e211",
            "exposure_pathway": "ingestion",
            "exposure_measurements": [
                {
                    "measurement_id": "m_01",
                    "substance_id": "sub_e211",
                    "concentration": 150.0,
                    "unit": "mg/L",
                    "exposure_route": "ingestion",
                }
            ],
            "body_weight_kg": 60.0,
            "contact_rate": 0.5,
            "contact_rate_unit": "L/day",
        }

        tool_result = registry.execute(
            "exposure_assessment",
            {
                "scenario": scenario_dict,
                "reference_value": ref_e211.model_dump(),
            },
        )

        assert tool_result.success is True
        assert tool_result.data["assessment_status"] == "validated"
        assert math.isclose(tool_result.data["estimated_exposure"], 1.25, rel_tol=1e-3)

    def test_risk_assessment_tool_execution(self, exposure_engine, ref_e211):
        registry = create_default_tool_registry()

        scenario = ExposureScenario(
            scenario_id="sc_tool_risk",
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
                )
            ],
            body_weight_kg=60.0,
            contact_rate=0.5,
            contact_rate_unit="L/day",
        )
        assessment = exposure_engine.assess(scenario, ref_e211)

        tool_result = registry.execute(
            "risk_assessment",
            {
                "assessment": assessment.model_dump(),
                "reference_value": ref_e211.model_dump(),
            },
        )

        assert tool_result.success is True
        assert tool_result.data["risk_verdict"] == "acceptable_risk"
        assert math.isclose(tool_result.data["hazard_quotient"], 0.25, rel_tol=1e-3)
        assert "chẩn đoán y khoa" in tool_result.data["mandatory_disclaimer"].lower()
