"""Verification schema definitions for Terra AI (terra-trace).

Defines the official schema-conforming audit result for answer verification,
citation integrity, lot-mismatch detection, temporal validity, and policy enforcement.
Matches the official Terra AI Verifier JSON Schema specification.
"""

from __future__ import annotations

from enum import Enum
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field


class IssueCode(str, Enum):
    """Machine-readable diagnostic issue codes."""
    UNKNOWN_EVIDENCE_ID = "UNKNOWN_EVIDENCE_ID"
    UNSUPPORTED_CLAIM = "UNSUPPORTED_CLAIM"
    LOT_MISMATCH = "LOT_MISMATCH"
    BARCODE_MISMATCH = "BARCODE_MISMATCH"
    PRODUCT_MISMATCH = "PRODUCT_MISMATCH"
    COUNTRY_MISMATCH = "COUNTRY_MISMATCH"
    SOURCE_INVALID = "SOURCE_INVALID"
    SOURCE_STALE = "SOURCE_STALE"
    SOURCE_EXPIRED = "SOURCE_EXPIRED"
    SOURCE_CONFLICT = "SOURCE_CONFLICT"
    URL_UNVALIDATED = "URL_UNVALIDATED"
    URL_MISMATCH = "URL_MISMATCH"
    OVERSTATED_CERTAINTY = "OVERSTATED_CERTAINTY"
    MISSING_DOMAIN_RESULT = "MISSING_DOMAIN_RESULT"
    OUT_OF_SCOPE = "OUT_OF_SCOPE"
    SCHEMA_INVALID = "SCHEMA_INVALID"
    POLICY_VIOLATION = "POLICY_VIOLATION"


class IssueSeverity(str, Enum):
    """Severity classification of verification issues."""
    CRITICAL = "critical"
    MAJOR = "major"
    MINOR = "minor"
    INFO = "info"


class VerifierDecision(str, Enum):
    """Audit outcome for proposed candidate answer."""
    PASS = "pass"
    REVISE = "revise"
    ABSTAIN = "abstain"
    BLOCK = "block"


class PublicationRecommendation(str, Enum):
    """Enforceable recommendation for publication pipeline."""
    PUBLISH = "publish"
    REVISE = "revise"
    ABSTAIN = "abstain"
    BLOCK = "block"


class VerificationIssue(BaseModel):
    """Structured defect report attached to candidate answer claims or citations."""
    model_config = ConfigDict(extra="forbid")

    issue_code: IssueCode = Field(..., description="Machine-readable taxonomy code.")
    severity: IssueSeverity = Field(..., description="Severity level: critical, major, minor, or info.")
    claim_ids: List[str] = Field(
        default_factory=list,
        description="List of asserted claim IDs implicated by this issue.",
    )
    evidence_ids: List[str] = Field(
        default_factory=list,
        description="List of cited evidence IDs implicated by this issue.",
    )
    description: str = Field(
        ...,
        max_length=1000,
        description="Human-readable diagnosis of the defect.",
    )
    remediation: str = Field(
        ...,
        max_length=1000,
        description="Actionable instruction to resolve or narrow the defect.",
    )


class VerificationChecks(BaseModel):
    """Summary of binary pass/fail mandatory verification audits."""
    model_config = ConfigDict(extra="forbid")

    citation_integrity: bool = Field(..., description="True if all referenced evidence IDs exist and resolve.")
    claim_support: bool = Field(..., description="True if claims are fully entailed by cited evidence.")
    identifier_integrity: bool = Field(..., description="True if lot numbers, barcodes, and models match.")
    temporal_integrity: bool = Field(..., description="True if sources are fresh and within validity window.")
    source_integrity: bool = Field(..., description="True if sources are validated without material conflicts.")
    scope_integrity: bool = Field(..., description="True if claims are within verified capabilities.")


class VerificationResult(BaseModel):
    """Complete output contract from Terra AI Evidence and Claim Verifier.
    
    Matches the official Terra AI JSON schema:
    - schema_version == "1.0"
    - decision in ["pass", "revise", "abstain", "block"]
    - issues list with IssueCode, IssueSeverity, claim_ids, evidence_ids
    - checks object with 6 mandatory integrity booleans
    - publication_recommendation in ["publish", "revise", "abstain", "block"]
    - summary max 2000 chars
    - additionalProperties: false
    """
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["1.0"] = Field(
        ...,
        description="Schema contract version, fixed at '1.0'.",
    )
    decision: VerifierDecision = Field(
        ...,
        description="Audit decision: pass, revise, abstain, or block.",
    )
    issues: List[VerificationIssue] = Field(
        ...,
        description="Diagnostic issues found during verification.",
    )
    checks: VerificationChecks = Field(
        ...,
        description="Mandatory integrity checks checklist.",
    )
    publication_recommendation: PublicationRecommendation = Field(
        ...,
        description="Action recommendation for backend orchestrator gate.",
    )
    summary: str = Field(
        ...,
        max_length=2000,
        description="Concise executive audit summary.",
    )


# Backward-compatibility alias for legacy test runners
CheckSeverity = IssueSeverity
PolicyGateAction = PublicationRecommendation


class VerificationOutcome(str, Enum):
    """Explicit four-state outcome taxonomy for Tier 2 Independent Verifier."""
    PASS = "PASS"
    FAIL = "FAIL"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"
    ERROR = "ERROR"


class IndependentVerificationReport(BaseModel):
    """Detailed audit assessment from Tier 2 Independent Verifier."""
    model_config = ConfigDict(extra="forbid")

    outcome: VerificationOutcome = Field(..., description="Coarse verification outcome: PASS, FAIL, INSUFFICIENT_EVIDENCE, ERROR.")
    verification_result: VerificationResult = Field(..., description="Official schema-conforming VerificationResult payload.")
    answers_query: bool = Field(..., description="True if response answers the initial user inquiry.")
    claims_supported: bool = Field(..., description="True if all claims are strictly entailed by evidence.")
    evidence_relevant: bool = Field(..., description="True if evidence directly relates to queried entities.")
    provenance_valid: bool = Field(..., description="True if citations and provenance hashes resolve accurately.")
    essential_info_present: bool = Field(..., description="True if essential qualifiers and non-contradictory logic are present.")
    schema_compliant: bool = Field(..., description="True if output satisfies answer schema constraints.")
    no_stale_or_failed_evidence: bool = Field(..., description="True if no rejected, expired, or failed-step evidence is cited.")
    independence_limitations: Optional[str] = Field(default=None, description="Disclosed boundaries of verifier independence.")
    diagnostics: List[str] = Field(default_factory=list, description="Machine-readable diagnostics.")


class DualVerificationStatus(BaseModel):
    """Combined audit verdict uniting Tier 1 Policy Gate and Tier 2 Independent Verifier."""
    model_config = ConfigDict(extra="forbid")

    tier1_policy_verdict: VerificationResult = Field(..., description="Verdict from Tier 1 Policy Gate.")
    tier2_verifier_outcome: VerificationOutcome = Field(..., description="Outcome from Tier 2 Independent Verifier.")
    tier2_verifier_result: VerificationResult = Field(..., description="Structured verdict from Tier 2 Verifier.")
    can_publish: bool = Field(..., description="True ONLY when BOTH Tier 1 and Tier 2 pass without reservation.")
    independence_limitations: Optional[str] = Field(default=None, description="Disclosed independence constraints.")
    diagnostics: List[str] = Field(default_factory=list, description="Consolidated diagnostic entries.")

