"""Centralized Domain Registry for Terra AI Multi-Domain Intelligence.

Defines knowledge domains (Product, Health, Environment, Substance),
their data sensitivity classifications, tool allowlists, required fields,
and verification policies.

Enforces fail-closed protection against unregistered domains or unlisted tools.
"""

from __future__ import annotations

from enum import Enum
from typing import Any, Dict, List, Optional, Set, Tuple
from pydantic import BaseModel, ConfigDict, Field


class DomainID(str, Enum):
    """Core intelligence domains supported by Terra AI."""
    PRODUCT = "product"
    HEALTH = "health"
    ENVIRONMENT = "environment"
    SUBSTANCE = "substance"


class DataSensitivityLevel(str, Enum):
    """Data sensitivity and confidentiality classifications."""
    PUBLIC = "public"
    INTERNAL = "internal"
    CONFIDENTIAL_COMMERCIAL = "confidential_commercial"
    RESTRICTED_HEALTH_PII = "restricted_health_pii"


class VerificationRequirement(str, Enum):
    """Mandatory verification checks required per domain."""
    POLICY_GATE = "policy_gate"
    INDEPENDENT_VERIFIER = "independent_verifier"
    SOURCE_HASH = "source_hash"
    USER_CONSENT = "user_consent"
    RESTRICTED_ACCESS = "restricted_access"
    MEDICAL_DISCLAIMER = "medical_disclaimer"
    GEO_BOUNDS = "geo_bounds"
    TIMESTAMP_FRESHNESS = "timestamp_freshness"
    CAS_OR_INS_VALIDATION = "cas_or_ins_validation"


class UnregisteredDomainError(KeyError):
    """Raised when an operation targets an unregistered knowledge domain."""
    pass


class ToolNotAllowedForDomainError(PermissionError):
    """Raised when an agent attempts to execute a tool not permitted in the target domain."""
    pass


class DomainValidationError(ValueError):
    """Raised when domain constraints or required fields are violated."""
    pass


class DomainDefinition(BaseModel):
    """Declarative specification and operational governance for a knowledge domain."""
    model_config = ConfigDict(extra="forbid")

    domain_id: DomainID = Field(..., description="Unique domain identifier.")
    description: str = Field(..., description="Human-readable description of domain scope.")
    supported_evidence_types: List[str] = Field(
        ...,
        description="Allowed entity_type values for evidence records belonging to this domain.",
    )
    required_fields: List[str] = Field(
        ...,
        description="Mandatory field names that must be populated on evidence in this domain.",
    )
    allowed_tools: List[str] = Field(
        ...,
        description="Strict allowlist of tool names authorized to execute within this domain context.",
    )
    verification_requirements: List[VerificationRequirement] = Field(
        ...,
        description="Set of mandatory verification checks enforced before evidence can be published.",
    )
    data_sensitivity: DataSensitivityLevel = Field(
        ...,
        description="Baseline data sensitivity classification for evidence in this domain.",
    )
    retention_policy: str = Field(
        ...,
        description="Data retention and lifecycle rule (e.g., 'retention_years:7', 'user_controlled').",
    )
    freshness_policy: str = Field(
        ...,
        description="Maximum permissible age before evidence is considered stale.",
    )


class DomainRegistry:
    """Central registry and authority for domain boundaries, tool allowlists, and governance."""

    def __init__(self):
        self._domains: Dict[DomainID, DomainDefinition] = {}

    def register(self, definition: DomainDefinition) -> None:
        """Register a domain definition. Overwriting is not permitted without explicit unregistration."""
        if definition.domain_id in self._domains:
            raise ValueError(f"Domain '{definition.domain_id.value}' is already registered.")
        self._domains[definition.domain_id] = definition

    def has_domain(self, domain_id: DomainID | str) -> bool:
        """Return True if domain is registered."""
        try:
            dom = domain_id if isinstance(domain_id, DomainID) else DomainID(str(domain_id).lower())
            return dom in self._domains
        except ValueError:
            return False

    def get(self, domain_id: DomainID | str) -> DomainDefinition:
        """Get domain definition or raise UnregisteredDomainError (fail-closed)."""
        try:
            dom = domain_id if isinstance(domain_id, DomainID) else DomainID(str(domain_id).lower())
        except ValueError:
            raise UnregisteredDomainError(f"Domain '{domain_id}' is not a valid DomainID.")

        if dom not in self._domains:
            raise UnregisteredDomainError(f"Domain '{dom.value}' is not registered in DomainRegistry.")
        return self._domains[dom]

    def list_domains(self) -> List[DomainID]:
        """Return list of all registered DomainIDs."""
        return sorted(list(self._domains.keys()), key=lambda d: d.value)

    def is_tool_allowed(self, domain_id: DomainID | str, tool_name: str) -> bool:
        """Check if tool is in the domain allowlist (fail-closed if domain not registered)."""
        definition = self.get(domain_id)
        return tool_name in definition.allowed_tools

    def assert_tool_allowed(self, domain_id: DomainID | str, tool_name: str) -> None:
        """Raise ToolNotAllowedForDomainError if tool is not permitted in domain."""
        definition = self.get(domain_id)
        if tool_name not in definition.allowed_tools:
            raise ToolNotAllowedForDomainError(
                f"Tool '{tool_name}' is not permitted in domain '{definition.domain_id.value}'. "
                f"Allowed tools: {definition.allowed_tools}"
            )

    def validate_evidence(self, evidence: Any) -> Tuple[bool, List[str]]:
        """Validate an evidence record against its domain requirements.
        
        Returns:
            Tuple of (is_valid: bool, issues: List[str])
        """
        issues: List[str] = []

        raw_domain = getattr(evidence, "domain", None)
        if raw_domain is None:
            # Default to PRODUCT for backward compatibility if entity_type looks like product/recall
            raw_domain = DomainID.PRODUCT

        try:
            definition = self.get(raw_domain)
        except UnregisteredDomainError as err:
            return False, [str(err)]

        # Check entity_type against supported_evidence_types
        entity_type = getattr(evidence, "entity_type", None)
        if not entity_type or entity_type not in definition.supported_evidence_types:
            issues.append(
                f"entity_type '{entity_type}' is not supported by domain '{definition.domain_id.value}'. "
                f"Supported: {definition.supported_evidence_types}"
            )

        # Check required fields
        for field_name in definition.required_fields:
            val = getattr(evidence, field_name, None)
            if val is None or (isinstance(val, (str, list, dict)) and len(val) == 0):
                issues.append(
                    f"Required field '{field_name}' is missing or empty for domain '{definition.domain_id.value}'."
                )

        # Domain-specific semantic checks
        if definition.domain_id == DomainID.HEALTH:
            user_id = getattr(evidence, "user_id", None)
            if not user_id or not str(user_id).strip():
                issues.append("Health domain evidence strictly requires a non-empty 'user_id' for patient isolation.")

        if definition.domain_id == DomainID.ENVIRONMENT:
            observed_at = getattr(evidence, "observed_at", None)
            if observed_at is None:
                issues.append("Environmental domain evidence strictly requires 'observed_at' measurement timestamp.")
            geo = getattr(evidence, "geo", None)
            if geo is None:
                issues.append("Environmental domain evidence strictly requires 'geo' geospatial coordinates.")

        if definition.domain_id == DomainID.SUBSTANCE:
            substance_id = getattr(evidence, "substance_id", None)
            if not substance_id or not str(substance_id).strip():
                issues.append("Substance domain evidence strictly requires a non-empty 'substance_id'.")

        return len(issues) == 0, issues


def create_default_domain_registry() -> DomainRegistry:
    """Create and pre-populate DomainRegistry with standard Terra AI domains."""
    registry = DomainRegistry()

    # 1. Product Intelligence Domain
    registry.register(
        DomainDefinition(
            domain_id=DomainID.PRODUCT,
            description="Product recognition, ingredients, nutrition, additives, allergens, recalls and traceability.",
            supported_evidence_types=[
                "product",
                "recall_notice",
                "label_ocr",
                "barcode_lookup",
                "packaging",
                "chemical_hazard",
            ],
            required_fields=[
                "evidence_id",
                "source_id",
                "publisher",
                "entity_type",
                "raw_artifact_hash",
            ],
            allowed_tools=[
                "rag_retrieval",
                "ocr_inspection",
                "web_search_fetcher",
                "policy_check",
                "cross_domain_reasoning",
                "hybrid_retrieval",
                "exposure_assessment",
                "risk_assessment",
            ],
            verification_requirements=[
                VerificationRequirement.POLICY_GATE,
                VerificationRequirement.INDEPENDENT_VERIFIER,
                VerificationRequirement.SOURCE_HASH,
            ],
            data_sensitivity=DataSensitivityLevel.PUBLIC,
            retention_policy="retention_years:7",
            freshness_policy="max_age_days:365",
        )
    )

    # 2. Health Intelligence Domain
    registry.register(
        DomainDefinition(
            domain_id=DomainID.HEALTH,
            description="User-provided health profiles, biomarkers, health trends, and clinical evidence.",
            supported_evidence_types=[
                "biomarker",
                "health_profile",
                "clinical_study",
                "dietary_intolerance",
                "exposure_assessment",
            ],
            required_fields=[
                "evidence_id",
                "source_id",
                "publisher",
                "entity_type",
                "raw_artifact_hash",
                "user_id",
            ],
            allowed_tools=[
                "rag_retrieval",
                "policy_check",
                "cross_domain_reasoning",
                "hybrid_retrieval",
                "exposure_assessment",
                "risk_assessment",
            ],
            verification_requirements=[
                VerificationRequirement.USER_CONSENT,
                VerificationRequirement.RESTRICTED_ACCESS,
                VerificationRequirement.POLICY_GATE,
                VerificationRequirement.INDEPENDENT_VERIFIER,
                VerificationRequirement.MEDICAL_DISCLAIMER,
            ],
            data_sensitivity=DataSensitivityLevel.RESTRICTED_HEALTH_PII,
            retention_policy="user_controlled_or_consent_expiry",
            freshness_policy="max_age_days:90",
        )
    )

    # 3. Environmental Intelligence Domain
    registry.register(
        DomainDefinition(
            domain_id=DomainID.ENVIRONMENT,
            description="Air quality (AQI, PM2.5, PM10), water quality, soil, chemical pollutants, and geospatial context.",
            supported_evidence_types=[
                "air_quality",
                "water_quality",
                "soil_quality",
                "ambient_monitoring",
                "pollutant_reading",
            ],
            required_fields=[
                "evidence_id",
                "source_id",
                "publisher",
                "entity_type",
                "raw_artifact_hash",
                "observed_at",
                "geo",
            ],
            allowed_tools=[
                "rag_retrieval",
                "web_search_fetcher",
                "policy_check",
                "cross_domain_reasoning",
                "hybrid_retrieval",
                "exposure_assessment",
                "risk_assessment",
            ],
            verification_requirements=[
                VerificationRequirement.GEO_BOUNDS,
                VerificationRequirement.TIMESTAMP_FRESHNESS,
                VerificationRequirement.POLICY_GATE,
                VerificationRequirement.INDEPENDENT_VERIFIER,
            ],
            data_sensitivity=DataSensitivityLevel.PUBLIC,
            retention_policy="retention_years:5",
            freshness_policy="max_age_hours:24",
        )
    )

    # 4. Substance Intelligence Domain (Shared)
    registry.register(
        DomainDefinition(
            domain_id=DomainID.SUBSTANCE,
            description="Chemical substances, food additives (INS/E-numbers), allergens, nutrients, and CAS registry.",
            supported_evidence_types=[
                "chemical_substance",
                "food_additive",
                "allergen_profile",
                "toxicology_profile",
                "cas_registry",
            ],
            required_fields=[
                "evidence_id",
                "source_id",
                "publisher",
                "entity_type",
                "raw_artifact_hash",
                "substance_id",
            ],
            allowed_tools=[
                "rag_retrieval",
                "web_search_fetcher",
                "policy_check",
                "cross_domain_reasoning",
                "hybrid_retrieval",
                "exposure_assessment",
                "risk_assessment",
            ],
            verification_requirements=[
                VerificationRequirement.CAS_OR_INS_VALIDATION,
                VerificationRequirement.POLICY_GATE,
                VerificationRequirement.INDEPENDENT_VERIFIER,
            ],
            data_sensitivity=DataSensitivityLevel.PUBLIC,
            retention_policy="indefinite",
            freshness_policy="max_age_days:180",
        )
    )

    return registry
