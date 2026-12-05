"""Orchestrator Answer Publisher Service with Fail-Closed Policy Enforcement.

End-to-end publishing pipeline that bridges:
- Evidence Retrieval & Database Repository
- Candidate Grounded Syntheses
- LLM Verifier execution with timeout guards
- Deterministic Code-Level PolicyGateEngine
- Privacy-Preserving Cryptographic Audit Logger
- Safe Fallback generation guaranteeing unverified content is NEVER published.
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Literal, Optional, Protocol
from pydantic import BaseModel, ConfigDict, Field

from packages.audit.privacy_logger import PrivacyAuditLogger
from packages.schemas.answer import GroundedAnswer, MatchStatus
from packages.schemas.evidence import EvidenceRecord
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
from services.verifier.policy_gate import PolicyGateEngine

logger = logging.getLogger(__name__)

SAFE_FALLBACK_ADVISORY = (
    "Thông báo an toàn: Nội dung yêu cầu không thể được công bố do không vượt qua "
    "tiêu chuẩn kiểm định bằng chứng độc lập của Terra AI. Vui lòng đối chiếu với "
    "thông báo chính thức từ cơ quan quản lý hoặc nhà sản xuất."
)


from services.retrieval.repository_contract import DatabaseConnectionError
from enum import Enum


class PublicationVerdict(str, Enum):
    """Explicit verdict outcome for centralized publication authorization."""
    APPROVED = "APPROVED"
    BLOCKED = "BLOCKED"
    REQUIRES_REVIEW = "REQUIRES_REVIEW"
    AUTHORIZATION_FAILED = "AUTHORIZATION_FAILED"
    SYSTEM_ERROR = "SYSTEM_ERROR"


class PublicationAuthorization(BaseModel):
    """Centralized, audited publication authorization envelope (Phase 17.2.9 P0 Remediation)."""
    model_config = ConfigDict(extra="forbid")

    authorized: bool = Field(..., description="Master fail-closed release flag.")
    verdict: PublicationVerdict = Field(..., description="Explicit publication verdict.")
    reasons: List[str] = Field(default_factory=list, description="Reasoning or defect explanations.")
    safe_output_text: str = Field(..., description="Safe user-facing summary or fallback advisory.")
    diagnostics: Dict[str, Any] = Field(default_factory=dict, description="Diagnostic audit metadata.")


def authorize_publication(
    gate_result: Optional[VerificationResult],
    critic_result: Optional[Any] = None,
    candidate_answer: Optional[GroundedAnswer] = None,
    tenant_context: Optional[Dict[str, Any]] = None,
    verifier_result: Optional[Any] = None,
    safe_fallback_text: str = SAFE_FALLBACK_ADVISORY,
) -> PublicationAuthorization:
    """Centralized Publication Authorization Function (Phase 17.2.9 P0 Remediation).
    
    Invariants:
    1. Gate Approval: gate_result MUST NOT be None and must have decision == PASS and recommendation == PUBLISH.
    2. Critic Non-Rejection: If critic_result is present, its verdict MUST NOT be REJECTED.
    3. Verifier Pass: If verifier_result is present, outcome MUST be PASS (Tier 2).
    4. Candidate Integrity: Candidate must not be in abstention and match_status != INSUFFICIENT_EVIDENCE.
    5. Tenant Scoping: Tenant context MUST NOT indicate authorization failure or cross-tenant leakage.
    6. Fail-Closed: Any missing gate, unhandled exception, or rejection returns authorized=False.
    """
    reasons: List[str] = []
    diagnostics: Dict[str, Any] = {}

    # 1. Gate evaluation check (Fail-Closed)
    if gate_result is None:
        return PublicationAuthorization(
            authorized=False,
            verdict=PublicationVerdict.SYSTEM_ERROR,
            reasons=["PolicyGate evaluation result is missing (system crash or null evaluation)."],
            safe_output_text=safe_fallback_text,
            diagnostics={"error": "gate_result_is_none"},
        )

    diagnostics["gate_decision"] = gate_result.decision.value if hasattr(gate_result.decision, "value") else str(gate_result.decision)
    diagnostics["gate_recommendation"] = (
        gate_result.publication_recommendation.value
        if hasattr(gate_result.publication_recommendation, "value")
        else str(gate_result.publication_recommendation)
    )

    if gate_result.decision != VerifierDecision.PASS:
        reasons.append(f"PolicyGate rejected with decision={diagnostics['gate_decision']}.")
        for iss in gate_result.issues:
            reasons.append(f"PolicyGate [{getattr(iss, 'issue_code', 'issue')}]: {getattr(iss, 'description', '')}")
        v_verdict = (
            PublicationVerdict.REQUIRES_REVIEW
            if gate_result.decision == VerifierDecision.REVISE
            else PublicationVerdict.BLOCKED
        )
        return PublicationAuthorization(
            authorized=False,
            verdict=v_verdict,
            reasons=reasons,
            safe_output_text=safe_fallback_text,
            diagnostics=diagnostics,
        )

    if gate_result.publication_recommendation == PublicationRecommendation.BLOCK:
        reasons.append("PolicyGate publication recommendation is BLOCK.")
        for iss in gate_result.issues:
            reasons.append(f"PolicyGate [{getattr(iss, 'issue_code', 'issue')}]: {getattr(iss, 'description', '')}")
        return PublicationAuthorization(
            authorized=False,
            verdict=PublicationVerdict.BLOCKED,
            reasons=reasons,
            safe_output_text=safe_fallback_text,
            diagnostics=diagnostics,
        )

    if gate_result.publication_recommendation in (PublicationRecommendation.REVISE, PublicationRecommendation.ABSTAIN):
        reasons.append(f"PolicyGate publication recommendation is {diagnostics['gate_recommendation']}.")
        for iss in gate_result.issues:
            reasons.append(f"PolicyGate [{getattr(iss, 'issue_code', 'issue')}]: {getattr(iss, 'description', '')}")
        v_verdict = (
            PublicationVerdict.REQUIRES_REVIEW
            if gate_result.publication_recommendation == PublicationRecommendation.REVISE
            else PublicationVerdict.BLOCKED
        )
        return PublicationAuthorization(
            authorized=False,
            verdict=v_verdict,
            reasons=reasons,
            safe_output_text=safe_fallback_text,
            diagnostics=diagnostics,
        )

    # 2. Adversarial Critic check (Veto Authority)
    if critic_result is not None:
        c_verdict = getattr(critic_result, "verdict", None)
        c_verdict_str = c_verdict.value if hasattr(c_verdict, "value") else str(c_verdict)
        diagnostics["critic_verdict"] = c_verdict_str
        if c_verdict_str.lower() in ("rejected", "reject"):
            reasons.append("Adversarial Critic REJECTED publication.")
            c_issues = getattr(critic_result, "issues", [])
            for iss in c_issues:
                reasons.append(f"Critic [{getattr(iss, 'issue_type', 'critique')}]: {getattr(iss, 'description', '')}")
            return PublicationAuthorization(
                authorized=False,
                verdict=PublicationVerdict.BLOCKED,
                reasons=reasons,
                safe_output_text=safe_fallback_text,
                diagnostics=diagnostics,
            )

    # 3. Verifier result check (Tier 2 if supplied)
    if verifier_result is not None:
        v_outcome = getattr(verifier_result, "outcome", None)
        if v_outcome is not None:
            v_outcome_str = v_outcome.value if hasattr(v_outcome, "value") else str(v_outcome)
            diagnostics["verifier_outcome"] = v_outcome_str
            if v_outcome_str.lower() == "error":
                return PublicationAuthorization(
                    authorized=False,
                    verdict=PublicationVerdict.SYSTEM_ERROR,
                    reasons=["Tier 2 Verifier encountered a system execution error."],
                    safe_output_text=safe_fallback_text,
                    diagnostics=diagnostics,
                )
            if v_outcome_str.lower() != "pass":
                reasons.append(f"Tier 2 Verifier failed with outcome={v_outcome_str}.")
                return PublicationAuthorization(
                    authorized=False,
                    verdict=PublicationVerdict.BLOCKED,
                    reasons=reasons,
                    safe_output_text=safe_fallback_text,
                    diagnostics=diagnostics,
                )
        v_decision = getattr(verifier_result, "decision", None)
        if v_decision is not None and v_decision != VerifierDecision.PASS:
            reasons.append("Tier 2 Verifier decision was not PASS.")
            return PublicationAuthorization(
                authorized=False,
                verdict=PublicationVerdict.BLOCKED,
                reasons=reasons,
                safe_output_text=safe_fallback_text,
                diagnostics=diagnostics,
            )

    # 4. Candidate answer content invariants
    if candidate_answer is not None:
        if getattr(candidate_answer, "abstention", False):
            return PublicationAuthorization(
                authorized=False,
                verdict=PublicationVerdict.BLOCKED,
                reasons=["Candidate answer declared principled abstention (insufficient or conflicting evidence)."],
                safe_output_text=candidate_answer.summary or safe_fallback_text,
                diagnostics=diagnostics,
            )
        if candidate_answer.match_status == MatchStatus.INSUFFICIENT_EVIDENCE:
            return PublicationAuthorization(
                authorized=False,
                verdict=PublicationVerdict.BLOCKED,
                reasons=["Candidate answer marked INSUFFICIENT_EVIDENCE."],
                safe_output_text=candidate_answer.summary or safe_fallback_text,
                diagnostics=diagnostics,
            )

    # 5. Multi-Tenant context check
    if tenant_context is not None:
        if (
            tenant_context.get("is_authorized") is False
            or tenant_context.get("authorized") is False
            or tenant_context.get("tenant_mismatch") is True
        ):
            return PublicationAuthorization(
                authorized=False,
                verdict=PublicationVerdict.AUTHORIZATION_FAILED,
                reasons=["Tenant authorization failed: security context unauthorized or cross-tenant query mismatch."],
                safe_output_text="[SECURITY_ALERT] Quyền truy cập tenant bị từ chối.",
                diagnostics=diagnostics,
            )
        req_tenant = tenant_context.get("tenant_id")
        rec_tenants = tenant_context.get("evidence_tenants")
        if req_tenant and rec_tenants:
            for rt in rec_tenants:
                if rt not in (None, "", "public", "default", req_tenant):
                    return PublicationAuthorization(
                        authorized=False,
                        verdict=PublicationVerdict.AUTHORIZATION_FAILED,
                        reasons=[f"Cross-tenant data exposure prevented: requested '{req_tenant}', found '{rt}'."],
                        safe_output_text="[SECURITY_ALERT] Quyền truy cập tenant bị từ chối.",
                        diagnostics=diagnostics,
                    )

    # All checks passed
    return PublicationAuthorization(
        authorized=True,
        verdict=PublicationVerdict.APPROVED,
        reasons=["All publication safety gates passed."],
        safe_output_text=candidate_answer.summary if candidate_answer else "Approved for publication.",
        diagnostics=diagnostics,
    )


class VerifierTimeoutError(Exception):
    """Raised when the evidence verifier exceeds execution timeout threshold."""
    pass


class EvidenceRepository(Protocol):
    """Protocol for fetching evidence ledger records."""
    def get_records_by_ids(self, evidence_ids: List[str], tenant_id: Optional[str] = None) -> List[EvidenceRecord]:
        ...


class PublishRequest(BaseModel):
    """Input request envelope for publishing a candidate grounded answer."""
    model_config = ConfigDict(extra="forbid")

    request_id: str = Field(..., description="Unique correlation request identifier.")
    candidate_answer: GroundedAnswer = Field(..., description="The synthesized answer proposed for publication.")
    user_query_context: Dict[str, Any] = Field(default_factory=dict, description="Context such as user_lot or user_barcode.")
    provided_evidence: Optional[List[EvidenceRecord]] = Field(
        default=None,
        description="Explicit evidence records supplied with request (bypasses DB if present).",
    )
    critic_result: Optional[Any] = Field(
        default=None,
        description="Optional Adversarial Critic response with critique verdict and calibrated score.",
    )
    tenant_context: Optional[Dict[str, Any]] = Field(
        default=None,
        description="Optional tenant security context enforcing multi-tenant isolation.",
    )


class PublishResponse(BaseModel):
    """Response envelope for the answer publishing pipeline."""
    model_config = ConfigDict(extra="forbid")

    request_id: str = Field(..., description="Correlation request identifier.")
    can_publish: bool = Field(..., description="Master fail-closed release flag.")
    status: Literal["published", "blocked", "rejected", "error"] = Field(
        ...,
        description="Publication outcome status.",
    )
    published_answer: Optional[GroundedAnswer] = Field(
        default=None,
        description="The approved answer payload; guaranteed None if unverified or blocked.",
    )
    fallback_response: Optional[str] = Field(
        default=None,
        description="Safe advisory message provided when publication is withheld.",
    )
    verification_result: VerificationResult = Field(
        ...,
        description="Full audit verdict produced by PolicyGateEngine.",
    )
    audit_event_id: str = Field(..., description="Chained cryptographic audit entry ID.")
    error_message: Optional[str] = Field(default=None, description="Diagnostic error details if crashed or failed.")
    dual_verification: Optional[DualVerificationStatus] = Field(
        default=None,
        description="Consolidated dual verification audit payload (Tier 1 & Tier 2).",
    )
    authorization: Optional[PublicationAuthorization] = Field(
        default=None,
        description="Centralized publication authorization verdict and diagnostics.",
    )

    request_id: str = Field(..., description="Correlation request identifier.")
    can_publish: bool = Field(..., description="Master fail-closed release flag.")
    status: Literal["published", "blocked", "rejected", "error"] = Field(
        ...,
        description="Publication outcome status.",
    )
    published_answer: Optional[GroundedAnswer] = Field(
        default=None,
        description="The approved answer payload; guaranteed None if unverified or blocked.",
    )
    fallback_response: Optional[str] = Field(
        default=None,
        description="Safe advisory message provided when publication is withheld.",
    )
    verification_result: VerificationResult = Field(
        ...,
        description="Full audit verdict produced by PolicyGateEngine.",
    )
    audit_event_id: str = Field(..., description="Chained cryptographic audit entry ID.")
    error_message: Optional[str] = Field(default=None, description="Diagnostic error details if crashed or failed.")
    dual_verification: Optional[DualVerificationStatus] = Field(
        default=None,
        description="Consolidated dual verification audit payload (Tier 1 & Tier 2).",
    )


class AnswerPublisherService:
    """Production service coordinating end-to-end verification and answer publication."""

    def __init__(
        self,
        policy_gate: Optional[PolicyGateEngine] = None,
        independent_verifier: Optional[IndependentVerifier] = None,
        audit_logger: Optional[PrivacyAuditLogger] = None,
        evidence_repository: Optional[EvidenceRepository] = None,
        safe_fallback_text: str = SAFE_FALLBACK_ADVISORY,
    ):
        self.policy_gate = policy_gate or PolicyGateEngine()
        self.independent_verifier = independent_verifier or IndependentVerifier()
        self.audit_logger = audit_logger or PrivacyAuditLogger()
        self.evidence_repository = evidence_repository
        self.safe_fallback_text = safe_fallback_text

    def publish_answer(
        self,
        request: PublishRequest,
        llm_verifier_func: Optional[Any] = None,
    ) -> PublishResponse:
        """Publish candidate answer with end-to-end policy gate, verifier, and audit guarantees.
        
        Fail-Closed Invariants:
        1. If evidence repository raises DatabaseConnectionError, halt with status='error' and can_publish=False.
        2. If verifier times out or raises an exception, halt fail-closed with can_publish=False.
        3. If PolicyGateEngine rejects or flags critical issues, halt with can_publish=False.
        4. If can_publish=False, published_answer is GUARANTEED to be None.
        5. Every attempt, approved or blocked, is cryptographically logged with PII sanitized.
        """
        request_id = request.request_id
        candidate = request.candidate_answer
        context = request.user_query_context
        tenant_ctx = request.tenant_context or context
        req_tenant = tenant_ctx.get("tenant_id") if isinstance(tenant_ctx, dict) else None

        # Step 1: Retrieve Evidence Records from Repository or Request (Immutable Snapshot)
        evidence_registry: List[EvidenceRecord] = []
        try:
            if request.provided_evidence is not None:
                evidence_registry = [rec.model_copy(deep=True) for rec in request.provided_evidence]
            elif self.evidence_repository is not None:
                needed_ids = [c.evidence_id for c in candidate.citations]
                raw_records = self.evidence_repository.get_records_by_ids(needed_ids, tenant_id=req_tenant)
                evidence_registry = [rec.model_copy(deep=True) for rec in raw_records]
            else:
                evidence_registry = []
        except Exception as repo_err:
            # P0 Fail-Closed: Database disconnect or repository failure
            logger.error("Evidence repository error during publish: %s", repo_err)
            crash_verdict = VerificationResult(
                schema_version="1.0",
                decision=VerifierDecision.BLOCK,
                issues=[
                    VerificationIssue(
                        issue_code=IssueCode.POLICY_VIOLATION,
                        severity=IssueSeverity.CRITICAL,
                        claim_ids=[],
                        evidence_ids=[],
                        description=f"Evidence repository disconnect: {repo_err}",
                        remediation="Restore database connection. Publication halted fail-closed.",
                    )
                ],
                checks=VerificationChecks(
                    citation_integrity=False,
                    claim_support=False,
                    identifier_integrity=False,
                    temporal_integrity=False,
                    source_integrity=False,
                    scope_integrity=False,
                ),
                publication_recommendation=PublicationRecommendation.BLOCK,
                summary=f"Database disconnection failure: {repo_err}",
            )
            audit_id = "audit-error"
            try:
                audit_entry = self.audit_logger.record_event(
                    request_id=request_id,
                    component="publisher",
                    raw_text=f"Database disconnection: {repo_err}",
                    metadata={"status": "error", "can_publish": False},
                )
                audit_id = audit_entry.audit_id
            except Exception as audit_err:
                logger.warning("Publisher fallback audit emit failed for DB crash (%s): %s", request_id, audit_err)

            return PublishResponse(
                request_id=request_id,
                can_publish=False,
                status="error",
                published_answer=None,
                fallback_response=self.safe_fallback_text,
                verification_result=crash_verdict,
                audit_event_id=audit_id,
                error_message=f"Evidence repository failure: {repo_err}",
            )

        # Step 2: Execute LLM Verifier (Optional / Guarded with Timeout)
        llm_verdict: Optional[VerificationResult] = None
        if llm_verifier_func is not None:
            try:
                llm_verdict = llm_verifier_func(candidate, evidence_registry, context)
            except Exception as verifier_err:
                logger.error("Verifier failure or timeout during publish: %s", verifier_err)
                timeout_verdict = VerificationResult(
                    schema_version="1.0",
                    decision=VerifierDecision.BLOCK,
                    issues=[
                        VerificationIssue(
                            issue_code=IssueCode.POLICY_VIOLATION,
                            severity=IssueSeverity.CRITICAL,
                            claim_ids=[],
                            evidence_ids=[],
                            description=f"Verifier error or timeout: {verifier_err}",
                            remediation="Retry verifier or investigate service latency.",
                        )
                    ],
                    checks=VerificationChecks(
                        citation_integrity=False,
                        claim_support=False,
                        identifier_integrity=False,
                        temporal_integrity=False,
                        source_integrity=False,
                        scope_integrity=False,
                    ),
                    publication_recommendation=PublicationRecommendation.BLOCK,
                    summary=f"Verifier failed: {verifier_err}",
                )
                audit_id = "audit-verifier-error"
                try:
                    audit_entry = self.audit_logger.record_event(
                        request_id=request_id,
                        component="publisher",
                        raw_text=f"Verifier failure: {verifier_err}",
                        metadata={"status": "error", "can_publish": False},
                    )
                    audit_id = audit_entry.audit_id
                except Exception as audit_err:
                    logger.warning("Publisher fallback audit emit failed for verifier crash (%s): %s", request_id, audit_err)

                return PublishResponse(
                    request_id=request_id,
                    can_publish=False,
                    status="error",
                    published_answer=None,
                    fallback_response=self.safe_fallback_text,
                    verification_result=timeout_verdict,
                    audit_event_id=audit_id,
                    error_message=f"Verifier execution error: {verifier_err}",
                )

        # Step 3: Tier 1 - Independent Deterministic Policy Gate Evaluation (Fail-Closed)
        try:
            policy_verdict = self.policy_gate.evaluate(
                candidate_answer=candidate,
                evidence_registry=evidence_registry,
                user_query_context=context,
                llm_verifier_result=llm_verdict,
            )
        except Exception as gate_err:
            logger.error("PolicyGate evaluation crashed: %s. Failing closed.", gate_err)
            policy_verdict = VerificationResult(
                schema_version="1.0",
                decision=VerifierDecision.BLOCK,
                issues=[
                    VerificationIssue(
                        issue_code=IssueCode.POLICY_VIOLATION,
                        severity=IssueSeverity.CRITICAL,
                        claim_ids=[],
                        evidence_ids=[],
                        description=f"PolicyGate evaluation crashed: {gate_err}",
                        remediation="Investigate policy gate runtime exception. Failing closed.",
                    )
                ],
                checks=VerificationChecks(
                    citation_integrity=False,
                    claim_support=False,
                    identifier_integrity=False,
                    temporal_integrity=False,
                    source_integrity=False,
                    scope_integrity=False,
                ),
                publication_recommendation=PublicationRecommendation.BLOCK,
                summary=f"PolicyGate crash: {gate_err}",
            )

        # Step 4: Tier 2 - Independent Evidence and Claim Verifier
        verifier_report = self.independent_verifier.verify(
            candidate_answer=candidate,
            evidence_registry=evidence_registry,
            user_query=context.get("user_query"),
            user_query_context=context,
            failed_step_evidence_ids=set(context.get("failed_step_evidence_ids", [])),
        )

        # Step 5: Dual Verification Decision Reconciliation & Centralized Authorization
        if isinstance(tenant_ctx, dict) and "evidence_tenants" not in tenant_ctx:
            tenant_ctx["evidence_tenants"] = [getattr(r, "tenant_id", None) for r in evidence_registry if getattr(r, "tenant_id", None)]

        auth = authorize_publication(
            gate_result=policy_verdict,
            critic_result=request.critic_result,
            candidate_answer=candidate,
            tenant_context=tenant_ctx,
            verifier_result=verifier_report,
            safe_fallback_text=self.safe_fallback_text,
        )
        can_publish = auth.authorized

        # Consolidated status & verification payload
        if can_publish:
            status = "published"
            published_answer = candidate.model_copy(deep=True)
            fallback = None
            consolidated_vr = policy_verdict
        else:
            published_answer = None
            fallback = self.safe_fallback_text

            # Enforce confidence bound when publication is withheld
            candidate.confidence_score = min(candidate.confidence_score, 0.50)
            if candidate.calibrated_confidence is not None:
                candidate.calibrated_confidence = min(candidate.calibrated_confidence, 0.50)

            if auth.verdict == PublicationVerdict.SYSTEM_ERROR or verifier_report.outcome == VerificationOutcome.ERROR:
                status = "error"
                consolidated_vr = verifier_report.verification_result if verifier_report.outcome == VerificationOutcome.ERROR else policy_verdict
            elif auth.verdict in (PublicationVerdict.BLOCKED, PublicationVerdict.REQUIRES_REVIEW):
                status = "blocked"
                consolidated_vr = policy_verdict
            elif auth.verdict == PublicationVerdict.AUTHORIZATION_FAILED:
                status = "blocked"
                consolidated_vr = policy_verdict
            else:
                status = "rejected"
                consolidated_vr = policy_verdict

        dual_status = DualVerificationStatus(
            tier1_policy_verdict=policy_verdict,
            tier2_verifier_outcome=verifier_report.outcome,
            tier2_verifier_result=verifier_report.verification_result,
            can_publish=can_publish,
            independence_limitations=verifier_report.independence_limitations,
            diagnostics=verifier_report.diagnostics,
        )

        # Step 6: Cryptographic Privacy Audit Logging (Mandatory Fail-Closed Invariant)
        try:
            audit_entry = self.audit_logger.record_event(
                request_id=request_id,
                component="publisher",
                raw_text=f"Publication verdict for query: {candidate.summary}",
                metadata={
                    "status": status,
                    "can_publish": can_publish,
                    "tier1_decision": policy_verdict.decision.value,
                    "tier2_outcome": verifier_report.outcome.value,
                    "issues_count": len(policy_verdict.issues) + len(verifier_report.verification_result.issues),
                },
            )
            audit_id = audit_entry.audit_id
        except Exception as audit_err:
            logger.critical("Mandatory audit logging failed: %s. HALTING publication fail-closed.", audit_err)
            return PublishResponse(
                request_id=request_id,
                can_publish=False,
                status="error",
                published_answer=None,
                fallback_response=self.safe_fallback_text,
                verification_result=consolidated_vr,
                audit_event_id="audit-write-failed",
                error_message=f"Mandatory audit logging failed: {audit_err}. Publication halted fail-closed.",
                dual_verification=dual_status,
            )

        return PublishResponse(
            request_id=request_id,
            can_publish=can_publish,
            status=status,
            published_answer=published_answer,
            fallback_response=fallback,
            verification_result=consolidated_vr,
            audit_event_id=audit_entry.audit_id,
            error_message=None,
            dual_verification=dual_status,
            authorization=auth,
        )

