"""Dual Verification Package for Terra AI (Phase 11C).

Provides:
- Tier 1: Deterministic Policy Gate Engine for action and publication enforcement.
- Tier 2: Independent Verifier for claim entailment and evidence audit.
"""

from packages.schemas.verification import (
    DualVerificationStatus,
    IndependentVerificationReport,
    IssueCode,
    IssueSeverity,
    PublicationRecommendation,
    VerificationChecks,
    VerificationIssue,
    VerificationOutcome,
    VerificationResult,
    VerifierDecision,
)
from services.verifier.independent_verifier import IndependentVerifier
from services.verifier.policy_gate import PolicyActionCheckResult, PolicyGateEngine

__all__ = [
    "PolicyGateEngine",
    "PolicyActionCheckResult",
    "IndependentVerifier",
    "VerificationOutcome",
    "DualVerificationStatus",
    "IndependentVerificationReport",
    "VerificationResult",
    "VerifierDecision",
    "PublicationRecommendation",
    "VerificationChecks",
    "VerificationIssue",
    "IssueCode",
    "IssueSeverity",
]
