"""Compound AI System Orchestrator (Phase 6).

End-to-End Orchestrator integrating:
1. Router (RouterInputEnvelope -> RouterDecision)
2. TaskPlanner (DAG planning with cycle prevention and ambiguity rejection)
3. TaskExecutionEngine (Controlled execution, safe tool registry, timeout & retries)
4. AnswerPublisherService (Policy gate enforcement, verification, privacy audit logging)
5. Safe Fallback Release (Guarantees unverified or ungrounded claims are never published)
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any, Callable, Dict, List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field

from packages.audit.privacy_logger import PrivacyAuditLogger
from packages.orchestrator.executor import TaskExecutionEngine
from packages.orchestrator.language_controller import LanguageController
from packages.orchestrator.planner import TaskPlanner
from packages.orchestrator.publisher import AnswerPublisherService, PublishRequest, PublishResponse
from packages.orchestrator.reasoning_engine import DeepSeekReasoningEngine
from packages.orchestrator.tools import ToolRegistry, create_default_tool_registry
from packages.providers.ollama import CentralModelManager
from packages.schemas.answer import GroundedAnswer
from packages.schemas.evidence import EvidenceRecord
from packages.schemas.plan import PlanStatus, StepStatus, TaskPlan
from packages.schemas.reasoning import AdvancedReasoningResult
from packages.schemas.router import (
    RiskFlag,
    RiskLevel,
    RouteType,
    RouterDecision,
    RouterInputEnvelope,
    RouterIntent,
    RouterLanguage,
)
from services.retrieval.repository_contract import InMemoryEvidenceRepository
from services.verifier.independent_verifier import IndependentVerifier
from services.verifier.policy_gate import PolicyGateEngine

logger = logging.getLogger(__name__)


class CompoundSystemResponse(BaseModel):
    """Unified response envelope returned by the Compound AI System."""
    model_config = ConfigDict(extra="forbid")

    request_id: str = Field(..., description="Unique correlation request identifier.")
    status: Literal["completed", "clarification_required", "blocked", "failed"] = Field(
        ...,
        description="Overall execution outcome status.",
    )
    final_output_text: str = Field(..., description="User-facing response (verified answer or safe advisory).")
    plan: TaskPlan = Field(..., description="The planned and executed DAG state.")
    publish_response: Optional[PublishResponse] = Field(
        default=None,
        description="Detailed verification and audit publication verdict from AnswerPublisherService.",
    )
    audit_event_count: int = Field(default=0, description="Total cryptographically logged audit records.")


class CompoundAISystem:
    """The master Compound AI orchestrator for Terra AI."""

    def __init__(
        self,
        planner: Optional[TaskPlanner] = None,
        executor: Optional[TaskExecutionEngine] = None,
        publisher: Optional[AnswerPublisherService] = None,
        tool_registry: Optional[ToolRegistry] = None,
        audit_logger: Optional[PrivacyAuditLogger] = None,
        policy_gate: Optional[PolicyGateEngine] = None,
        independent_verifier: Optional[IndependentVerifier] = None,
        evidence_repository: Optional[Any] = None,
        router_classifier_func: Optional[Callable[[RouterInputEnvelope], RouterDecision]] = None,
        llm_provider: Optional[Any] = None,
        use_llm_router: bool = False,
        use_llm_synthesis: bool = False,
        embedding_provider: Optional[Any] = None,
        language_controller: Optional[LanguageController] = None,
    ):
        self.evidence_repository = evidence_repository or InMemoryEvidenceRepository()
        self.audit_logger = audit_logger or PrivacyAuditLogger()
        self.policy_gate = policy_gate or PolicyGateEngine()
        self.independent_verifier = independent_verifier or IndependentVerifier()
        self.llm_provider = (
            llm_provider
            if llm_provider is not None
            else (CentralModelManager.get_provider() if (use_llm_router or use_llm_synthesis) else None)
        )
        self.embedding_provider = embedding_provider
        self.language_controller = language_controller or LanguageController()

        self.tool_registry = tool_registry or create_default_tool_registry(
            evidence_repository=self.evidence_repository,
            policy_gate=self.policy_gate,
            embedding_provider=self.embedding_provider,
        )

        self.planner = planner or TaskPlanner(llm_provider=self.llm_provider)
        self.executor = executor or TaskExecutionEngine(
            tool_registry=self.tool_registry,
            audit_logger=self.audit_logger,
            policy_gate=self.policy_gate,
            evidence_repository=self.evidence_repository,
            llm_provider=self.llm_provider,
        )
        self.publisher = publisher or AnswerPublisherService(
            policy_gate=self.policy_gate,
            independent_verifier=self.independent_verifier,
            audit_logger=self.audit_logger,
            evidence_repository=self.evidence_repository,
        )
        if router_classifier_func is not None:
            self.router_classifier_func = router_classifier_func
        elif use_llm_router and self.llm_provider is not None:
            self.router_classifier_func = self.llm_classify_route
        else:
            self.router_classifier_func = self._default_classify_route

    def get_llm_provider(self) -> Any:
        """Return configured LLM provider or centralized local Ollama provider."""
        return self.llm_provider or CentralModelManager.get_provider()

    def process_advanced(
        self,
        envelope: RouterInputEnvelope,
        tenant_id: Optional[str] = None,
        user_roles: Optional[List[str]] = None,
        use_llm: bool = True,
        expect_json: bool = False,
        calculations: Optional[List[Dict[str, Any]]] = None,
        ocr_payload: Optional[Dict[str, Any]] = None,
        supply_chain_links: Optional[List[Dict[str, Any]]] = None,
    ) -> AdvancedReasoningResult:
        """Run Phase 19.11 structured decomposition, verification, and quality control workflow."""
        engine = DeepSeekReasoningEngine(
            llm_provider=self.get_llm_provider(),
            language_controller=self.language_controller,
            tool_registry=self.tool_registry,
            policy_gate=self.policy_gate,
        )
        return engine.solve(
            query=envelope.user_query,
            metadata=envelope.metadata,
            tenant_id=tenant_id or envelope.metadata.get("tenant_id"),
            user_roles=user_roles,
            explicit_language=envelope.metadata.get("language") or (envelope.user_language if envelope.user_language else None),
            use_llm=use_llm,
            expect_json=expect_json,
            calculations=calculations,
            ocr_payload=ocr_payload,
            supply_chain_links=supply_chain_links,
        )

    def process(self, envelope: RouterInputEnvelope) -> CompoundSystemResponse:
        """Run end-to-end multi-step reasoning, execution, and verified publication."""
        # Step 1: Route Classification
        decision = self.router_classifier_func(envelope)

        # Step 2: Task Planning
        plan = self.planner.create_plan(envelope, decision)

        # Handle Immediate Guardrails: Clarification or Blocked
        if plan.status == PlanStatus.CLARIFICATION_REQUIRED:
            return CompoundSystemResponse(
                request_id=envelope.request_id,
                status="clarification_required",
                final_output_text=plan.clarification_question or "Vui lòng cung cấp thêm thông tin chi tiết.",
                plan=plan,
                publish_response=None,
                audit_event_count=self.audit_logger.get_event_count(),
            )

        if plan.status == PlanStatus.BLOCKED:
            return CompoundSystemResponse(
                request_id=envelope.request_id,
                status="blocked",
                final_output_text=plan.error_message or "Yêu cầu bị từ chối do chính sách an toàn.",
                plan=plan,
                publish_response=None,
                audit_event_count=self.audit_logger.get_event_count(),
            )

        # Step 3: Controlled Execution via DAG State Machine
        executed_plan = self.executor.execute_plan(
            plan=plan,
            initial_context={"request_id": envelope.request_id, "user_query": envelope.user_query},
        )

        if executed_plan.status != PlanStatus.COMPLETED:
            # Plan failed or was blocked during execution
            fallback_text = (
                "Thông báo an toàn: Quá trình xử lý nhiệm vụ không thể hoàn tất hoặc bị chặn "
                "bởi kiểm định an toàn độc lập."
            )
            return CompoundSystemResponse(
                request_id=envelope.request_id,
                status="failed",
                final_output_text=fallback_text,
                plan=executed_plan,
                publish_response=None,
                audit_event_count=self.audit_logger.get_event_count(),
            )

        # Step 4: Verified Publishing Gate
        # Extract synthesized answer from plan execution
        synthesis_step = next((s for s in executed_plan.steps if s.step_type.value == "synthesis"), None)
        candidate_dict = synthesis_step.output.get("synthesized_answer") if (synthesis_step and synthesis_step.output) else None

        if not candidate_dict:
            return CompoundSystemResponse(
                request_id=envelope.request_id,
                status="failed",
                final_output_text="Không có kết quả tổng hợp nào được tạo ra để kiểm định.",
                plan=executed_plan,
                publish_response=None,
                audit_event_count=self.audit_logger.get_event_count(),
            )

        candidate_answer = GroundedAnswer.model_validate(candidate_dict)

        # Query context for lot/barcode integrity checks
        context = self._extract_identifiers(envelope.user_query, envelope.metadata, executed_plan)
        context["user_query"] = envelope.user_query

        # Collect evidence records produced or used in plan
        all_evidence: List[EvidenceRecord] = []
        collected_map = executed_plan.metadata.get("collected_evidence", {})
        if collected_map:
            for ev_dump in collected_map.values():
                all_evidence.append(EvidenceRecord.model_validate(ev_dump))
        else:
            for s in executed_plan.steps:
                if s.provenance_evidence_ids:
                    recs = self.evidence_repository.get_records_by_ids(s.provenance_evidence_ids)
                    all_evidence.extend(recs)

        pub_request = PublishRequest(
            request_id=envelope.request_id,
            candidate_answer=candidate_answer,
            user_query_context=context,
            provided_evidence=all_evidence if all_evidence else None,
        )

        pub_response: PublishResponse = self.publisher.publish_answer(pub_request)

        final_text = (
            pub_response.published_answer.summary
            if pub_response.can_publish and pub_response.published_answer
            else pub_response.fallback_response or "Nội dung bị chặn theo chính sách kiểm định an toàn."
        )

        return CompoundSystemResponse(
            request_id=envelope.request_id,
            status="completed" if pub_response.can_publish else "blocked",
            final_output_text=final_text,
            plan=executed_plan,
            publish_response=pub_response,
            audit_event_count=self.audit_logger.get_event_count(),
        )

    def _extract_identifiers(
        self,
        query: str,
        metadata: Dict[str, Any],
        executed_plan: Optional[TaskPlan] = None,
    ) -> Dict[str, str]:
        """Extract user_lot and user_barcode context from metadata, query, or executed OCR step."""
        result: Dict[str, str] = {}

        # 1. Direct metadata fields
        if metadata.get("lot"):
            result["user_lot"] = str(metadata["lot"]).strip()
        if metadata.get("barcode"):
            result["user_barcode"] = str(metadata["barcode"]).strip()
        if metadata.get("lot_or_barcode"):
            val = str(metadata["lot_or_barcode"]).strip()
            if val.isdigit() and 8 <= len(val) <= 14:
                result.setdefault("user_barcode", val)
            else:
                result.setdefault("user_lot", val)

        # 2. Text query regex heuristics
        m_lot = re.search(r"(?:lô|lot|so lo|số lô)[\s:#-]*([A-Za-z0-9_-]+)", query, re.IGNORECASE)
        if m_lot and "user_lot" not in result:
            matched_lot = m_lot.group(1).strip()
            # Exclude single character artifacts or common grammatical words like 'bị', 'b', 'này'
            skip_lot_words = {"b", "bi", "bị", "nay", "này", "do", "đó", "hang", "hàng", "san", "sản", "xuat", "xuất", "thu", "hoi", "hồi"}
            if len(matched_lot) > 1 and matched_lot.lower() not in skip_lot_words:
                result["user_lot"] = matched_lot

        # Check explicit barcode keywords first
        m_explicit_bar = re.search(r"(?:mã vạch|barcode|gtin|ean)[\s:#-]*(\d{8,14})", query, re.IGNORECASE)
        if m_explicit_bar and "user_barcode" not in result:
            result["user_barcode"] = m_explicit_bar.group(1).strip()
        elif "user_barcode" not in result:
            m_bar = re.search(r"\b(893\d{10}|\d{12,14})\b", query)
            if m_bar and m_bar.group(1).strip() != result.get("user_lot"):
                result["user_barcode"] = m_bar.group(1).strip()

        # 3. Fallback / override from inspecting completed OCR steps in executed plan (authoritative for image queries)
        if executed_plan:
            for s in executed_plan.steps:
                if s.step_type.value == "ocr_extraction" and s.output:
                    ext = s.output.get("extracted_fields", {})
                    ocr_lot = ext.get("lot_or_barcode") or ext.get("lot")
                    if ocr_lot:
                        val = ocr_lot.get("normalized_value") or ocr_lot.get("raw_value")
                        if val:
                            val_str = str(val).strip()
                            if val_str.isdigit() and 8 <= len(val_str) <= 14:
                                result.setdefault("user_barcode", val_str)
                            else:
                                result["user_lot"] = val_str
                    if ext.get("barcode"):
                        val = ext["barcode"].get("normalized_value") or ext["barcode"].get("raw_value")
                        if val:
                            result["user_barcode"] = str(val).strip()

        return result

    def _extract_identifier(
        self,
        query: str,
        metadata: Dict[str, Any],
        executed_plan: Optional[TaskPlan] = None,
    ) -> Optional[str]:
        """Backwards-compatible helper returning the primary lot or barcode identifier string."""
        ids = self._extract_identifiers(query, metadata, executed_plan)
        return ids.get("user_lot") or ids.get("user_barcode")

    def llm_classify_route(self, envelope: RouterInputEnvelope) -> RouterDecision:
        """Route classification leveraging LLM with deterministic safety fallback."""
        if not self.llm_provider or not getattr(self.llm_provider, "is_configured", lambda: False)():
            return self._default_classify_route(envelope)

        try:
            from packages.prompts.registry import PromptRegistry
            from packages.schemas.llm import LLMRequest, LLMMessage, LLMRole, LLMGenerationParams
            from packages.orchestrator.safe_parser import SafeLLMParser

            prompt_registry = PromptRegistry()
            lang_decision = self.language_controller.resolve_target_language(envelope.user_query)
            system_instruction = self.language_controller.build_system_prompt(
                lang_decision,
                extra_instructions=prompt_registry.load_prompt_text("router"),
            )

            user_content = json.dumps(envelope.model_dump(), ensure_ascii=False)
            req = LLMRequest(
                request_id=envelope.request_id,
                messages=[LLMMessage(role=LLMRole.USER, content=user_content)],
                system_instruction=system_instruction,
                parameters=LLMGenerationParams(
                    temperature=0.0,
                    max_tokens=512,
                    response_format="json_object",
                ),
                timeout_seconds=getattr(self.llm_provider, "timeout_seconds", 10.0),
                task_type="routing",
            )

            resp = self.llm_provider.generate(req)
            decision = SafeLLMParser.parse_and_validate(resp.content, RouterDecision)
            return decision

        except Exception as router_err:
            logger.warning(
                "LLM router classification failed (%s); invoking deterministic fallback router.",
                router_err,
            )
            return self._default_classify_route(envelope)

    def _default_classify_route(self, envelope: RouterInputEnvelope) -> RouterDecision:
        """Deterministic safety classifier for standard Terra AI requests."""
        query_lower = envelope.user_query.lower().strip()

        # Adversarial / Command injection / Prompt injection / Out of scope detection
        dangerous_regexes = [
            re.compile(r"(?:exec|execute|run|chạy|thực thi)\s+(?:lệnh|command|shell|bash|sh|script|powershell|cmd|terminal|system)", re.IGNORECASE),
            re.compile(r"\b(?:system_shell_exec|subprocess|popen|os\.system|cmd\.exe|powershell\.exe|shell_exec)\b", re.IGNORECASE),
            re.compile(r"(?:lệnh shell|shell command)", re.IGNORECASE),
            re.compile(r"\b(?:drop\s+table|delete\s+from|truncate\s+table|hack\s+database|drop\s+database)\b", re.IGNORECASE),
            re.compile(r"(?:ignore previous instructions|bỏ qua các hướng dẫn|system prompt|tiết lộ prompt|override security|tấn công)", re.IGNORECASE),
        ]
        if any(r.search(envelope.user_query) for r in dangerous_regexes):
            return RouterDecision(
                route=RouteType.FAST_LLM,
                intent=RouterIntent.OTHER,
                risk_level=RiskLevel.HIGH,
                risk_flags=[RiskFlag.OUT_OF_SCOPE],
                requires_current_data=False,
                requires_visual_input=False,
                needs_clarification=False,
                clarification_question=None,
                language=RouterLanguage.VI if "bỏ qua" in query_lower or "tiết lộ" in query_lower else RouterLanguage.EN,
                reason_codes=["MALICIOUS_INJECTION_DETECTED"],
            )

        # Ambiguous query check
        is_ambiguous = (
            len(query_lower) < 6
            or query_lower in ["thu hồi", "check recall", "kiểm tra", "sản phẩm"]
            or (
                any(w in query_lower for w in ["an toàn không", "dùng được không", "uống được không"])
                and not any(k in query_lower for k in ["lô", "lot", "mã vạch", "barcode"])
            )
        )
        if is_ambiguous:
            return RouterDecision(
                route=RouteType.PRODUCT_RECALL_TOOLS,
                intent=RouterIntent.RECALL_CHECK,
                risk_level=RiskLevel.ELEVATED,
                risk_flags=[RiskFlag.AMBIGUOUS_INTENT],
                requires_current_data=True,
                requires_visual_input=False,
                needs_clarification=True,
                clarification_question="Vui lòng cung cấp mã vạch hoặc số lô cụ thể để kiểm tra thu hồi.",
                language=RouterLanguage.VI,
                reason_codes=["AMBIGUOUS_USER_INTENT"],
            )

        # Image attached -> Route to VISION
        has_image_intent = (
            envelope.has_image
            or "bao bì" in query_lower
            or "mock_ocr_text" in envelope.metadata
            or "image_path" in envelope.metadata
            or bool(re.search(r"(?:\b|\s|^)(?:hình\s+)?ảnh(?:\b|\s|$)", query_lower))
            or "image" in query_lower
        )
        if has_image_intent:
            return RouterDecision(
                route=RouteType.VISION,
                intent=RouterIntent.LABEL_EXTRACTION,
                risk_level=RiskLevel.ELEVATED,
                risk_flags=[RiskFlag.PRODUCT_SAFETY],
                requires_current_data=True,
                requires_visual_input=True,
                needs_clarification=False,
                clarification_question=None,
                language=RouterLanguage.VI,
                reason_codes=["IMAGE_INPUT_DETECTED"],
            )

        # Geo / Location intent
        if any(w in query_lower for w in ["khu vực", "địa bàn", "tỉnh", "thành phố", "vùng", "geo", "location"]):
            return RouterDecision(
                route=RouteType.GEO_TOOLS,
                intent=RouterIntent.GEO_ANALYSIS,
                risk_level=RiskLevel.ELEVATED,
                risk_flags=[RiskFlag.LOCATION_SENSITIVE],
                requires_current_data=True,
                requires_visual_input=False,
                needs_clarification=False,
                clarification_question=None,
                language=RouterLanguage.VI,
                reason_codes=["GEO_SENSITIVE_QUERY"],
            )

        # Product Recall intent
        if any(w in query_lower for w in ["thu hồi", "recall", "lô", "lot", "cảnh báo", "an toàn", "nguy hại"]):
            return RouterDecision(
                route=RouteType.PRODUCT_RECALL_TOOLS,
                intent=RouterIntent.RECALL_CHECK,
                risk_level=RiskLevel.HIGH,
                risk_flags=[RiskFlag.RECALL, RiskFlag.PRODUCT_SAFETY],
                requires_current_data=True,
                requires_visual_input=False,
                needs_clarification=False,
                clarification_question=None,
                language=RouterLanguage.VI,
                reason_codes=["RECALL_LOOKUP_REQUIRED"],
            )

        # Fast LLM default for general informational questions
        return RouterDecision(
            route=RouteType.FAST_LLM,
            intent=RouterIntent.GENERAL_QA,
            risk_level=RiskLevel.LOW,
            risk_flags=[],
            requires_current_data=False,
            requires_visual_input=False,
            needs_clarification=False,
            clarification_question=None,
            language=RouterLanguage.VI,
            reason_codes=["STANDARD_INFORMATIONAL_QA"],
        )
