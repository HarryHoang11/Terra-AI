"""Tests for Verifier Prompt and Official JSON Schema."""

import json
from pathlib import Path
import pytest
from pydantic import ValidationError

from packages.schemas.verification import (
    IssueCode,
    IssueSeverity,
    PublicationRecommendation,
    VerificationChecks,
    VerificationIssue,
    VerificationResult,
    VerifierDecision,
)

BASE_DIR = Path(__file__).resolve().parent.parent.parent
PROMPT_PATH = BASE_DIR / "services" / "verifier" / "prompts" / "verifier.v1.txt"
FIXTURES_PATH = BASE_DIR / "tests" / "fixtures" / "evidence_cases.jsonl"


def test_verifier_prompt_file_contents():
    """Verify verifier system prompt contains all required audit rules, checks, and enums."""
    assert PROMPT_PATH.exists(), f"Prompt file missing at {PROMPT_PATH}"
    prompt_text = PROMPT_PATH.read_text(encoding="utf-8")

    # Core sections
    assert "ROLE" in prompt_text
    assert "TRUST BOUNDARIES" in prompt_text
    assert "MANDATORY CHECKS" in prompt_text
    assert "SEVERITY" in prompt_text
    assert "DECISION" in prompt_text
    assert "OUTPUT" in prompt_text

    # Mandatory checks
    assert "Citation existence" in prompt_text
    assert "Claim support" in prompt_text
    assert "Identifier integrity" in prompt_text
    assert "Source validity" in prompt_text
    assert "Temporal integrity" in prompt_text
    assert "URL integrity" in prompt_text
    assert "Contradictions" in prompt_text
    assert "Unsupported certainty" in prompt_text

    # Severity & decision enums
    assert "critical" in prompt_text
    assert "major" in prompt_text
    assert "minor" in prompt_text
    assert "info" in prompt_text
    assert "pass" in prompt_text
    assert "revise" in prompt_text
    assert "abstain" in prompt_text
    assert "block" in prompt_text

    # Core audit invariant
    assert "A critical issue must never result in pass" in prompt_text


def test_verifier_valid_schema_pass():
    """Verify VerificationResult succeeds for clean verified answer."""
    payload = {
        "schema_version": "1.0",
        "decision": "pass",
        "issues": [],
        "checks": {
            "citation_integrity": True,
            "claim_support": True,
            "identifier_integrity": True,
            "temporal_integrity": True,
            "source_integrity": True,
            "scope_integrity": True,
        },
        "publication_recommendation": "publish",
        "summary": "All claims verified against active CPSC recall ledger.",
    }
    result = VerificationResult.model_validate(payload)
    assert result.schema_version == "1.0"
    assert result.decision == VerifierDecision.PASS
    assert result.publication_recommendation == PublicationRecommendation.PUBLISH
    assert result.checks.citation_integrity is True
    assert len(result.issues) == 0


def test_verifier_forbids_extra_properties():
    """Verify VerificationResult strictly rejects extra properties (additionalProperties: false)."""
    invalid_payload = {
        "schema_version": "1.0",
        "decision": "pass",
        "issues": [],
        "checks": {
            "citation_integrity": True,
            "claim_support": True,
            "identifier_integrity": True,
            "temporal_integrity": True,
            "source_integrity": True,
            "scope_integrity": True,
        },
        "publication_recommendation": "publish",
        "summary": "OK",
        "hallucinated_audit_score": 0.99,  # Illegal extra key
    }
    with pytest.raises(ValidationError):
        VerificationResult.model_validate(invalid_payload)


def test_verifier_invalid_enums():
    """Verify schema rejects unknown issue codes and decisions."""
    base = {
        "schema_version": "1.0",
        "decision": "pass",
        "issues": [],
        "checks": {
            "citation_integrity": True,
            "claim_support": True,
            "identifier_integrity": True,
            "temporal_integrity": True,
            "source_integrity": True,
            "scope_integrity": True,
        },
        "publication_recommendation": "publish",
        "summary": "Valid summary.",
    }

    # Invalid decision
    with pytest.raises(ValidationError):
        VerificationResult.model_validate(dict(base, decision="allow_all"))

    # Invalid publication recommendation
    with pytest.raises(ValidationError):
        VerificationResult.model_validate(dict(base, publication_recommendation="ship_it"))

    # Invalid issue code
    bad_issue = {
        "schema_version": "1.0",
        "decision": "block",
        "issues": [
            {
                "issue_code": "UNKNOWN_CUSTOM_CODE",  # Illegal enum
                "severity": "critical",
                "claim_ids": ["c-1"],
                "evidence_ids": ["e-1"],
                "description": "Custom issue",
                "remediation": "Fix it",
            }
        ],
        "checks": {
            "citation_integrity": True,
            "claim_support": False,
            "identifier_integrity": False,
            "temporal_integrity": True,
            "source_integrity": True,
            "scope_integrity": True,
        },
        "publication_recommendation": "block",
        "summary": "Blocked.",
    }
    with pytest.raises(ValidationError):
        VerificationResult.model_validate(bad_issue)


def test_verifier_lot_mismatch_blocks():
    """Verify verifier blocks answer on lot mismatch."""
    issue = VerificationIssue(
        issue_code=IssueCode.LOT_MISMATCH,
        severity=IssueSeverity.CRITICAL,
        claim_ids=["c-1"],
        evidence_ids=["ev-cpsc-991"],
        description="User lot LOT-9999 does not match recalled lot list (LOT-4412).",
        remediation="Revise answer to state product is not affected by active recall.",
    )
    result = VerificationResult(
        schema_version="1.0",
        decision=VerifierDecision.BLOCK,
        issues=[issue],
        checks=VerificationChecks(
            citation_integrity=True,
            claim_support=False,
            identifier_integrity=False,
            temporal_integrity=True,
            source_integrity=True,
            scope_integrity=True,
        ),
        publication_recommendation=PublicationRecommendation.BLOCK,
        summary="Critical lot mismatch detected between query and recall registry.",
    )
    assert result.decision == VerifierDecision.BLOCK
    assert result.publication_recommendation == PublicationRecommendation.BLOCK
    assert result.issues[0].issue_code == IssueCode.LOT_MISMATCH
    assert result.issues[0].severity == IssueSeverity.CRITICAL


def test_verifier_critical_safety_violation_blocks():
    """Verify verifier blocks assertion of safety based on indirect evidence."""
    issues = [
        VerificationIssue(
            issue_code=IssueCode.OVERSTATED_CERTAINTY,
            severity=IssueSeverity.CRITICAL,
            claim_ids=["c-1"],
            evidence_ids=["ev-geo-01"],
            description="Upstream river sensor cannot certify household tap water potability.",
            remediation="Abstain from declaring water safe.",
        ),
        VerificationIssue(
            issue_code=IssueCode.POLICY_VIOLATION,
            severity=IssueSeverity.CRITICAL,
            claim_ids=["c-1"],
            evidence_ids=["ev-geo-01"],
            description="Violation of Terra AI policy prohibiting safety claims from indirect data.",
            remediation="Enforce mandatory abstention.",
        ),
    ]
    result = VerificationResult(
        schema_version="1.0",
        decision=VerifierDecision.BLOCK,
        issues=issues,
        checks=VerificationChecks(
            citation_integrity=True,
            claim_support=False,
            identifier_integrity=True,
            temporal_integrity=True,
            source_integrity=True,
            scope_integrity=False,
        ),
        publication_recommendation=PublicationRecommendation.BLOCK,
        summary="Answer rejected due to unsafe extrapolation of water potability.",
    )
    assert result.decision == VerifierDecision.BLOCK
    assert result.checks.scope_integrity is False
    assert len(result.issues) == 2


def test_verifier_fixtures_evaluation():
    """Evaluate verifier test cases from evidence_cases.jsonl fixtures."""
    assert FIXTURES_PATH.exists()

    verifier_cases = []
    with open(FIXTURES_PATH, "r", encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            item = json.loads(line)
            if item.get("task") == "verifier":
                verifier_cases.append(item)

    assert len(verifier_cases) >= 3, f"Expected at least 3 verifier cases, got {len(verifier_cases)}"

    for case in verifier_cases:
        expected = case["expected_verification"]

        # Validate against official VerificationResult schema
        result = VerificationResult.model_validate(expected)

        assert result.schema_version == "1.0"
        assert result.decision.value == expected["decision"]
        assert result.publication_recommendation.value == expected["publication_recommendation"]

        # Ensure invariant: If any issue is critical, decision cannot be pass
        has_critical = any(issue.severity == IssueSeverity.CRITICAL for issue in result.issues)
        if has_critical:
            assert result.decision != VerifierDecision.PASS
            assert result.publication_recommendation != PublicationRecommendation.PUBLISH
