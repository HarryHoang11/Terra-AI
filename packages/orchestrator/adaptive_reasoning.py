"""Adaptive Reasoning Engine for Compound AI Intelligence (Phase 17.2.5).

Coordinates:
1. Unified Query Understanding (QueryNormalizer).
2. Dynamic Adaptive Planning & Replanning Loop on Empty Evidence.
3. Multi-Agent & Retriever Coordination.
4. Adversarial Critic Agent Evaluation.
5. Absolute Policy Gate Enforcement (Policy Gate Supremacy: Multi-Agent vote NEVER overrides Gate).
"""

from __future__ import annotations

import logging
import time
import uuid
from typing import Any, Dict, List, Optional, Set
from pydantic import BaseModel, ConfigDict, Field

from packages.agents.critic import CriticAgent, CritiqueRequest, CritiqueResponse, CritiqueVerdict
from packages.agents.query_normalizer import QueryNormalizer
from packages.memory.grounded_memory import GroundedKnowledgeMemory
from packages.orchestrator.language_controller import LanguageController
from packages.providers.llm import BaseLLMProvider
from packages.providers.ollama import CentralModelManager
from packages.schemas.answer import (
    ClaimType,
    EpistemicStatus,
    GroundedAnswer,
    GroundedCitation,
    MatchStatus,
    SynthesizedClaim,
)
from packages.schemas.domain import DomainID
from packages.schemas.evidence import EvidenceRecord, ReviewStatus
from packages.schemas.verification import VerifierDecision, VerificationResult, IssueCode, IssueSeverity, VerificationIssue, VerificationChecks, PublicationRecommendation
from packages.orchestrator.publisher import authorize_publication, PublicationVerdict, PublicationAuthorization
from services.retrieval.adaptive_selector import AdaptiveRetrievalEngine
from services.retrieval.repository_contract import EvidenceRepositoryContract
from services.verifier.policy_gate import PolicyGateEngine

logger = logging.getLogger(__name__)


class AdaptivePlanStep(BaseModel):
    """Individual execution step in an adaptive reasoning plan."""
    model_config = ConfigDict(extra="forbid")

    step_id: str = Field(default_factory=lambda: f"stp_{uuid.uuid4().hex[:8]}")
    domain: DomainID
    action: str
    parameters: Dict[str, Any] = Field(default_factory=dict)
    depends_on: List[str] = Field(default_factory=list, description="IDs of prior steps this step depends upon.")
    executed: bool = Field(default=False)
    results_count: int = Field(default=0)


class AdaptiveReasoningPlan(BaseModel):
    """Dynamic multi-step plan with revision tracking."""
    model_config = ConfigDict(extra="forbid")

    plan_id: str = Field(default_factory=lambda: f"pln_{uuid.uuid4().hex[:8]}")
    query: str
    target_domains: List[DomainID]
    steps: List[AdaptivePlanStep]
    revision_count: int = Field(default=0)
    replan_reasons: List[str] = Field(default_factory=list)


class AdaptiveReasoningResult(BaseModel):
    """Complete, audited result produced by the Adaptive Reasoning Engine."""
    model_config = ConfigDict(extra="forbid")

    execution_id: str = Field(default_factory=lambda: f"exe_{uuid.uuid4().hex[:8]}")
    query: str
    target_domains: List[DomainID]
    plan: AdaptiveReasoningPlan
    evidence_gathered: List[EvidenceRecord]
    candidate_answer: GroundedAnswer
    critique: Optional[CritiqueResponse] = None
    verification_result: VerificationResult
    published: bool
    final_output_text: str
    latency_ms: float
    authorization: Optional[PublicationAuthorization] = None
    metadata: Dict[str, Any] = Field(default_factory=dict)


class AdaptiveReasoningEngine:
    """Core compound AI orchestrator executing query understanding, adaptive replanning, critique, and verified gate."""

    def __init__(
        self,
        repository: EvidenceRepositoryContract,
        policy_gate: Optional[PolicyGateEngine] = None,
        critic: Optional[CriticAgent] = None,
        query_normalizer: Optional[QueryNormalizer] = None,
        adaptive_retrieval: Optional[AdaptiveRetrievalEngine] = None,
        max_replan_attempts: int = 2,
        llm_provider: Optional[BaseLLMProvider] = None,
        language_controller: Optional[LanguageController] = None,
        memory: Optional[GroundedKnowledgeMemory] = None,
    ):
        self.repository = repository
        self.policy_gate = policy_gate or PolicyGateEngine()
        self.critic = critic or CriticAgent()
        self.query_normalizer = query_normalizer or QueryNormalizer()
        self.adaptive_retrieval = adaptive_retrieval or AdaptiveRetrievalEngine(repository=repository)
        self.max_replan_attempts = max_replan_attempts
        self.llm_provider = llm_provider or CentralModelManager.get_provider()
        self.language_controller = language_controller or LanguageController()
        self.memory = memory or GroundedKnowledgeMemory()

    def synthesize_with_local_llm(
        self,
        query: str,
        evidence_pool: List[EvidenceRecord],
        explicit_language: Optional[str] = None,
    ) -> Optional[str]:
        """Generate a language-compliant local DeepSeek synthesis bound to verified evidence."""
        from packages.orchestrator.reasoning_engine import DeepSeekReasoningEngine

        if not evidence_pool:
            return None
        ev_text = "\n".join(
            f"[{r.evidence_id}] status={getattr(r.review_status, 'value', r.review_status)} "
            f"lot={r.lot_or_barcode} publisher={r.publisher}"
            for r in evidence_pool[:8]
        )
        engine = DeepSeekReasoningEngine(
            llm_provider=self.llm_provider,
            language_controller=self.language_controller,
            policy_gate=self.policy_gate,
            memory=self.memory,
        )
        res = engine.reason(query=query, evidence_context=ev_text, explicit_language=explicit_language)
        return res.answer_text

    def execute(
        self,
        query: str,
        image_bytes: Optional[bytes] = None,
        user_roles: Optional[List[str]] = None,
        tenant_id: Optional[str] = None,
    ) -> AdaptiveReasoningResult:
        """Execute end-to-end adaptive compound reasoning."""
        t0 = time.perf_counter()

        # Step 1: Unified Query Understanding
        norm_result = self.query_normalizer.normalize(query)
        target_domains = norm_result.detected_domains or [DomainID.PRODUCT]

        resolved_tenant_id = tenant_id
        # Check explicit invalid empty/whitespace tenant_id before any fallback
        if tenant_id is not None and (not isinstance(tenant_id, str) or not tenant_id.strip()):
            resolved_tenant_id = "__INVALID_EMPTY_TENANT__"
        elif not resolved_tenant_id:
            resolved_tenant_id = getattr(norm_result, "tenant_id", None)
            if not resolved_tenant_id and user_roles:
                for r in user_roles:
                    if r.startswith("tenant_"):
                        resolved_tenant_id = r
                        break

        if resolved_tenant_id is not None and resolved_tenant_id != "__INVALID_EMPTY_TENANT__":
            resolved_tenant_id = resolved_tenant_id.strip()

        # Step 2: Initial Plan Formulation
        plan = self._formulate_initial_plan(query, norm_result, target_domains, tenant_id=resolved_tenant_id)

        # Step 3: Retrieval & Dynamic Replanning Loop
        evidence_pool: List[EvidenceRecord] = []
        for attempt in range(self.max_replan_attempts + 1):
            evidence_pool = self._execute_plan_retrieval(plan)
            if evidence_pool or attempt >= self.max_replan_attempts:
                break

            # Dynamic Replanning: zero evidence found, broaden keywords or fall back
            replan_reason = f"Attempt {attempt + 1}: Zero evidence returned. Broadening query and relaxing filters."
            logger.info("AdaptiveReasoning: %s", replan_reason)
            plan.replan_reasons.append(replan_reason)
            plan.revision_count += 1
            self._replan_broadened(plan, norm_result)

        # Step 4: Synthesize Candidate GroundedAnswer
        candidate_answer = self._synthesize_candidate(query, norm_result, target_domains, evidence_pool)

        # Step 5: Adversarial Critic Evaluation
        critique_req = CritiqueRequest(
            query=query,
            target_domains=target_domains,
            candidate_answer=candidate_answer,
            available_evidence=evidence_pool,
            raw_ocr_texts=[norm_result.normalized_query] if image_bytes else None,
        )
        critique_res = self.critic.critique(critique_req)

        # Apply Critic calibration to candidate
        if critique_res.verdict == CritiqueVerdict.REVISION_REQUIRED:
            candidate_answer.confidence_score = critique_res.calibrated_confidence
            candidate_answer.calibrated_confidence = critique_res.calibrated_confidence
            for iss in critique_res.issues:
                candidate_answer.evidence_limits.append(f"Critic note: {iss.description}")

        # Step 6: Policy Gate Supremacy & Fail-Closed Evaluation
        gate_context = {
            "user_roles": user_roles or ["analyst"],
            "user_query": query,
            "target_domains": [d.value for d in target_domains],
        }
        if norm_result.patient_id:
            gate_context["patient_id"] = norm_result.patient_id
        if norm_result.lot:
            gate_context["user_lot"] = norm_result.lot
        if norm_result.barcode:
            gate_context["user_barcode"] = norm_result.barcode

        try:
            gate_result = self.policy_gate.evaluate(
                candidate_answer=candidate_answer,
                evidence_registry=evidence_pool,
                user_query_context=gate_context,
            )
        except Exception as gate_err:
            logger.error("AdaptiveReasoning: PolicyGate execution crashed: %s. Failing closed.", gate_err)
            gate_result = VerificationResult(
                schema_version="1.0",
                decision=VerifierDecision.BLOCK,
                issues=[
                    VerificationIssue(
                        issue_code=IssueCode.POLICY_VIOLATION,
                        severity=IssueSeverity.CRITICAL,
                        claim_ids=[],
                        evidence_ids=[],
                        description=f"PolicyGate evaluation crashed: {gate_err}",
                        remediation="Failing closed due to policy gate evaluation exception.",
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
                summary=f"PolicyGate crashed: {gate_err}",
            )

        # Step 7: Centralized Publication Authorization (P0 Safety Remediation)
        tenant_ctx = {
            "tenant_id": resolved_tenant_id if resolved_tenant_id != "__INVALID_EMPTY_TENANT__" else None,
            "evidence_tenants": [getattr(r, "tenant_id", None) for r in evidence_pool if getattr(r, "tenant_id", None)],
            "is_authorized": True if resolved_tenant_id != "__INVALID_EMPTY_TENANT__" else False,
        }

        auth = authorize_publication(
            gate_result=gate_result,
            critic_result=critique_res,
            candidate_answer=candidate_answer,
            tenant_context=tenant_ctx,
        )
        published = auth.authorized

        if resolved_tenant_id == "__INVALID_EMPTY_TENANT__":
            published = False

        # Epistemic Confidence Bounding when Publication is Withheld
        if not published:
            candidate_answer.confidence_score = min(candidate_answer.confidence_score, 0.50)
            if candidate_answer.calibrated_confidence is not None:
                candidate_answer.calibrated_confidence = min(candidate_answer.calibrated_confidence, 0.50)
            if candidate_answer.epistemic_status == EpistemicStatus.UNKNOWN:
                candidate_answer.confidence_score = min(candidate_answer.confidence_score, 0.20)
                if candidate_answer.calibrated_confidence is not None:
                    candidate_answer.calibrated_confidence = min(candidate_answer.calibrated_confidence, 0.20)

        if any("retrieval error" in r.lower() or "security error" in r.lower() or "cross-tenant" in r.lower() or "timeout" in r.lower() for r in plan.replan_reasons) or resolved_tenant_id == "__INVALID_EMPTY_TENANT__":
            published = False
            final_text = "Hệ thống gặp sự cố kết nối, quá hạn truy vấn hoặc vi phạm bảo mật đa khách hàng (tenant isolation). Không thể xuất bản kết quả an toàn vào lúc này."
        else:
            final_text = self._build_final_text(candidate_answer, gate_result, published)

        latency_ms = (time.perf_counter() - t0) * 1000.0

        return AdaptiveReasoningResult(
            query=query,
            target_domains=target_domains,
            plan=plan,
            evidence_gathered=evidence_pool,
            candidate_answer=candidate_answer,
            critique=critique_res,
            verification_result=gate_result,
            published=published,
            final_output_text=final_text,
            latency_ms=round(latency_ms, 2),
            authorization=auth,
            metadata={
                "normalized_query": norm_result.normalized_query,
                "replan_revisions": plan.revision_count,
                "critic_verdict": critique_res.verdict.value,
                "gate_decision": gate_result.decision.value,
                "auth_verdict": auth.verdict.value,
            },
        )

    def _formulate_initial_plan(
        self,
        query: str,
        norm_result: Any,
        target_domains: List[DomainID],
        tenant_id: Optional[str] = None,
    ) -> AdaptiveReasoningPlan:
        steps = []
        prior_step_id: Optional[str] = None
        for domain in target_domains:
            params: Dict[str, Any] = {"limit": 10}
            if tenant_id:
                params["tenant_id"] = tenant_id
            if norm_result.substance_id:
                params["substance_id"] = norm_result.substance_id
            if norm_result.barcode:
                params["barcode"] = norm_result.barcode
            if norm_result.lot:
                params["lot_number"] = norm_result.lot
            depends_on = [prior_step_id] if prior_step_id else []
            step = AdaptivePlanStep(
                domain=domain,
                action=f"retrieve_{domain.value}_evidence",
                parameters=params,
                depends_on=depends_on,
            )
            steps.append(step)
            prior_step_id = step.step_id
        return AdaptiveReasoningPlan(
            query=query,
            target_domains=target_domains,
            steps=steps,
        )

    def _execute_plan_retrieval(self, plan: AdaptiveReasoningPlan) -> List[EvidenceRecord]:
        gathered: List[EvidenceRecord] = []
        seen_ids: Set[str] = set()

        for step in plan.steps:
            substance = step.parameters.get("substance_id")
            lot = step.parameters.get("lot_number")
            gtin = step.parameters.get("barcode")
            tenant_id = step.parameters.get("tenant_id")

            # Check for invalid empty tenant
            if tenant_id == "__INVALID_EMPTY_TENANT__":
                err_msg = f"Step {step.step_id} security error: Invalid or empty tenant identifier. Failing closed."
                logger.error(err_msg)
                plan.replan_reasons.append(err_msg)
                step.executed = True
                step.results_count = 0
                continue

            # Standardized repository protocol verification:
            # Check if repository get_evidence_for_domain supports tenant_id
            repo_method = getattr(self.repository, "get_evidence_for_domain", None)
            if not repo_method or not callable(repo_method):
                err_msg = f"Step {step.step_id} security error: repository lacks get_evidence_for_domain interface."
                logger.error(err_msg)
                plan.replan_reasons.append(err_msg)
                step.executed = True
                step.results_count = 0
                continue

            import inspect
            sig = inspect.signature(repo_method)
            has_tenant_kwarg = ("tenant_id" in sig.parameters) or any(
                p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()
            )
            if not has_tenant_kwarg:
                # Security FAIL CLOSED: repository does not support tenant-scoped retrieval!
                err_msg = (
                    f"Step {step.step_id} security error: repository '{type(self.repository).__name__}' "
                    "does not support tenant-scoped retrieval. Failing closed."
                )
                logger.error(err_msg)
                plan.replan_reasons.append(err_msg)
                step.executed = True
                step.results_count = 0
                continue

            records: List[EvidenceRecord] = []
            try:
                # Strictly tenant-scoped call: NO fallback dropping tenant_id!
                records = self.repository.get_evidence_for_domain(
                    domain=step.domain,
                    substance_id=substance,
                    lot_number=lot,
                    gtin=gtin,
                    limit=step.parameters.get("limit", 10),
                    tenant_id=tenant_id,
                )
                if not records and (lot or gtin or substance or plan.query):
                    adapt_method = getattr(self.adaptive_retrieval, "retrieve", None)
                    if adapt_method and callable(adapt_method):
                        adapt_sig = inspect.signature(adapt_method)
                        adapt_has_tenant = ("tenant_id" in adapt_sig.parameters) or any(
                            p.kind == inspect.Parameter.VAR_KEYWORD for p in adapt_sig.parameters.values()
                        )
                        if not adapt_has_tenant:
                            err_msg = (
                                f"Step {step.step_id} security error: adaptive retrieval engine "
                                "does not support tenant-scoped retrieval. Failing closed."
                            )
                            logger.error(err_msg)
                            plan.replan_reasons.append(err_msg)
                        else:
                            try:
                                adaptive_res = self.adaptive_retrieval.retrieve(
                                    query=plan.query,
                                    target_domains=[step.domain],
                                    limit=step.parameters.get("limit", 10),
                                    tenant_id=tenant_id,
                                )
                                records = adaptive_res.retrieved_records
                            except Exception as adapt_err:
                                logger.debug("Adaptive retrieval fallback error: %s", adapt_err)
            except Exception as e:
                err_msg = f"Step {step.step_id} retrieval error: {e}"
                logger.warning(err_msg)
                plan.replan_reasons.append(err_msg)
                records = []

            # Post-retrieval tenant defense-in-depth:
            # If tenant_id was specified, reject any record from another tenant
            filtered_records: List[EvidenceRecord] = []
            for r in records:
                rec_tenant = getattr(r, "tenant_id", None)
                if tenant_id and rec_tenant and rec_tenant != tenant_id:
                    leak_msg = (
                        f"Security: Cross-tenant record {r.evidence_id} (tenant={rec_tenant}) "
                        f"rejected for tenant {tenant_id}"
                    )
                    logger.critical(leak_msg)
                    plan.replan_reasons.append(leak_msg)
                    continue
                filtered_records.append(r)

            step.executed = True
            step.results_count = len(filtered_records)
            for r in filtered_records:
                if r.evidence_id not in seen_ids:
                    gathered.append(r)
                    seen_ids.add(r.evidence_id)

        return gathered

    def _replan_broadened(self, plan: AdaptiveReasoningPlan, norm_result: Any):
        """Adaptively broaden plan steps by stripping restrictive lot/substance filters."""
        for step in plan.steps:
            if "lot_number" in step.parameters:
                del step.parameters["lot_number"]
            step.parameters["limit"] = 25
            step.executed = False

    def _synthesize_candidate(
        self,
        query: str,
        norm_result: Any,
        target_domains: List[DomainID],
        evidence: List[EvidenceRecord],
    ) -> GroundedAnswer:
        """Synthesize candidate GroundedAnswer conforming strictly to schema contracts."""
        answer_id = f"ans_{uuid.uuid4().hex[:10]}"
        target_lot = norm_result.lot
        target_barcode = norm_result.barcode

        # If a specific product identifier was queried, check if gathered evidence contains it
        if target_lot or target_barcode:
            has_id_match = any(
                (target_lot and (r.lot_or_barcode == target_lot or (r.extracted_fields and target_lot in str(r.extracted_fields)))) or
                (target_barcode and (r.lot_or_barcode == target_barcode or (r.extracted_fields and target_barcode in str(r.extracted_fields))))
                for r in evidence
            )
            if not has_id_match:
                # Honest absence of evidence: NO_MATCH with empty claims passes PolicyGate cleanly
                ident_str = target_lot or target_barcode
                return GroundedAnswer(
                    schema_version="1.0",
                    result_type="product_verification",
                    answer_id=answer_id,
                    summary=f"Không tìm thấy bản ghi thu hồi hoặc cảnh báo an toàn nào trong cơ sở dữ liệu đối với mã/số lô '{ident_str}'.",
                    claims=[],
                    citations=[],
                    match_status=MatchStatus.NO_MATCH,
                    confidence_score=0.15,
                    abstention=False,
                    uncertainty_notes=f"Không có dữ liệu đối sánh trực tiếp cho '{ident_str}'.",
                    evidence_limits=["Cơ sở dữ liệu không ghi nhận sự cố đối với số nhận dạng này."],
                    suggested_followups=["Kiểm tra lại ký tự trên bao bì sản phẩm."],
                    language="vi",
                    epistemic_status=EpistemicStatus.UNKNOWN,
                    calibrated_confidence=0.15,
                    reasoning_summary=f"Đã đối soát toàn bộ cơ sở dữ liệu đối với mã {ident_str}, không phát hiện hồ sơ sự cố.",
                    assumptions=["Giả định dữ liệu thu hồi từ cơ quan quản lý đã được đồng bộ đầy đủ."],
                )

        if not evidence:
            return GroundedAnswer(
                schema_version="1.0",
                result_type="product_verification",
                answer_id=answer_id,
                summary="Không tìm thấy bản ghi thu hồi hoặc cảnh báo an toàn nào trong cơ sở dữ liệu đối với thông tin đã cung cấp.",
                claims=[],
                citations=[],
                match_status=MatchStatus.NO_MATCH,
                confidence_score=0.10,
                abstention=False,
                uncertainty_notes="Không có bản ghi đối sánh trực tiếp trong cơ sở dữ liệu.",
                evidence_limits=["Dữ liệu truy vấn không trả về bằng chứng phù hợp."],
                suggested_followups=["Thử lại với từ khóa khác hoặc quét lại mã vạch sản phẩm."],
                language="vi",
                epistemic_status=EpistemicStatus.UNKNOWN,
                calibrated_confidence=0.10,
                reasoning_summary="Không có bằng chứng phù hợp trong phạm vi cơ sở dữ liệu.",
                assumptions=[],
            )

        claims: List[SynthesizedClaim] = []
        citations: List[GroundedCitation] = []
        for r in evidence[:5]:
            ef = r.extracted_fields or {}
            excerpt_text = (ef.get("excerpt") or ef.get("title") or "Bản ghi xác thực chính thức.")[:400]
            if len(excerpt_text) < 5:
                excerpt_text = "Bản ghi xác thực hợp lệ từ cơ quan kiểm định."

            citations.append(
                GroundedCitation(
                    evidence_id=r.evidence_id,
                    source_id=r.source_id,
                    publisher=r.publisher,
                    excerpt=excerpt_text,
                )
            )
            claims.append(
                SynthesizedClaim(
                    claim_id=f"clm_{uuid.uuid4().hex[:8]}",
                    claim_type=ClaimType.FACT,
                    text=f"Bằng chứng từ {r.publisher}: {excerpt_text[:120]}",
                    evidence_ids=[r.evidence_id],
                    domain=r.entity_type,
                )
            )

        # Detect Recall vs Safe signals in evidence pool
        adverse_keywords = ("recall", "thu hồi", "nhiễm khuẩn", "vượt ngưỡng", "vi phạm", "cảnh báo", "độc hại", "unsafe")
        safe_keywords = ("đạt chuẩn", "pass", "clean", "safe", "không phát hiện", "an toàn")

        is_product_context = any(
            r.entity_type in ("product", "recall", "label") for r in evidence
        ) or any(d == DomainID.PRODUCT for d in target_domains)

        recall_records = []
        safe_records = []
        if is_product_context:
            recall_records = [
                r for r in evidence
                if r.entity_type in ("product", "recall", "label") and any(k in str(r.extracted_fields or {}).lower() for k in adverse_keywords)
            ]
            safe_records = [
                r for r in evidence
                if r.entity_type in ("product", "recall", "label") and r not in recall_records and (
                    any(k in str(r.extracted_fields or {}).lower() for k in safe_keywords)
                    or (r.extracted_fields or {}).get("status") in ("clean", "pass", "safe")
                )
            ]

        has_recalled = bool(recall_records)
        has_contradiction = bool(recall_records and safe_records and set(r.evidence_id for r in recall_records) != set(r.evidence_id for r in safe_records))
        hypotheses: Optional[List[Dict[str, Any]]] = None

        # Check if query entity was matched directly in evidence
        has_exact_id_match = False
        for r in evidence:
            r_str = f"{r.lot_or_barcode or ''} {r.entity_id or ''} {str(r.extracted_fields or {})}"
            if target_lot and target_lot in r_str:
                has_exact_id_match = True
            if target_barcode and target_barcode in r_str:
                has_exact_id_match = True
            if norm_result.substance_id and norm_result.substance_id in r_str:
                has_exact_id_match = True
            if norm_result.station_id and norm_result.station_id in r_str:
                has_exact_id_match = True

        if has_contradiction:
            # Dynamic Temporal & Regulatory Jurisdiction Evaluation (Phase 17.2.9)
            recall_dates = [r.published_at for r in recall_records if r.published_at]
            safe_dates = [r.published_at for r in safe_records if r.published_at]
            latest_recall = max(recall_dates) if recall_dates else None
            latest_safe = max(safe_dates) if safe_dates else None
            
            authorities = {"Bộ Y Tế", "Cục An toàn thực phẩm", "FDA", "Chi cục ATVSTP", "Bộ NN&PTNT", "Sở Y Tế", "WHO"}
            recall_is_gov = any(r.publisher in authorities for r in recall_records)
            
            supersession_reason = (
                f"Quyết định thu hồi của cơ quan quản lý ({recall_records[0].publisher}) "
                f"có hiệu lực pháp lý cao hơn hồ sơ tự công bố ban đầu."
            )
            if latest_recall and latest_safe:
                if latest_recall >= latest_safe:
                    supersession_reason += f" Thời điểm ban hành thanh tra ({latest_recall.strftime('%Y-%m-%d')}) mới hơn hồ sơ kiểm định cũ ({latest_safe.strftime('%Y-%m-%d')})."
                else:
                    supersession_reason += f" Hồ sơ nhà máy được lập sau quyết định thu hồi; tuy nhiên quyết định thu hồi của cơ quan quản lý vẫn có hiệu lực tối thượng cho tới khi được dỡ bỏ chính thức."

            hypotheses = [
                {
                    "hypothesis_id": "H1_MANUFACTURER_COMPLIANCE",
                    "description": "Sản phẩm đạt tiêu chuẩn theo hồ sơ tự công bố/COA của nhà sản xuất.",
                    "evidence_ids": [r.evidence_id for r in safe_records],
                    "authority_weight": 0.6,
                    "temporal_status": "prior_testing" if (not latest_recall or not latest_safe or latest_safe <= latest_recall) else "subsequent_unverified_claim",
                    "verdict": "superseded",
                    "rationale": "Kết quả tự công bố ban đầu bị vô hiệu khi có phát hiện vi phạm hậu kiểm.",
                },
                {
                    "hypothesis_id": "H2_REGULATORY_RECALL",
                    "description": "Sản phẩm thuộc diện bị thu hồi khẩn cấp theo quyết định thanh tra của cơ quan quản lý.",
                    "evidence_ids": [r.evidence_id for r in recall_records],
                    "authority_weight": 1.0 if recall_is_gov else 0.85,
                    "temporal_status": "active_regulatory_action",
                    "verdict": "ground_truth",
                    "rationale": supersession_reason,
                },
            ]
            match_status = MatchStatus.EXACT_MATCH if has_exact_id_match else MatchStatus.POSSIBLE_MATCH
            epistemic_status = EpistemicStatus.STRONGLY_SUPPORTED if (recall_is_gov and has_exact_id_match) else EpistemicStatus.CONTRADICTED
            summary_txt = (
                f"Phát hiện xung đột chứng cứ: Mặc dù có hồ sơ tự công bố ban đầu, "
                f"quyết định thu hồi từ {recall_records[0].publisher} có hiệu lực pháp lý cao hơn và xác định lô hàng thuộc diện vi phạm/thu hồi."
            )
        elif has_recalled and has_exact_id_match:
            match_status = MatchStatus.EXACT_MATCH
            epistemic_status = EpistemicStatus.DIRECTLY_VERIFIED
            summary_txt = f"Cảnh báo: Đã tìm thấy quyết định thu hồi chính thức đối với lô hàng từ {recall_records[0].publisher}."
        elif has_exact_id_match:
            match_status = MatchStatus.EXACT_MATCH
            epistemic_status = EpistemicStatus.DIRECTLY_VERIFIED
            summary_txt = f"Xác thực thành công: Đã tìm thấy hồ sơ kiểm định hợp lệ đối với mã định danh từ {evidence[0].publisher}."
        else:
            match_status = MatchStatus.POSSIBLE_MATCH
            epistemic_status = EpistemicStatus.STRONGLY_SUPPORTED if len(evidence) >= 2 else EpistemicStatus.WEAKLY_SUPPORTED
            summary_txt = f"Đã tìm thấy {len(evidence)} bản ghi bằng chứng xác thực trong cơ sở dữ liệu."

        # Calibrated Confidence Formulation with Bounded Penalties (Phase 17.2.9)
        coverage = min(1.0, len(evidence) / 2.0)
        authorities = {"Bộ Y Tế", "Cục An toàn thực phẩm", "FDA", "Chi cục ATVSTP", "Bộ NN&PTNT", "Sở Y Tế", "WHO"}
        has_official_authority = any(r.publisher in authorities for r in evidence)
        authority_score = 1.0 if has_official_authority else 0.65
        relevance_score = 1.0 if match_status == MatchStatus.EXACT_MATCH else 0.70
        agreement_score = 0.70 if has_contradiction else 1.0

        base_conf = (
            0.35 * coverage +
            0.25 * authority_score +
            0.20 * relevance_score +
            0.20 * agreement_score
        )

        penalties = 0.0
        if has_contradiction or epistemic_status == EpistemicStatus.CONTRADICTED:
            penalties += 0.30  # Explicit -0.30 penalty for contradiction

        has_missing_fields = any(
            not r.lot_or_barcode or not r.publisher or not (r.published_at or r.fetched_at)
            for r in evidence
        )
        if has_missing_fields:
            penalties += 0.15  # Explicit -0.15 penalty for missing metadata

        raw_calibrated = base_conf - penalties

        # Enforce strict epistemic upper bounds
        if epistemic_status == EpistemicStatus.UNKNOWN or match_status == MatchStatus.INSUFFICIENT_EVIDENCE:
            final_confidence = min(0.20, max(0.05, round(raw_calibrated, 2)))
        elif epistemic_status == EpistemicStatus.CONTRADICTED or has_contradiction:
            final_confidence = min(0.45, max(0.10, round(raw_calibrated, 2)))
        else:
            final_confidence = round(max(0.10, min(0.96, raw_calibrated)), 2)

        return GroundedAnswer(
            schema_version="1.0",
            result_type="product_verification",
            answer_id=answer_id,
            summary=summary_txt,
            claims=claims,
            citations=citations,
            match_status=match_status,
            confidence_score=final_confidence,
            abstention=False,
            uncertainty_notes=None if not has_contradiction else "Có sự bất đồng giữa hồ sơ nhà máy và cơ quan thanh tra; kết luận ưu tiên cơ quan thanh tra. (Contradiction penalty -0.30 applied)",
            evidence_limits=[],
            suggested_followups=["Ngừng sử dụng lô sản phẩm bị thu hồi ngay lập tức."] if has_recalled else [],
            language="vi",
            epistemic_status=epistemic_status,
            calibrated_confidence=final_confidence,
            hypothesis_comparison=hypotheses,
            assumptions=["Dữ liệu truy xuất từ sổ cái bằng chứng là trung thực và nguyên vẹn."],
            reasoning_summary=f"Đối chiếu {len(evidence)} nguồn bằng chứng độc lập, đánh giá thẩm quyền và thứ tự thời gian.",
        )

    def _build_final_text(
        self,
        candidate_answer: GroundedAnswer,
        gate_result: VerificationResult,
        published: bool,
    ) -> str:
        if not published:
            reasons = "; ".join(f"{iss.issue_code}: {iss.description}" for iss in gate_result.issues)
            return f"[POLICY_GATE_REJECTED] Không thể phát hành câu trả lời vì vi phạm chính sách xác thực: {reasons}"
        return candidate_answer.summary
