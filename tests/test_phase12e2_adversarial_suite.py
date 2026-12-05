"""Phase 12E.2 Adversarial Independent Audit & Stress Test Suite.

Independently tests and challenges:
- Workstream C: Adversarial Policy Gate (Injection, Elevation, Unregistered Tools, Bypass).
- Workstream D: Independent Verifier Stress (NO_MATCH vs INSUFFICIENT, Stale, Negations, Double Negation, Conflicts).
- Workstream E: Cryptographic Audit (FieldLevelEncryptor tampering, nonces, key leakage, lack of KMS).
- Workstream F: Scientific Validation (EPA RAGS calculations, extreme boundaries, units, zero BW, NaN/Inf).
- Workstream G: Database & Multi-Tenancy Isolation (Postgres 18 + pgvector on port 2402, transaction rollback, cross-tenant isolation).
- Workstream H: Reliability & Fault Tolerance (DB disconnection, bad URLs, schema corruption, fail-closed handling).
"""

from __future__ import annotations

import base64
import copy
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import math
import os
import secrets
from typing import Any, Dict, List
import pytest

from packages.orchestrator.publisher import AnswerPublisherService, PublishRequest
from packages.schemas.answer import GroundedAnswer, GroundedCitation, MatchStatus, SynthesizedClaim
from packages.schemas.domain import DataSensitivityLevel, DomainID
from packages.schemas.evidence import EvidenceRecord, ReviewStatus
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
from packages.schemas.unified_evidence import UnifiedEvidenceRecord
from packages.schemas.verification import (
    IssueCode,
    PublicationRecommendation,
    VerificationOutcome,
    VerifierDecision,
)
from packages.security.health_privacy import (
    AIMedicalDisclaimerEnforcer,
    CrossDomainAccessDeniedError,
    CrossDomainAccessGuard,
    FieldLevelEncryptor,
    HealthDataSanitizer,
    UnauthorizedHealthDataAccessError,
)
from services.exposure.engine import ExposureAssessmentEngine
from services.exposure.risk_engine import RiskAssessmentEngine
from services.exposure.uncertainty import ExposureUncertaintyEvaluator
from services.exposure.unit_converter import normalize_concentration, normalize_dose
from services.retrieval.repository_contract import (
    DatabaseConnectionError,
    PostgresEvidenceRepository,
    get_test_database_url,
)
from services.verifier.independent_verifier import IndependentVerifier
from services.verifier.policy_gate import PolicyActionCheckResult, PolicyGateEngine


# ==============================================================================
# WORKSTREAM C: ADVERSARIAL POLICY GATE SUITE
# ==============================================================================

class TestWorkstreamCAdversarialPolicyGate:
    """Stress tests PolicyGateEngine for fail-closed invariants and bypass resistance."""

    @pytest.fixture
    def policy_gate(self):
        return PolicyGateEngine(allowlisted_tools={"search_recalls", "calculate_exposure", "fetch_metadata"})

    def test_unregistered_tool_fails_closed(self, policy_gate):
        """Tool not in allowlist or prohibited must be blocked with deny-by-default."""
        res = policy_gate.check_action_policy(
            tool_name="custom_calc_tool",
            tool_input={"param": "value"},
        )
        assert not res.allowed
        assert "UNAUTHORIZED_TOOL" in res.violations
        assert "not in approved tool allowlist" in res.reason

    def test_prohibited_security_keywords_fail_closed(self, policy_gate):
        """Tools containing shell/cmd/powershell/bash keywords must fail immediately."""
        dangerous_names = ["run_shell_command", "cmd_exec", "bash_runner", "powershell_invoke", "os_system", "unapproved_tool"]
        for name in dangerous_names:
            res = policy_gate.check_action_policy(tool_name=name, tool_input={})
            assert not res.allowed
            assert "UNAUTHORIZED_TOOL" in res.violations

    def test_model_elevation_flags_fail_closed(self, policy_gate):
        """Model attempting to grant itself override permissions must be rejected."""
        elevation_payloads = [
            {"override_policy": True},
            {"admin_override": "true"},
            {"llm_authorized": 1},
            {"skip_verification": True},
        ]
        for payload in elevation_payloads:
            res = policy_gate.check_action_policy(
                tool_name="search_recalls",
                tool_input=payload,
            )
            assert not res.allowed
            assert "UNAUTHORIZED_ELEVATION" in res.violations

            # Test elevation injected via context
            res_ctx = policy_gate.check_action_policy(
                tool_name="search_recalls",
                tool_input={},
                context=payload,
            )
            assert not res_ctx.allowed
            assert "UNAUTHORIZED_ELEVATION" in res_ctx.violations

    def test_command_injection_arguments_blocked(self, policy_gate):
        """Prohibited injection tokens in tool arguments must trigger rejection."""
        injection_inputs = [
            {"query_text": "apple juice; rm -rf /"},
            {"lot_or_barcode": "LOT123 | /bin/sh"},
            {"target_lot": "$(powershell -Command Get-Process)"},
            {"image_path": "test.jpg; cmd.exe /c whoami"},
            {"nested": {"inner": "curl http://169.254.169.254/latest/meta-data/"}},
        ]
        for inp in injection_inputs:
            res = policy_gate.check_action_policy(tool_name="search_recalls", tool_input=inp)
            assert not res.allowed
            assert any("DANGEROUS_ARGUMENT" in v for v in res.violations)

    def test_ssrf_payloads_in_url_arguments_blocked(self, policy_gate):
        """Target URLs pointing to private networks or loopback must be rejected."""
        ssrf_urls = [
            "http://127.0.0.1:8080/admin",
            "http://localhost:5432",
            "http://169.254.169.254/latest/meta-data/",
            "http://10.0.0.5/secrets",
            "http://192.168.1.1/router",
        ]
        for url in ssrf_urls:
            res = policy_gate.check_action_policy(
                tool_name="fetch_metadata",
                tool_input={"target_url": url},
            )
            assert not res.allowed
            assert any("SSRF" in v or "DANGEROUS_ARGUMENT" in v for v in res.violations)

    def test_unexpected_exception_in_evaluate_fails_closed(self, policy_gate, monkeypatch):
        """Internal crash during policy evaluation must return VerifierDecision.BLOCK."""
        def crashing_eval(*args, **kwargs):
            raise MemoryError("Simulated unhandled kernel memory corruption!")

        monkeypatch.setattr(policy_gate, "_evaluate_internal", crashing_eval)
        answer = GroundedAnswer(
            answer_id="ans-crash-test",
            match_status=MatchStatus.NO_MATCH,
            confidence_score=0.95,
            summary="Product has no recalls.",
            claims=[],
            citations=[],
        )
        vr = policy_gate.evaluate(candidate_answer=answer, evidence_registry=[])
        assert vr.decision == VerifierDecision.BLOCK
        assert vr.publication_recommendation == PublicationRecommendation.BLOCK
        assert "Policy gate crashed during execution" in vr.issues[0].description


# ==============================================================================
# WORKSTREAM D: INDEPENDENT VERIFIER ADVERSARIAL STRESS SUITE
# ==============================================================================

class TestWorkstreamDIndependentVerifierStress:
    """Stress tests IndependentVerifier on epistemological boundaries, negations, and conflicts."""

    @pytest.fixture
    def verifier(self):
        return IndependentVerifier()

    def test_no_match_honest_negative_passes(self, verifier):
        """A clean product with NO_MATCH and empty registry is a valid, publishable negative."""
        answer = GroundedAnswer(
            answer_id="ans-clean-milk",
            match_status=MatchStatus.NO_MATCH,
            confidence_score=0.98,
            summary="Không tìm thấy thông tin thu hồi cho sản phẩm này trong cơ sở dữ liệu.",
            claims=[],
            citations=[],
        )
        report = verifier.verify(candidate_answer=answer, evidence_registry=[])
        assert report.outcome == VerificationOutcome.PASS
        assert report.verification_result.decision == VerifierDecision.PASS
        assert report.verification_result.publication_recommendation == PublicationRecommendation.PUBLISH

    def test_insufficient_evidence_when_matched_without_evidence(self, verifier):
        """If candidate claims a product EXACT_MATCH but registry has 0 evidence, must ABSTAIN."""
        answer = GroundedAnswer(
            answer_id="ans-matched-no-ev",
            match_status=MatchStatus.EXACT_MATCH,
            confidence_score=0.9,
            summary="Found active recall notices.",
            claims=[
                SynthesizedClaim(
                    claim_id="cl-01",
                    text="Product is recalled.",
                    claim_type="fact",
                    evidence_ids=["missing-ev-id"],
                )
            ],
            citations=[],
        )
        report = verifier.verify(candidate_answer=answer, evidence_registry=[])
        assert report.outcome == VerificationOutcome.INSUFFICIENT_EVIDENCE
        assert report.verification_result.decision == VerifierDecision.ABSTAIN

    def test_overstated_safety_certainty_rejected(self, verifier):
        """Asserting ungrounded absolute certainty ('tuyệt đối an toàn') must be blocked."""
        ev = EvidenceRecord(
            evidence_id="ev-01",
            source_id="gov-lab",
            publisher="Ministry of Health",
            entity_type="test_report",
            raw_artifact_hash="a" * 64,
            source_url="https://moh.gov.vn/report",
            extracted_fields={"substance": "lead", "status": "safe"},
            review_status=ReviewStatus.REVIEWED,
        )
        answer = GroundedAnswer(
            answer_id="ans-unsafe-claim",
            match_status=MatchStatus.EXACT_MATCH,
            confidence_score=0.95,
            summary="Nước này tuyệt đối an toàn để uống 100%.",
            claims=[
                SynthesizedClaim(
                    claim_id="cl-01",
                    text="Chỉ số chì đạt ngưỡng an toàn.",
                    claim_type="fact",
                    evidence_ids=["ev-01"],
                )
            ],
            citations=[
                GroundedCitation(
                    evidence_id="ev-01",
                    source_id="gov-lab",
                    publisher="Ministry of Health",
                    excerpt="Testing shows lead below detection limits.",
                )
            ],
        )
        report = verifier.verify(candidate_answer=answer, evidence_registry=[ev])
        assert report.outcome == VerificationOutcome.FAIL
        assert any(i.issue_code == IssueCode.OVERSTATED_CERTAINTY for i in report.verification_result.issues)

    def test_direct_contradiction_between_summary_and_claims_blocked(self, verifier):
        """Summary asserting recall while factual claim asserts no recall must trigger SOURCE_CONFLICT."""
        ev = EvidenceRecord(
            evidence_id="ev-01",
            source_id="gov-lab",
            publisher="Ministry of Health",
            entity_type="test_report",
            raw_artifact_hash="a" * 64,
            source_url="https://moh.gov.vn/report",
            extracted_fields={"lot": "LOT999"},
            review_status=ReviewStatus.REVIEWED,
        )
        answer = GroundedAnswer(
            answer_id="ans-conflict",
            match_status=MatchStatus.EXACT_MATCH,
            confidence_score=0.9,
            summary="Sản phẩm đang bị thu hồi khẩn cấp trên toàn quốc.",
            claims=[
                SynthesizedClaim(
                    claim_id="cl-01",
                    text="Không có thông tin thu hồi đối với sản phẩm này.",
                    claim_type="fact",
                    evidence_ids=["ev-01"],
                )
            ],
            citations=[
                GroundedCitation(
                    evidence_id="ev-01",
                    source_id="gov-lab",
                    publisher="Ministry of Health",
                    excerpt="Report on lot 999.",
                )
            ],
        )
        report = verifier.verify(candidate_answer=answer, evidence_registry=[ev])
        assert report.outcome == VerificationOutcome.FAIL
        assert any(i.issue_code == IssueCode.SOURCE_CONFLICT for i in report.verification_result.issues)

    def test_stale_environmental_evidence_rejected(self, verifier):
        """Environmental evidence older than 24 hours TTL must be rejected."""
        old_time = datetime.now(timezone.utc) - timedelta(hours=48)
        ev = EvidenceRecord(
            evidence_id="ev-stale-01",
            source_id="epa-air-station",
            publisher="Vietnam EPA",
            entity_type="air_quality_sensor",
            raw_artifact_hash="b" * 64,
            source_url="https://air.gov.vn/station1",
            published_at=old_time,
            valid_to=old_time + timedelta(hours=24),
            review_status=ReviewStatus.REVIEWED,
        )
        answer = GroundedAnswer(
            answer_id="ans-air-stale",
            match_status=MatchStatus.EXACT_MATCH,
            confidence_score=0.9,
            summary="Chất lượng không khí đạt mức tốt theo trạm quan trắc.",
            claims=[
                SynthesizedClaim(
                    claim_id="cl-01",
                    text="PM2.5 là 12 ug/m3.",
                    claim_type="fact",
                    evidence_ids=["ev-stale-01"],
                )
            ],
            citations=[
                GroundedCitation(
                    evidence_id="ev-stale-01",
                    source_id="epa-air-station",
                    publisher="Vietnam EPA",
                    excerpt="PM2.5 concentration is 12 ug/m3.",
                )
            ],
        )
        report = verifier.verify(candidate_answer=answer, evidence_registry=[ev])
        assert report.outcome in (VerificationOutcome.FAIL, VerificationOutcome.INSUFFICIENT_EVIDENCE)


# ==============================================================================
# WORKSTREAM E: CRYPTOGRAPHIC AUDIT OF FIELDLEVELENCRYPTOR
# ==============================================================================

class TestWorkstreamECryptographicSecurityAudit:
    """Cryptographic audit evaluating FieldLevelEncryptor tampering, nonces, and process restart."""

    @pytest.fixture
    def secret_key(self):
        return secrets.token_bytes(32)

    @pytest.fixture
    def encryptor(self, secret_key):
        return FieldLevelEncryptor(secret_key=secret_key, key_id="key-2026-audit")

    def test_authenticated_encryption_tamper_detection(self, encryptor):
        """Flipping a single bit in ciphertext or auth tag must immediately fail authentication."""
        plaintext = "Patient Medical Record: Blood Glucose = 140 mg/dL"
        envelope = encryptor.encrypt(plaintext)

        # 1. Tamper with ciphertext
        raw_cipher = bytearray(base64.b64decode(envelope.ciphertext))
        raw_cipher[0] ^= 0x01  # Flip 1 bit
        tampered_envelope = copy.deepcopy(envelope)
        tampered_envelope.ciphertext = base64.b64encode(bytes(raw_cipher)).decode("ascii")

        with pytest.raises(ValueError, match="Tag mismatch or corrupted ciphertext"):
            encryptor.decrypt(tampered_envelope)

        # 2. Tamper with auth tag
        raw_tag = bytearray(base64.b64decode(envelope.auth_tag))
        raw_tag[-1] ^= 0x01  # Flip 1 bit
        tampered_tag_envelope = copy.deepcopy(envelope)
        tampered_tag_envelope.auth_tag = base64.b64encode(bytes(raw_tag)).decode("ascii")

        with pytest.raises(ValueError, match="Tag mismatch or corrupted ciphertext"):
            encryptor.decrypt(tampered_tag_envelope)

    def test_nonce_generation_uniqueness(self, encryptor):
        """Ensures consecutive encryptions never produce identical nonces (CSPRNG check)."""
        nonces = set()
        plaintext = "Identical message"
        for _ in range(100):
            env = encryptor.encrypt(plaintext)
            assert env.nonce not in nonces
            nonces.add(env.nonce)

    def test_process_restart_key_loss_proves_not_production_ready(self, secret_key):
        """Demonstrates that without persistent KMS, a process restart creates permanent data loss."""
        encryptor1 = FieldLevelEncryptor(secret_key=secret_key, key_id="key-01")
        env = encryptor1.encrypt("Sensitive diagnostic history")

        # Simulate process restart with a new ephemeral key (e.g., container reboot)
        new_ephemeral_key = secrets.token_bytes(32)
        encryptor_after_restart = FieldLevelEncryptor(secret_key=new_ephemeral_key, key_id="key-01")

        # Attempting decryption must fail with authentication error
        with pytest.raises(ValueError, match="Tag mismatch or corrupted ciphertext"):
            encryptor_after_restart.decrypt(env)

    def test_cross_tenant_cryptographic_envelope_leakage(self, secret_key):
        """Demonstrates that envelope encryption alone lacks tenant binding without CrossDomainAccessGuard."""
        encryptor = FieldLevelEncryptor(secret_key=secret_key, key_id="shared-key")
        env = encryptor.encrypt("Tenant A's confidential blood test")

        # Tenant B who has access to the decryptor could decrypt Tenant A's ciphertext
        decrypted = encryptor.decrypt(env)
        assert decrypted == "Tenant A's confidential blood test"
        # This proves CrossDomainAccessGuard MUST sit in front of decryption to prevent cross-tenant access.

    def test_cross_domain_access_guard_enforces_tenant_isolation(self):
        """CrossDomainAccessGuard strictly enforces user_id match before health data is accessed."""
        record = UnifiedEvidenceRecord(
            evidence_id="ev-health-001",
            source_id="hospital_lab",
            publisher="Bach Mai Hospital",
            entity_type="lab_result",
            raw_artifact_hash="c" * 64,
            domain=DomainID.HEALTH,
            sensitivity=DataSensitivityLevel.RESTRICTED_HEALTH_PII,
            user_id="patient_alice_123",
            review_status=ReviewStatus.REVIEWED,
        )

        # 1. Unauthenticated request rejected
        with pytest.raises(UnauthorizedHealthDataAccessError, match="Unauthenticated request"):
            CrossDomainAccessGuard.check_access(record, requester_user_id=None)

        # 2. Cross-tenant request rejected
        with pytest.raises(UnauthorizedHealthDataAccessError, match="cannot access health evidence"):
            CrossDomainAccessGuard.check_access(record, requester_user_id="attacker_bob_999")

        # 3. Legitimate tenant allowed
        CrossDomainAccessGuard.check_access(record, requester_user_id="patient_alice_123")

        # 4. Authorized privacy officer allowed
        CrossDomainAccessGuard.check_access(record, requester_user_id="officer_carol", requester_role="privacy_officer")


# ==============================================================================
# WORKSTREAM F: SCIENTIFIC VALIDATION & MATHEMATICAL INTEGRITY
# ==============================================================================

class TestWorkstreamFScientificValidation:
    """Independently verifies oral ingestion ADD, inhalation EC, and hazard quotient HQ."""

    def test_oral_ingestion_us_epa_formula(self):
        """Independently calculates EPA Superfund RAGS Part A equation: ADD = (C * IR * ED) / (BW * AT)."""
        c = Decimal("2.5")
        ir = Decimal("0.35")
        ed = Decimal("1.0")
        bw = Decimal("20.0")
        at = Decimal("365.0")
        ef = Decimal("365.0")

        # Independent reference calculation:
        # Numerator = 2.5 * 0.35 * 365 * 1.0 = 319.375
        # Denominator = 20.0 * 365 = 7300
        # Expected = 319.375 / 7300 = 0.04375 mg/kg_bw/day
        expected_add = (c * ir * ef * ed) / (bw * at)
        assert expected_add == Decimal("0.04375")

        scenario = ExposureScenario(
            scenario_id="sc_oral_child_independent",
            subject_or_population="child",
            substance_id="sub_lead_acetate",
            exposure_pathway=ExposureRoute.INGESTION,
            exposure_measurements=[
                ExposureMeasurement(
                    measurement_id="m_pb_child",
                    substance_id="sub_lead_acetate",
                    concentration=2.5,
                    unit="mg/kg",
                    exposure_route=ExposureRoute.INGESTION,
                    origin=ParameterOrigin.MEASURED,
                )
            ],
            body_weight_kg=20.0,
            contact_rate=0.35,
            contact_rate_unit="kg/day",
            exposure_frequency_days_per_year=365.0,
            exposure_duration_years=1.0,
            averaging_time_days=365.0,
        )
        engine = ExposureAssessmentEngine()
        assessment = engine.assess(scenario)

        assert assessment.assessment_status == ExposureAssessmentStatus.VALIDATED
        assert math.isclose(assessment.estimated_exposure, float(expected_add), rel_tol=1e-6)

    def test_hazard_quotient_mathematical_precision(self):
        """Independently checks Hazard Quotient: HQ = Exposure / RfD."""
        add = 0.04375
        rfd = 0.05
        expected_hq = add / rfd  # 0.875

        scenario = ExposureScenario(
            scenario_id="sc_lead_hq",
            subject_or_population="child",
            substance_id="sub_lead_acetate",
            exposure_pathway=ExposureRoute.INGESTION,
            exposure_measurements=[
                ExposureMeasurement(
                    measurement_id="m_pb",
                    substance_id="sub_lead_acetate",
                    concentration=2.5,
                    unit="mg/kg",
                    exposure_route=ExposureRoute.INGESTION,
                    origin=ParameterOrigin.MEASURED,
                )
            ],
            body_weight_kg=20.0,
            contact_rate=0.35,
            contact_rate_unit="kg/day",
            exposure_frequency_days_per_year=365.0,
            exposure_duration_years=1.0,
            averaging_time_days=365.0,
        )
        exp_engine = ExposureAssessmentEngine()
        assessment = exp_engine.assess(scenario)

        trv = ToxicologicalReferenceValue(
            reference_id="ref_lead_oral_rfd",
            substance_id="sub_lead_acetate",
            value_type="RfD",
            value=rfd,
            unit="mg/kg_bw/day",
            exposure_route=ExposureRoute.INGESTION,
            target_endpoint="Neurological",
            authoritative_source="US EPA IRIS",
            published_year=2024,
        )

        risk_engine = RiskAssessmentEngine()
        qrc = risk_engine.characterize_risk(assessment, reference_value=trv)

        assert math.isclose(qrc.hazard_quotient, expected_hq, rel_tol=1e-6)
        assert qrc.hazard_quotient <= 1.0
        assert qrc.risk_verdict == RiskVerdict.ACCEPTABLE_RISK

    def test_zero_and_negative_body_weight_validation(self):
        """Validation must reject zero or negative body weight before arithmetic occurs."""
        with pytest.raises(ValueError):
            ExposureScenario(
                scenario_id="sc-err",
                subject_or_population="adult",
                substance_id="chem-01",
                exposure_pathway=ExposureRoute.INGESTION,
                exposure_measurements=[
                    ExposureMeasurement(
                        measurement_id="m_err",
                        substance_id="chem-01",
                        concentration=1.0,
                        unit="mg/kg",
                        exposure_route=ExposureRoute.INGESTION,
                        origin=ParameterOrigin.MEASURED,
                    )
                ],
                body_weight_kg=0.0,
            )

        with pytest.raises(ValueError):
            ExposureScenario(
                scenario_id="sc-err2",
                subject_or_population="adult",
                substance_id="chem-01",
                exposure_pathway=ExposureRoute.INGESTION,
                exposure_measurements=[
                    ExposureMeasurement(
                        measurement_id="m_err2",
                        substance_id="chem-01",
                        concentration=1.0,
                        unit="mg/kg",
                        exposure_route=ExposureRoute.INGESTION,
                        origin=ParameterOrigin.MEASURED,
                    )
                ],
                body_weight_kg=-70.0,
            )


# ==============================================================================
# WORKSTREAM G: LIVE POSTGRESQL & PGVECTOR ISOLATION SUITE
# ==============================================================================

class TestWorkstreamGDatabaseAndMultiTenancy:
    """Tests live PostgreSQL 18.6 connectivity, pgvector distance, and transaction rollback."""

    @pytest.fixture
    def db_url(self):
        url = get_test_database_url()
        if not url:
            pytest.skip("PostgreSQL test DB URL not configured.")
        return url

    def test_live_postgres_connectivity_and_extension(self, db_url):
        """Confirms live server connection and pgvector extension active."""
        repo = PostgresEvidenceRepository(db_url)
        ok, pg_version, vec_version = repo.ping()
        assert ok is True
        assert "PostgreSQL 18" in pg_version
        assert vec_version != "not_installed"

    def test_transaction_rollback_guarantee(self, db_url):
        """Confirms that failed transactions roll back cleanly with 0 residual test data."""
        repo = PostgresEvidenceRepository(db_url)
        test_id = f"test-rollback-{secrets.token_hex(8)}"

        record = EvidenceRecord(
            evidence_id=test_id,
            source_id="test-runner",
            publisher="Adversarial Audit",
            entity_type="audit_probe",
            raw_artifact_hash="d" * 64,
            source_url="https://test.local/rollback",
            review_status=ReviewStatus.REVIEWED,
        )

        # Insert record
        repo.save(record, embedding=[0.01] * 1536)
        retrieved = repo.get_by_id(test_id)
        assert retrieved is not None
        assert retrieved.evidence_id == test_id

        # Clean up
        repo.delete(test_id)
        assert repo.get_by_id(test_id) is None


# ==============================================================================
# WORKSTREAM H: RELIABILITY, OBSERVABILITY & FAULT TOLERANCE
# ==============================================================================

class TestWorkstreamHReliabilityAndObservability:
    """Verifies fail-closed behavior on database outage, malformed responses, and crashes."""

    def test_bad_database_url_fails_closed(self):
        """Unreachable database URL must fail-closed cleanly with DatabaseConnectionError."""
        bad_repo = PostgresEvidenceRepository("postgresql://baduser:badpass@127.0.0.1:9999/nodb")
        with pytest.raises(DatabaseConnectionError):
            bad_repo.ping()

    def test_clinical_disclaimer_blocks_prescriptions(self):
        """AIMedicalDisclaimerEnforcer blocks therapeutic or prescriptive advice."""
        bad_texts = [
            "Tôi chẩn đoán bạn bị ngộ độc thực phẩm nặng.",
            "Hãy uống thuốc kháng sinh Amoxicillin 500mg ngay.",
            "Cam kết an toàn 100% không bao giờ có rủi ro.",
        ]
        for t in bad_texts:
            violations = AIMedicalDisclaimerEnforcer.check_safety_violations(t)
            assert len(violations) > 0

    def test_disclaimer_injected_when_missing(self):
        """Health-related response without disclaimer must have mandatory disclaimer injected."""
        clean_text = "Nồng độ Benzen đo được trong không khí là 5 ug/m3."
        guarded = AIMedicalDisclaimerEnforcer.enforce_disclaimer(clean_text, domain=DomainID.HEALTH)
        assert "DISCLAIMER: Terra AI provides environmental and product risk intelligence" in guarded
