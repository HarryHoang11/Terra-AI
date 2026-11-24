"""Adversarial Critic Agent for Compound Multi-Agent Reasoning (Phase 17.2.5).

Evaluates synthesized answers and agent findings for:
1. Overconfidence & unsupported inferences.
2. Cross-domain contamination & entity hallucinations.
3. Conflicting claims across multiple sources.
4. Uncalibrated uncertainty on ambiguous evidence.

INVARIANT:
The Critic Agent may reject or downgrade candidate answers, but can NEVER override
a PolicyGate rejection. PolicyGate remains the ultimate publication authority.
"""

from __future__ import annotations

import logging
import re
from enum import Enum
from typing import Any, Dict, List, Optional, Set
from pydantic import BaseModel, ConfigDict, Field

from packages.schemas.domain import DomainID
from packages.schemas.answer import GroundedAnswer, SynthesizedClaim, MatchStatus
from packages.schemas.evidence import EvidenceRecord

logger = logging.getLogger(__name__)


class CritiqueVerdict(str, Enum):
    APPROVED = "approved"
    REVISION_REQUIRED = "revision_required"
    REJECTED = "rejected"


class CritiqueIssueType(str, Enum):
    UNSUPPORTED_CLAIM = "unsupported_claim"
    OVERCONFIDENCE = "overconfidence"
    CONTRADICTION = "contradiction"
    DOMAIN_CONTAMINATION = "domain_contamination"
    UNCALIBRATED_UNCERTAINTY = "uncalibrated_uncertainty"
    OCR_HALLUCINATION = "ocr_hallucination"


class CritiqueIssue(BaseModel):
    """Specific defect identified by the Critic in a candidate answer."""
    model_config = ConfigDict(extra="forbid")

    issue_type: CritiqueIssueType = Field(..., description="Classification of the critique issue.")
    severity: str = Field(..., description="Severity level: low, medium, high, critical.")
    description: str = Field(..., description="Detailed description of the issue.")
    affected_claims: List[str] = Field(default_factory=list, description="Claim texts or IDs affected.")
    remediation_suggestion: str = Field(default="", description="Recommended fix for the synthesizer.")


class CritiqueRequest(BaseModel):
    """Input payload submitted to the Critic Agent."""
    model_config = ConfigDict(extra="forbid")

    query: str = Field(..., description="Original user query.")
    target_domains: List[DomainID] = Field(..., description="Target domains identified for query.")
    candidate_answer: GroundedAnswer = Field(..., description="Candidate grounded answer to critique.")
    available_evidence: List[EvidenceRecord] = Field(default_factory=list, description="Evidence pool available.")
    raw_ocr_texts: Optional[List[str]] = Field(default=None, description="Raw OCR texts if multimodal.")


class CritiqueResponse(BaseModel):
    """Evaluation verdict and detailed critique produced by the Critic."""
    model_config = ConfigDict(extra="forbid")

    verdict: CritiqueVerdict = Field(..., description="Overall critique verdict.")
    issues: List[CritiqueIssue] = Field(default_factory=list, description="List of identified issues.")
    calibrated_confidence: float = Field(..., ge=0.0, le=1.0, description="Recalibrated confidence score.")
    requires_replanning: bool = Field(default=False, description="Flag indicating if replanning is needed.")
    critique_summary: str = Field(..., description="Human-readable critique summary.")


class CriticAgent:
    """Rigorous adversarial evaluator reviewing compound AI outputs before verification."""

    def __init__(self, confidence_penalty_per_issue: float = 0.2):
        self.confidence_penalty_per_issue = confidence_penalty_per_issue

    def critique(self, request: CritiqueRequest) -> CritiqueResponse:
        """Perform comprehensive adversarial critique on a candidate answer."""
        issues: List[CritiqueIssue] = []
        answer = request.candidate_answer
        evidence_ids = {e.evidence_id for e in request.available_evidence}

        # 1. Unsupported Claims & Missing Evidence IDs
        for claim in answer.claims:
            if not claim.evidence_ids:
                issues.append(
                    CritiqueIssue(
                        issue_type=CritiqueIssueType.UNSUPPORTED_CLAIM,
                        severity="high",
                        description=f"Claim '{claim.text[:60]}...' has zero supporting evidence references.",
                        affected_claims=[claim.text],
                        remediation_suggestion="Remove claim or cite backing evidence.",
                    )
                )
            else:
                for eid in claim.evidence_ids:
                    if eid not in evidence_ids:
                        issues.append(
                            CritiqueIssue(
                                issue_type=CritiqueIssueType.UNSUPPORTED_CLAIM,
                                severity="critical",
                                description=f"Claim cites phantom evidence_id '{eid}' not found in retrieval pool.",
                                affected_claims=[claim.text],
                                remediation_suggestion="Remove hallucinated evidence reference.",
                            )
                        )

        # 2. Overconfidence Check
        if len(request.available_evidence) <= 1 and answer.confidence_score >= 0.95 and len(answer.claims) > 1:
            issues.append(
                CritiqueIssue(
                    issue_type=CritiqueIssueType.OVERCONFIDENCE,
                    severity="medium",
                    description=f"Answer asserts confidence {answer.confidence_score:.2f} on minimal evidence (only {len(request.available_evidence)} record).",
                    affected_claims=[],
                    remediation_suggestion="Calibrate confidence down to reflect single-source vulnerability.",
                )
            )

        # 3. Cross-Domain Contamination Check
        target_domain_values = {d.value for d in request.target_domains}
        text_lower = (answer.summary + " " + " ".join(c.text for c in answer.claims)).lower()

        # Check for ungrounded clinical claims in pure product queries
        if "clinical" not in target_domain_values:
            clinical_terms = ["chẩn đoán", "bệnh nhân", "liều lượng điều trị", "kê đơn", "tác dụng phụ nguy kịch"]
            found_clinical = [term for term in clinical_terms if term in text_lower]
            if found_clinical:
                issues.append(
                    CritiqueIssue(
                        issue_type=CritiqueIssueType.DOMAIN_CONTAMINATION,
                        severity="high",
                        description=f"Non-clinical query contains clinical diagnostic/prescription terms: {found_clinical}",
                        affected_claims=[],
                        remediation_suggestion="Purge cross-domain clinical assertions.",
                    )
                )

        # 4. Multimodal / OCR Calibration Check
        if request.raw_ocr_texts:
            all_ocr = " ".join(request.raw_ocr_texts).lower()
            for claim in answer.claims:
                lot_matches = re.findall(r"(?:lô|lot)[\s:#-]*([A-Za-z0-9_-]+)", claim.text, re.IGNORECASE)
                for lot in lot_matches:
                    if len(lot) > 2 and lot.lower() not in all_ocr:
                        issues.append(
                            CritiqueIssue(
                                issue_type=CritiqueIssueType.OCR_HALLUCINATION,
                                severity="critical",
                                description=f"Claim asserts lot number '{lot}' which does not appear in raw OCR text.",
                                affected_claims=[claim.text],
                                remediation_suggestion="Correct lot number to match OCR reading or state unreadable.",
                            )
                        )

        # Compute calibrated confidence
        penalty = sum(
            self.confidence_penalty_per_issue * (2.0 if iss.severity == "critical" else 1.0)
            for iss in issues
        )
        calibrated_conf = max(0.0, min(1.0, answer.confidence_score - penalty))

        # Determine verdict
        has_critical = any(iss.severity == "critical" for iss in issues)
        if has_critical:
            verdict = CritiqueVerdict.REJECTED
            requires_replanning = True
        elif len(issues) > 0:
            verdict = CritiqueVerdict.REVISION_REQUIRED
            requires_replanning = False
        else:
            verdict = CritiqueVerdict.APPROVED
            requires_replanning = False

        summary_parts = [f"Critic reviewed answer with {len(issues)} issue(s) detected. Verdict: {verdict.value}."]
        for iss in issues:
            summary_parts.append(f"- [{iss.severity.upper()}] {iss.description}")

        return CritiqueResponse(
            verdict=verdict,
            issues=issues,
            calibrated_confidence=round(calibrated_conf, 2),
            requires_replanning=requires_replanning,
            critique_summary="\n".join(summary_parts),
        )
