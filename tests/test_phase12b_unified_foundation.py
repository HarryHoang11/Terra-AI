"""Comprehensive Verification Suite for Phase 12B: Unified Evidence Foundation & Domain Registry.

Tests all 12 mandatory specification scenarios:
1. Valid evidence across all 4 domains (product, health, environment, substance).
2. Evidence missing domain required fields fails validation.
3. Strict extra="forbid" enforced on all multi-domain schemas.
4. Unregistered domain rejected (fail-closed).
5. Tool not in domain allowlist rejected.
6. Legacy Product Recall evidence backwards compatibility intact.
7. Invalid data type, infinite/NaN value, or empty unit rejected.
8. Invalid timestamps (observed_at > fetched_at or future date) rejected.
9. Missing or self-referential circular provenance rejected.
10. Cross-domain unauthorized health access rejected.
11. Sensitive health data scrubbing (BHYT, MRN) in audit logs verified.
12. Review status lifecycle bypass prevented.
"""

from datetime import datetime, timedelta, timezone
import pytest
from pydantic import ValidationError

from packages.audit.privacy_logger import PrivacyAuditLogger
from packages.schemas.domain import (
    DataSensitivityLevel,
    DomainDefinition,
    DomainID,
    DomainRegistry,
    ToolNotAllowedForDomainError,
    UnregisteredDomainError,
    VerificationRequirement,
    create_default_domain_registry,
)
from packages.schemas.evidence import (
    EvidenceRecord,
    ExtractionMethod,
    GeoPoint,
    ReviewStatus,
    validate_review_status_transition,
)
from packages.schemas.substance import (
    HazardLevel,
    ProductSubstanceLink,
    SubstanceCategory,
    SubstanceRecord,
)
from packages.schemas.unified_evidence import (
    ProvenanceMetadata,
    QuantitativeMeasurement,
    StandardMeasurementUnit,
    UnifiedEvidenceRecord,
)
from packages.security.health_privacy import (
    AIMedicalDisclaimerEnforcer,
    CrossDomainAccessGuard,
    EncryptedFieldEnvelope,
    FieldLevelEncryptor,
    HealthDataSanitizer,
    MANDATORY_MEDICAL_DISCLAIMER,
    MedicalSafetyViolationError,
    UnauthorizedHealthDataAccessError,
)
from services.verifier.policy_gate import PolicyGateEngine


# ============================================================================
# Scenario 1: Valid evidence across all 4 domains
# ============================================================================

def test_01_valid_evidence_across_all_four_domains():
    """Verify clean instantiation and registry validation for Product, Health, Environment, and Substance."""
    registry = create_default_domain_registry()
    now = datetime.now(timezone.utc)

    # 1. Product Evidence
    prod_ev = UnifiedEvidenceRecord(
        evidence_id="ev-prod-001",
        domain=DomainID.PRODUCT,
        source_id="fda_recall_enforcement_reports",
        publisher="FDA",
        entity_type="recall_notice",
        entity_id="SKU-998877",
        lot_or_barcode="LOT-2026-X01",
        raw_artifact_hash="a" * 64,
        review_status=ReviewStatus.NORMALIZED,
        extracted_fields={"reason": "Undeclared peanut allergen"},
    )
    is_valid, issues = registry.validate_evidence(prod_ev)
    assert is_valid is True, f"Product evidence failed validation: {issues}"

    # 2. Health Evidence (Biomarker)
    health_ev = UnifiedEvidenceRecord(
        evidence_id="ev-health-001",
        domain=DomainID.HEALTH,
        source_id="hospital_lab_portal",
        publisher="Central Diagnostics Lab",
        entity_type="biomarker",
        entity_id="PANEL-METABOLIC-42",
        raw_artifact_hash="b" * 64,
        user_id="user_pat_12345",
        sensitivity=DataSensitivityLevel.RESTRICTED_HEALTH_PII,
        observed_at=now - timedelta(hours=2),
        fetched_at=now - timedelta(hours=1),
        measurements=[
            QuantitativeMeasurement(
                metric="fasting_blood_glucose",
                value=98.5,
                unit=StandardMeasurementUnit.MG_DL.value,
                uncertainty_interval=(95.0, 102.0),
            )
        ],
    )
    is_valid, issues = registry.validate_evidence(health_ev)
    assert is_valid is True, f"Health evidence failed validation: {issues}"

    # 3. Environmental Evidence (Air Quality PM2.5)
    env_ev = UnifiedEvidenceRecord(
        evidence_id="ev-env-001",
        domain=DomainID.ENVIRONMENT,
        source_id="epa_airnow_sensor_network",
        publisher="EPA AirNow",
        entity_type="air_quality",
        raw_artifact_hash="c" * 64,
        observed_at=now - timedelta(minutes=45),
        fetched_at=now - timedelta(minutes=30),
        geo=GeoPoint(type="Point", coordinates=[105.8342, 21.0278], precision_m=50.0),
        measurements=[
            QuantitativeMeasurement(
                metric="PM2.5",
                value=42.3,
                unit=StandardMeasurementUnit.UG_M3.value,
                standard_deviation=1.2,
                methodology="beta_attenuation_monitor",
            )
        ],
    )
    is_valid, issues = registry.validate_evidence(env_ev)
    assert is_valid is True, f"Environmental evidence failed validation: {issues}"

    # 4. Substance Evidence (Sodium Benzoate E211)
    sub_ev = UnifiedEvidenceRecord(
        evidence_id="ev-sub-001",
        domain=DomainID.SUBSTANCE,
        source_id="efsa_food_additives_database",
        publisher="EFSA",
        entity_type="food_additive",
        substance_id="INS-E211",
        raw_artifact_hash="d" * 64,
        extracted_fields={"cas": "532-32-1", "ins": "E211", "name": "Sodium Benzoate"},
    )
    is_valid, issues = registry.validate_evidence(sub_ev)
    assert is_valid is True, f"Substance evidence failed validation: {issues}"


# ============================================================================
# Scenario 2: Evidence missing domain required fields fails validation
# ============================================================================

def test_02_evidence_missing_domain_required_fields_fails():
    """Verify that domain-specific required fields are strictly checked by DomainRegistry."""
    registry = create_default_domain_registry()
    now = datetime.now(timezone.utc)

    # Health evidence missing user_id
    bad_health = UnifiedEvidenceRecord(
        evidence_id="ev-health-err",
        domain=DomainID.HEALTH,
        source_id="lab",
        publisher="Lab",
        entity_type="biomarker",
        raw_artifact_hash="e" * 64,
        user_id=None,  # Missing!
    )
    is_valid, issues = registry.validate_evidence(bad_health)
    assert is_valid is False
    assert any("user_id" in issue for issue in issues)

    # Environmental evidence missing observed_at and geo
    bad_env = UnifiedEvidenceRecord(
        evidence_id="ev-env-err",
        domain=DomainID.ENVIRONMENT,
        source_id="station",
        publisher="EPA",
        entity_type="air_quality",
        raw_artifact_hash="f" * 64,
        observed_at=None,
        geo=None,
    )
    is_valid, issues = registry.validate_evidence(bad_env)
    assert is_valid is False
    assert any("observed_at" in issue for issue in issues)
    assert any("geo" in issue for issue in issues)

    # Substance evidence missing substance_id
    bad_sub = UnifiedEvidenceRecord(
        evidence_id="ev-sub-err",
        domain=DomainID.SUBSTANCE,
        source_id="cas",
        publisher="CAS",
        entity_type="chemical_substance",
        raw_artifact_hash="g" * 64,
        substance_id=None,
    )
    is_valid, issues = registry.validate_evidence(bad_sub)
    assert is_valid is False
    assert any("substance_id" in issue for issue in issues)


# ============================================================================
# Scenario 3: Strict extra="forbid" enforced on all multi-domain schemas
# ============================================================================

def test_03_strict_extra_forbid_enforced_across_all_schemas():
    """Ensure that injecting unmodeled extra fields raises ValidationError fail-closed."""
    now = datetime.now(timezone.utc)

    # UnifiedEvidenceRecord
    with pytest.raises(ValidationError):
        UnifiedEvidenceRecord(
            evidence_id="ev-x",
            source_id="src",
            publisher="pub",
            entity_type="product",
            raw_artifact_hash="h" * 64,
            unauthorized_admin_override=True,  # FORBIDDEN
        )

    # QuantitativeMeasurement
    with pytest.raises(ValidationError):
        QuantitativeMeasurement(
            metric="lead",
            value=0.015,
            unit="mg/L",
            forged_confidence=0.999,  # FORBIDDEN
        )

    # SubstanceRecord
    with pytest.raises(ValidationError):
        SubstanceRecord(
            substance_id="CAS-50-00-0",
            canonical_name="Formaldehyde",
            category=SubstanceCategory.CONTAMINANT,
            illegal_property="bypass",  # FORBIDDEN
        )

    # ProductSubstanceLink
    with pytest.raises(ValidationError):
        ProductSubstanceLink(
            link_id="link-1",
            product_id="PROD-1",
            substance_id="SUB-1",
            role="preservative",
            unauthorized_elevation=True,  # FORBIDDEN
        )


# ============================================================================
# Scenario 4: Unregistered domain rejected (fail-closed)
# ============================================================================

def test_04_unregistered_domain_rejected_fail_closed():
    """Ensure querying or operating on an unregistered domain fails immediately."""
    registry = create_default_domain_registry()

    assert registry.has_domain("product") is True
    assert registry.has_domain("space_travel") is False

    with pytest.raises(UnregisteredDomainError) as exc_info:
        registry.get("astronomy")
    assert "astronomy" in str(exc_info.value)

    with pytest.raises(UnregisteredDomainError):
        registry.is_tool_allowed("quantum_computing", "rag_retrieval")


# ============================================================================
# Scenario 5: Tool not in domain allowlist rejected
# ============================================================================

def test_05_tool_not_in_domain_allowlist_rejected():
    """Verify tool allowlist enforcement per domain."""
    registry = create_default_domain_registry()

    # Product domain allows ocr_inspection
    assert registry.is_tool_allowed(DomainID.PRODUCT, "ocr_inspection") is True

    # Health domain strictly prohibits ocr_inspection
    assert registry.is_tool_allowed(DomainID.HEALTH, "ocr_inspection") is False

    with pytest.raises(ToolNotAllowedForDomainError):
        registry.assert_tool_allowed(DomainID.HEALTH, "ocr_inspection")

    # PolicyGateEngine integration check
    policy_gate = PolicyGateEngine()
    result = policy_gate.check_action_policy(
        tool_name="ocr_inspection",
        tool_input={"image_path": "fake.png"},
        context={"domain": "health"},
    )
    assert result.allowed is False
    assert "UNAUTHORIZED_TOOL_FOR_DOMAIN" in result.violations


# ============================================================================
# Scenario 6: Legacy Product Recall evidence backwards compatibility intact
# ============================================================================

def test_06_legacy_product_recall_backwards_compatibility():
    """Verify that legacy EvidenceRecord models from Phase 9/10 convert seamlessly."""
    legacy = EvidenceRecord(
        evidence_id="legacy-cpsc-001",
        source_id="cpsc_recalls",
        publisher="CPSC",
        published_at=datetime(2025, 6, 15, tzinfo=timezone.utc),
        entity_type="recall_notice",
        entity_id="RECALL-2025-99",
        lot_or_barcode="LOT-ABC-123",
        extracted_fields={"hazard": "Fire risk due to lithium battery defect"},
        raw_artifact_hash="1" * 64,
        extraction_method=ExtractionMethod.STRUCTURED_API,
        review_status=ReviewStatus.VERIFIED,
    )

    # Convert to unified record
    unified = UnifiedEvidenceRecord.from_legacy(legacy)
    assert unified.domain == DomainID.PRODUCT
    assert unified.evidence_id == legacy.evidence_id
    assert unified.lot_or_barcode == "LOT-ABC-123"
    assert unified.review_status == ReviewStatus.VERIFIED

    # Convert back to legacy record
    restored = unified.to_legacy()
    assert restored.evidence_id == legacy.evidence_id
    assert restored.lot_or_barcode == legacy.lot_or_barcode
    assert restored.review_status == legacy.review_status
    assert restored.raw_artifact_hash == legacy.raw_artifact_hash


# ============================================================================
# Scenario 7: Invalid data type or unit rejected
# ============================================================================

def test_07_invalid_data_type_or_unit_rejected():
    """Ensure NaN, Inf, empty metric/unit, and inverted confidence intervals fail validation."""
    # NaN value rejected
    with pytest.raises(ValidationError):
        QuantitativeMeasurement(metric="pm25", value=float("nan"), unit="ug/m3")

    # Infinite value rejected
    with pytest.raises(ValidationError):
        QuantitativeMeasurement(metric="pm25", value=float("inf"), unit="ug/m3")

    # Empty metric rejected
    with pytest.raises(ValidationError):
        QuantitativeMeasurement(metric="", value=12.5, unit="ug/m3")

    # Empty unit rejected
    with pytest.raises(ValidationError):
        QuantitativeMeasurement(metric="lead", value=0.01, unit="")

    # Inverted confidence interval rejected
    with pytest.raises(ValidationError):
        QuantitativeMeasurement(
            metric="glucose",
            value=100.0,
            unit="mg/dL",
            uncertainty_interval=(120.0, 90.0),  # lower > upper!
        )


# ============================================================================
# Scenario 8: Invalid timestamps (observed_at > fetched_at or future date) rejected
# ============================================================================

def test_08_invalid_timestamps_rejected():
    """Ensure temporal consistency: observed_at cannot be later than fetched_at nor in distant future."""
    now = datetime.now(timezone.utc)

    # observed_at is 1 hour after fetched_at
    with pytest.raises(ValidationError) as exc_info:
        UnifiedEvidenceRecord(
            evidence_id="ev-time-001",
            source_id="sensor",
            publisher="EPA",
            entity_type="air_quality",
            raw_artifact_hash="2" * 64,
            fetched_at=now - timedelta(hours=2),
            observed_at=now - timedelta(hours=1),  # Violates observed_at <= fetched_at
        )
    assert "Temporal invariant violation" in str(exc_info.value)

    # observed_at is in the far future (2 days ahead)
    with pytest.raises(ValidationError) as exc_info:
        UnifiedEvidenceRecord(
            evidence_id="ev-time-002",
            source_id="sensor",
            publisher="EPA",
            entity_type="air_quality",
            raw_artifact_hash="3" * 64,
            fetched_at=now + timedelta(days=2),
            observed_at=now + timedelta(days=2),
        )
    assert "future" in str(exc_info.value).lower()

    # valid_to precedes valid_from
    with pytest.raises(ValidationError) as exc_info:
        UnifiedEvidenceRecord(
            evidence_id="ev-time-003",
            source_id="sensor",
            publisher="EPA",
            entity_type="air_quality",
            raw_artifact_hash="4" * 64,
            valid_from=now,
            valid_to=now - timedelta(days=1),
        )
    assert "valid_to" in str(exc_info.value)


# ============================================================================
# Scenario 9: Missing or inconsistent provenance rejected
# ============================================================================

def test_09_missing_or_inconsistent_provenance_rejected():
    """Ensure self-referencing circular provenance is detected and rejected."""
    # Self-reference in parent_evidence_ids
    with pytest.raises(ValidationError) as exc_info:
        UnifiedEvidenceRecord(
            evidence_id="ev-prov-001",
            source_id="derived_pipeline",
            publisher="TerraLab",
            entity_type="air_quality",
            raw_artifact_hash="5" * 64,
            provenance=ProvenanceMetadata(
                parent_evidence_ids=["ev-parent-001", "ev-prov-001"],  # Self-reference!
                collection_methodology="sensor_aggregation",
            ),
        )
    assert "circularity" in str(exc_info.value).lower()


# ============================================================================
# Scenario 10: Cross-domain unauthorized health access rejected
# ============================================================================

def test_10_cross_domain_unauthorized_health_access_rejected():
    """Ensure strict tenant isolation for RESTRICTED_HEALTH_PII."""
    health_record = UnifiedEvidenceRecord(
        evidence_id="ev-priv-pat-01",
        domain=DomainID.HEALTH,
        source_id="hospital_lab",
        publisher="Lab",
        entity_type="biomarker",
        raw_artifact_hash="6" * 64,
        user_id="patient_alice_123",
        sensitivity=DataSensitivityLevel.RESTRICTED_HEALTH_PII,
    )

    # 1. Anonymous access rejected
    with pytest.raises(UnauthorizedHealthDataAccessError):
        CrossDomainAccessGuard.check_access(health_record, requester_user_id=None)

    # 2. Cross-tenant access rejected
    with pytest.raises(UnauthorizedHealthDataAccessError):
        CrossDomainAccessGuard.check_access(health_record, requester_user_id="intruder_bob_456")

    # 3. Legitimate user access permitted
    CrossDomainAccessGuard.check_access(health_record, requester_user_id="patient_alice_123")

    # 4. Privacy officer access permitted
    CrossDomainAccessGuard.check_access(
        health_record,
        requester_user_id="auditor_007",
        requester_role="privacy_officer",
    )


# ============================================================================
# Scenario 11: Sensitive health data scrubbing in audit logs verified
# ============================================================================

def test_11_sensitive_health_data_scrubbing_in_audit_logs():
    """Verify automated scrubbing of Vietnam BHYT and MRN identifiers."""
    logger = PrivacyAuditLogger()
    raw_health_query = (
        "User patient with BHYT GD4010120800012 and MRN MRN-88492048 requests "
        "checking biomarker allergen report."
    )

    entry = logger.record_event(
        request_id="req-health-pii-001",
        component="health_gateway",
        raw_text=raw_health_query,
    )

    assert entry.contains_pii is True
    assert entry.redaction_count >= 2
    assert "GD4010120800012" not in entry.sanitized_text
    assert "MRN-88492048" not in entry.sanitized_text
    assert "[REDACTED_BHYT_ID]" in entry.sanitized_text
    assert "[REDACTED_MRN]" in entry.sanitized_text


# ============================================================================
# Scenario 12: Verification status bypass prevented
# ============================================================================

def test_12_verification_status_bypass_prevented():
    """Ensure evidence lifecycle transitions cannot skip normalization or verification."""
    # Cannot jump from RAW to PUBLISHED
    with pytest.raises(ValueError) as exc_info:
        validate_review_status_transition(ReviewStatus.RAW, ReviewStatus.PUBLISHED)
    assert "Invalid review status transition" in str(exc_info.value)

    # Cannot jump from RAW to VERIFIED
    with pytest.raises(ValueError) as exc_info:
        validate_review_status_transition(ReviewStatus.RAW, ReviewStatus.VERIFIED)
    assert "Invalid review status transition" in str(exc_info.value)

    # Cannot regress from VERIFIED to RAW directly
    with pytest.raises(ValueError) as exc_info:
        validate_review_status_transition(ReviewStatus.VERIFIED, ReviewStatus.RAW)
    assert "Invalid review status transition" in str(exc_info.value)

    # Valid canonical path succeeds
    assert validate_review_status_transition(ReviewStatus.RAW, ReviewStatus.NORMALIZED) is True
    assert validate_review_status_transition(ReviewStatus.NORMALIZED, ReviewStatus.REVIEWED) is True
    assert validate_review_status_transition(ReviewStatus.REVIEWED, ReviewStatus.VERIFIED) is True
    assert validate_review_status_transition(ReviewStatus.VERIFIED, ReviewStatus.PUBLISHED) is True


# ============================================================================
# Additional Tests: Substance Schemas, Encryption, and Medical Safety
# ============================================================================

def test_substance_record_and_product_link_validation():
    """Verify CAS format, INS format, and ProductSubstanceLink contracts."""
    # Valid substance
    sub = SubstanceRecord(
        substance_id="CAS-50-00-0",
        canonical_name="Formaldehyde",
        category=SubstanceCategory.CONTAMINANT,
        cas_number="50-00-0",
        chemical_formula="CH2O",
        hazard_level=HazardLevel.HIGH,
        hazard_codes=["H301", "H311", "H314", "H350"],
    )
    assert sub.cas_number == "50-00-0"

    # Invalid CAS format rejected
    with pytest.raises(ValidationError):
        SubstanceRecord(
            substance_id="CAS-BAD",
            canonical_name="Bad Chemical",
            category=SubstanceCategory.CONTAMINANT,
            cas_number="invalid-cas-number",
        )

    # Valid Link
    link = ProductSubstanceLink(
        link_id="link-prod-sub-001",
        product_id="UPC-012345678905",
        substance_id="CAS-50-00-0",
        role="contaminant",
        concentration_value=0.05,
        concentration_unit="mg/kg",
        hazard_flag=True,
    )
    assert link.hazard_flag is True


def test_field_level_encryption_roundtrip_and_tamper_detection():
    """Verify authenticated field-level encryption with fail-closed tamper detection."""
    key = b"0123456789abcdef0123456789abcdef"  # 32 bytes
    encryptor = FieldLevelEncryptor(secret_key=key, key_id="vault-key-01")

    secret_data = "Patient has severe peanut allergy with IgE level 14.2 kU/L."
    envelope = encryptor.encrypt(secret_data)

    # Correct decryption
    decrypted = encryptor.decrypt(envelope)
    assert decrypted == secret_data

    # Tampered ciphertext fails closed
    tampered_envelope = EncryptedFieldEnvelope(
        ciphertext="AAAA" + envelope.ciphertext[4:],
        key_id=envelope.key_id,
        algorithm=envelope.algorithm,
        nonce=envelope.nonce,
        auth_tag=envelope.auth_tag,
    )
    with pytest.raises(ValueError) as exc_info:
        encryptor.decrypt(tampered_envelope)
    assert "authentication failed" in str(exc_info.value).lower()


def test_ai_medical_safety_guardrails_and_disclaimer():
    """Verify that prohibited diagnosis/prescription triggers violation and disclaimer is appended."""
    # Prohibited diagnosis rejected
    bad_diag = "Dựa trên triệu chứng, tôi chẩn đoán bạn bị bệnh tiểu đường tuýp 2."
    with pytest.raises(MedicalSafetyViolationError):
        AIMedicalDisclaimerEnforcer.enforce_disclaimer(bad_diag)

    # Prohibited prescription rejected
    bad_presc = "Hãy uống thuốc kháng sinh Amoxicillin 500mg ngày 2 lần."
    with pytest.raises(MedicalSafetyViolationError):
        AIMedicalDisclaimerEnforcer.enforce_disclaimer(bad_presc)

    # Prohibited 100% guarantee rejected
    bad_guar = "Sản phẩm này cam kết an toàn 100% cho mọi người dùng."
    with pytest.raises(MedicalSafetyViolationError):
        AIMedicalDisclaimerEnforcer.enforce_disclaimer(bad_guar)

    # Clean response receives mandatory disclaimer
    clean_info = "Theo EPA, nồng độ PM2.5 hôm nay là 45 ug/m3 ở mức vừa phải."
    result = AIMedicalDisclaimerEnforcer.enforce_disclaimer(clean_info)
    assert MANDATORY_MEDICAL_DISCLAIMER in result
