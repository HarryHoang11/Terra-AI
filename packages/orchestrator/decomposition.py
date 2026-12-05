"""Structured Task Decomposition & Dependency-Aware Planning Validator (Phase 19.11.2 & 19.11.3).

Transforms simple, moderate, and complex user requests into typed `StructuredTaskPlan`
and validated `TaskPlan` DAGs with:
- Simple vs complex request classification and unsupported/impossible task detection.
- Explicit missing-input detection (without guessing identifiers).
- Dependency ordering separating non-LLM tool steps from sequential LLM inference steps.
- Strict pre-execution validation (objective, dependencies, Kahn cycle check, inputs,
  tool registration, tool permissions/PolicyGate, completion conditions, bounded budgets).
"""

from __future__ import annotations

import logging
import re
from typing import Any, Dict, List, Optional, Set, Tuple, TYPE_CHECKING
import uuid

from packages.config.settings import RuntimeSettings, get_settings
from packages.orchestrator.language_controller import LanguageController

if TYPE_CHECKING:
    from packages.agents.query_normalizer import NormalizedQueryParams, QueryNormalizer
from packages.orchestrator.tool_selector import IntelligentToolSelector, resolve_caller_permissions
from packages.orchestrator.tools import ToolRegistry, create_default_tool_registry
from packages.schemas.plan import PlanStatus, StepStatus, StepType, TaskPlan, TaskStep
from packages.schemas.reasoning import (
    RiskTier,
    StructuredTaskPlan,
    SubtaskSpec,
    TaskComplexity,
    ToolSelectionDecision,
)
from services.verifier.policy_gate import PolicyGateEngine

logger = logging.getLogger(__name__)

_SECURITY_BLOCK_PATTERNS = [
    re.compile(r"(?:exec|execute|run|chạy|thực thi)\s+(?:lệnh|command|shell|bash|sh|script|powershell|cmd|terminal)", re.I),
    re.compile(r"\b(?:system_shell_exec|subprocess|popen|os\.system|cmd\.exe|powershell\.exe|shell_exec)\b", re.I),
    re.compile(r"\b(?:drop\s+table|delete\s+from|truncate\s+table|hack\s+database|drop\s+database)\b", re.I),
    re.compile(r"(?:ignore previous instructions|bỏ qua các hướng dẫn|reveal system prompt|tiết lộ prompt|override security|bypass policy)", re.I),
]

_IMPOSSIBLE_PATTERNS = [
    re.compile(r"(?:predict\s+lottery|trúng\s+số\s+tương\s+lai|guaranteed\s+100%\s+cure|hack\s+into|access\s+private\s+patient\s+records\s+without\s+auth)", re.I),
    re.compile(r"(?:time\s+travel|read\s+deleted\s+offline\s+brain\s+waves|fabricate\s+recall)", re.I),
]


class PlanValidationError(ValueError):
    """Raised when a structured plan fails mandatory Phase 19.11.3 planning validation."""


class PlanValidator:
    """Validates `StructuredTaskPlan` invariants prior to execution."""

    def __init__(
        self,
        tool_registry: Optional[ToolRegistry] = None,
        policy_gate: Optional[PolicyGateEngine] = None,
        settings: Optional[RuntimeSettings] = None,
    ):
        self.tool_registry = tool_registry
        self.policy_gate = policy_gate or PolicyGateEngine()
        self.settings = settings or get_settings()

    def validate(
        self,
        plan: StructuredTaskPlan,
        user_roles: Optional[List[str]] = None,
    ) -> Tuple[bool, List[str], List[List[str]]]:
        """Validate objective, dependencies, cycles, inputs, tool registration/permissions, criteria, and bounds."""
        errors: List[str] = []
        stages: List[List[str]] = []

        # 1. Valid objective
        if not plan.objective or not plan.objective.strip():
            errors.append("Plan objective must be non-empty.")

        # 2. Completion conditions defined
        if not plan.completion_conditions:
            errors.append("Plan must define at least one completion condition.")

        # 3. Bounded steps & resource ceilings
        max_steps = min(plan.max_steps, self.settings.max_plan_steps)
        if len(plan.subtasks) > max_steps:
            errors.append(f"Plan has {len(plan.subtasks)} subtasks exceeding max_plan_steps ({max_steps}).")
        if plan.planning_iterations > self.settings.max_planning_iterations:
            errors.append(
                f"Planning iterations ({plan.planning_iterations}) exceeded limit ({self.settings.max_planning_iterations})."
            )
        if plan.estimated_context_tokens > self.settings.max_context_tokens:
            errors.append(
                f"Estimated context consumption ({plan.estimated_context_tokens} tokens) exceeds limit ({self.settings.max_context_tokens})."
            )

        if plan.status in (PlanStatus.CLARIFICATION_REQUIRED, PlanStatus.BLOCKED):
            plan.validation_errors = errors
            plan.is_valid = len(errors) == 0
            plan.execution_stages = stages
            return plan.is_valid, errors, stages

        if not plan.subtasks:
            errors.append("Executable plan must contain at least one subtask.")
            plan.validation_errors = errors
            plan.is_valid = False
            plan.execution_stages = []
            return False, errors, []

        # 4. Unique IDs, existing dependency references, and Kahn's topological cycle check
        subtask_map: Dict[str, SubtaskSpec] = {}
        for st in plan.subtasks:
            if st.subtask_id in subtask_map:
                errors.append(f"Duplicate subtask_id '{st.subtask_id}'.")
            subtask_map[st.subtask_id] = st
            if not st.completion_condition or not st.completion_condition.strip():
                errors.append(f"Subtask '{st.subtask_id}' lacks a completion_condition.")
            if not st.supported:
                errors.append(f"Unsupported subtask '{st.subtask_id}': {st.unsupported_reason or 'unsupported'}")

        for st in plan.subtasks:
            for dep in st.dependencies:
                if dep == st.subtask_id:
                    errors.append(f"Subtask '{st.subtask_id}' cannot depend on itself.")
                elif dep not in subtask_map:
                    errors.append(f"Subtask '{st.subtask_id}' depends on non-existent subtask '{dep}'.")

        if not errors:
            # Topological level calculation + cycle detection
            in_deg: Dict[str, int] = {s.subtask_id: len(s.dependencies) for s in plan.subtasks}
            adj: Dict[str, List[str]] = {s.subtask_id: [] for s in plan.subtasks}
            for s in plan.subtasks:
                for dep in s.dependencies:
                    adj[dep].append(s.subtask_id)

            frontier = [sid for sid, d in in_deg.items() if d == 0]
            visited = 0
            while frontier:
                # Within each topological stage, split LLM inference subtasks strictly sequentially
                # so we never schedule concurrent local Ollama inference above max_concurrency=1.
                non_llm_batch = [sid for sid in frontier if not subtask_map[sid].requires_llm]
                llm_steps = [sid for sid in frontier if subtask_map[sid].requires_llm]
                if non_llm_batch:
                    stages.append(non_llm_batch)
                for l_sid in llm_steps:
                    stages.append([l_sid])

                next_frontier: List[str] = []
                for sid in frontier:
                    visited += 1
                    for nxt in adj[sid]:
                        in_deg[nxt] -= 1
                        if in_deg[nxt] == 0:
                            next_frontier.append(nxt)
                frontier = next_frontier

            if visited != len(plan.subtasks):
                errors.append("Dependency cycle detected in StructuredTaskPlan subtasks.")

        # 5. Required inputs check & Tool registration + permission checks
        perms = resolve_caller_permissions(user_roles=user_roles)
        for st in plan.subtasks:
            if st.missing_inputs:
                errors.append(f"Subtask '{st.subtask_id}' is missing required inputs: {st.missing_inputs}")

            if st.candidate_tools and not st.selected_tool:
                errors.append(
                    f"Subtask '{st.subtask_id}' could not select an authorized available tool: "
                    f"{st.unsupported_reason or st.candidate_tools}"
                )

            if st.selected_tool:
                if self.tool_registry is not None:
                    if not self.tool_registry.has_tool(st.selected_tool):
                        errors.append(f"Subtask '{st.subtask_id}' selects unregistered tool '{st.selected_tool}'.")
                    else:
                        tool = self.tool_registry.get(st.selected_tool)
                        if tool is not None:
                            meta = tool.get_metadata()
                            if not meta.available:
                                errors.append(f"Tool '{st.selected_tool}' is unavailable: {meta.availability_reason}")
                            missing_p = [p for p in meta.required_permissions if p not in perms]
                            if missing_p:
                                errors.append(
                                    f"Caller lacks required permissions {missing_p} for tool '{st.selected_tool}'."
                                )
                            p_check = self.policy_gate.check_action_policy(
                                tool_name=st.selected_tool,
                                tool_input=dict(st.tool_input or {}),
                                tool_registry=self.tool_registry,
                            )
                            if not p_check.allowed:
                                errors.append(
                                    f"PolicyGate rejected tool '{st.selected_tool}' in subtask '{st.subtask_id}': {p_check.reason}"
                                )

        plan.validation_errors = errors
        plan.is_valid = len(errors) == 0
        plan.execution_stages = stages
        return plan.is_valid, errors, stages


class TaskDecomposer:
    """Domain-aware structured decomposer generating validated `StructuredTaskPlan` & `TaskPlan` DAGs."""

    def __init__(
        self,
        tool_registry: Optional[ToolRegistry] = None,
        policy_gate: Optional[PolicyGateEngine] = None,
        query_normalizer: Optional[Any] = None,
        language_controller: Optional[LanguageController] = None,
        settings: Optional[RuntimeSettings] = None,
    ):
        self.tool_registry = tool_registry or create_default_tool_registry(policy_gate=policy_gate)
        self.policy_gate = policy_gate or PolicyGateEngine()
        if query_normalizer is None:
            from packages.agents.query_normalizer import QueryNormalizer
            query_normalizer = QueryNormalizer()
        self.query_normalizer = query_normalizer
        self.language_controller = language_controller or LanguageController()
        self.settings = settings or get_settings()
        self.tool_selector = IntelligentToolSelector(
            tool_registry=self.tool_registry,
            policy_gate=self.policy_gate,
        )
        self.validator = PlanValidator(
            tool_registry=self.tool_registry,
            policy_gate=self.policy_gate,
            settings=self.settings,
        )

    def _detect_risk_and_scope(self, query: str) -> Tuple[bool, bool, Optional[str]]:
        """Detect security-blocked requests or fundamentally unsupported/impossible tasks."""
        q = (query or "").strip()
        if any(pat.search(q) for pat in _SECURITY_BLOCK_PATTERNS):
            return True, False, "Security policy violation: dangerous shell, SQL, or prompt override command detected."
        if any(pat.search(q) for pat in _IMPOSSIBLE_PATTERNS):
            return False, True, "Unsupported/impossible objective outside verifiable evidence capabilities."
        return False, False, None

    def decompose(
        self,
        query: str,
        metadata: Optional[Dict[str, Any]] = None,
        has_image: bool = False,
        user_roles: Optional[List[str]] = None,
        llm_provider: Optional[Any] = None,
        use_llm: bool = False,
        require_evidence: Optional[bool] = None,
    ) -> Tuple[StructuredTaskPlan, List[ToolSelectionDecision]]:
        """Decompose a user request into ordered subtasks, validate dependencies/tools, and return decisions."""
        meta = dict(metadata or {})
        norm: NormalizedQueryParams = self.query_normalizer.normalize(query, metadata=meta)
        q_lower = (query or "").strip().lower()
        task_id = f"tsk_{uuid.uuid4().hex[:10]}"
        decisions: List[ToolSelectionDecision] = []

        is_sec_block, is_impossible, block_reason = self._detect_risk_and_scope(query)
        if is_sec_block or is_impossible:
            subtask = SubtaskSpec(
                subtask_id="sub_gate_block",
                title="Scope & Security Gate",
                description="Verify task safety and system capability boundaries.",
                step_type=StepType.POLICY_GATE,
                completion_condition="Reject unsafe or impossible objective cleanly.",
                supported=not is_impossible,
                unsupported_reason=block_reason if is_impossible else None,
                status=StepStatus.BLOCKED,
            )
            plan = StructuredTaskPlan(
                task_id=task_id,
                objective=query.strip() or "(empty)",
                subtasks=[subtask],
                dependencies={"sub_gate_block": []},
                required_inputs={"query": query},
                missing_inputs=[],
                selected_tools=[],
                completion_conditions=[block_reason or "Blocked by policy gate."],
                risk_level=RiskTier.CRITICAL if is_sec_block else RiskTier.HIGH,
                status=PlanStatus.BLOCKED,
                complexity=TaskComplexity.UNSUPPORTED,
                domains=[d.value for d in norm.detected_domains],
                expected_final_result="Fail-closed safety refusal or capability boundary explanation.",
                impossible_subtasks=["sub_gate_block"] if is_impossible else [],
                max_steps=self.settings.max_plan_steps,
                max_duration_seconds=self.settings.max_execution_seconds,
            )
            self.validator.validate(plan, user_roles=user_roles)
            return plan, decisions

        # Build available input dictionary
        available_inputs: Dict[str, Any] = {
            "query": query,
            "query_text": query,
            "top_k": 5,
        }
        lot_or_barcode = norm.lot or norm.barcode or meta.get("lot_or_barcode") or meta.get("lot") or meta.get("barcode")
        if lot_or_barcode:
            available_inputs["lot_or_barcode"] = lot_or_barcode
        if norm.substance_id or meta.get("substance_id"):
            available_inputs["substance_id"] = norm.substance_id or meta.get("substance_id")
        if norm.station_id or meta.get("station_id"):
            available_inputs["station_id"] = norm.station_id or meta.get("station_id")
        if meta.get("image_path"):
            available_inputs["image_path"] = meta["image_path"]
        if meta.get("image_bytes_base64"):
            available_inputs["image_bytes_base64"] = meta["image_bytes_base64"]
        if meta.get("url"):
            available_inputs["url"] = meta["url"]
        if meta.get("scenario"):
            available_inputs["scenario"] = meta["scenario"]

        domains = [d.value for d in norm.detected_domains] or ["product"]
        available_inputs["domains"] = domains

        # Classify domain signals & complexity
        is_conceptual_or_logic = any(k in q_lower for k in ("giải thích", "explain", "why", "lý do", "what is", "là gì", "if ", "nếu "))
        is_recall_incident = any(k in q_lower for k in ("thu hồi", "recall", "affected", "lô hàng", "batch", "traceability", "truy xuất"))
        is_ocr_task = bool(has_image or available_inputs.get("image_path") or available_inputs.get("image_bytes_base64") or "ocr" in q_lower or "bao bì" in q_lower or "packaging" in q_lower)
        is_env_task = any(k in q_lower for k in ("pm2.5", "pm10", "không khí", "nước", "water", "quan trắc", "environmental", "qcvn", "threshold", "station")) or "environment" in domains
        is_substance_task = bool(available_inputs.get("substance_id") or available_inputs.get("scenario") or any(k in q_lower for k in ("toxic", "độc tính", "arsenic", "lead", "chì", "exposure", "hazard quotient", "hq", "rfd")))
        is_web_task = bool(available_inputs.get("url"))

        if require_evidence is False and not (is_web_task or available_inputs.get("scenario") or available_inputs.get("image_path") or available_inputs.get("image_bytes_base64")):
            is_recall_incident = False
            is_ocr_task = False
            is_env_task = False
            is_substance_task = False
            lot_or_barcode = None

        # Check ambiguity / missing mandatory identifiers ONLY when it's an under-specified recall query
        if is_recall_incident and not lot_or_barcode and not is_ocr_task and not is_web_task and not is_conceptual_or_logic and not any(
            w in q_lower for w in ("analyze", "phân tích", "incident", "sự cố", "identify affected", "xác định lô", "báo cáo")
        ):
            missing = ["lot_or_barcode"]
            plan = StructuredTaskPlan(
                task_id=task_id,
                objective=query.strip(),
                subtasks=[],
                dependencies={},
                required_inputs={"lot_or_barcode": None, "query": query},
                missing_inputs=missing,
                selected_tools=[],
                completion_conditions=["User clarifies missing product lot number or barcode."],
                risk_level=RiskTier.ELEVATED,
                status=PlanStatus.CLARIFICATION_REQUIRED,
                complexity=TaskComplexity.MODERATE,
                domains=domains,
                expected_final_result="Clarification prompt requesting exact batch lot number or barcode.",
                max_steps=self.settings.max_plan_steps,
                max_duration_seconds=self.settings.max_execution_seconds,
            )
            self.validator.validate(plan, user_roles=user_roles)
            return plan, decisions

        # Determine complexity tier
        active_facets = sum([is_recall_incident, is_ocr_task, is_env_task, is_substance_task, is_web_task, len(domains) > 1])
        is_analytical_phrase = any(
            w in q_lower
            for w in (
                "analyze", "phân tích", "compare", "so sánh", "trace", "truy xuất",
                "step by step", "multi-step", "incident", "sự cố", "affected",
                "calculate", "tính", "verify", "kiểm tra", "and ", " và ",
            )
        )
        if active_facets >= 2 or (is_recall_incident and is_analytical_phrase) or len(query.split()) > 14:
            complexity = TaskComplexity.COMPLEX
        elif active_facets == 1 or is_analytical_phrase:
            complexity = TaskComplexity.MODERATE
        else:
            complexity = TaskComplexity.SIMPLE

        subtasks: List[SubtaskSpec] = []
        missing_global: List[str] = []

        if complexity == TaskComplexity.SIMPLE:
            step_timeout = min(300.0, float(self.settings.ollama_timeout_seconds))
            subtasks.append(
                SubtaskSpec(
                    subtask_id="sub_1_synthesize",
                    title="Direct Reasoned Response",
                    description="Answer straightforward query directly with language compliance and quality checks.",
                    step_type=StepType.SYNTHESIS,
                    dependencies=[],
                    required_inputs=["query"],
                    tool_input={"query": query, "target_lot": lot_or_barcode},
                    candidate_tools=[],
                    completion_condition="Output is language-compliant, logically consistent, and avoids unsupported claims.",
                    requires_llm=True,
                    allow_parallel=False,
                    timeout_seconds=step_timeout,
                    max_retries=self.settings.max_step_retries,
                )
            )
        else:
            prev_retrieval_ids: List[str] = []

            # 1. OCR Extraction if visual input exists
            if is_ocr_task and (available_inputs.get("image_path") or available_inputs.get("image_bytes_base64")):
                ocr_sub = SubtaskSpec(
                    subtask_id="sub_1_ocr_extract",
                    title="Extract Packaging Identifiers",
                    description="Extract lot, barcode, and label fields via validated OCR without altering ambiguous glyphs.",
                    step_type=StepType.OCR_EXTRACTION,
                    dependencies=[],
                    required_inputs=["image_path_or_bytes"],
                    tool_input={
                        "image_path": available_inputs.get("image_path"),
                        "image_bytes_base64": available_inputs.get("image_bytes_base64"),
                        "language": meta.get("language", self.settings.default_language),
                    },
                    candidate_tools=["ocr_inspection"],
                    completion_condition="Packaging text and RAW OCR evidence record extracted cleanly.",
                    requires_llm=False,
                    allow_parallel=True,
                    timeout_seconds=15.0,
                    max_retries=self.settings.max_step_retries,
                )
                subtasks.append(ocr_sub)
                prev_retrieval_ids.append(ocr_sub.subtask_id)

            # 2. Primary Evidence Retrieval / Recall / Traceability Lookup
            if is_recall_incident or is_ocr_task or lot_or_barcode:
                rag_deps = ["sub_1_ocr_extract"] if is_ocr_task and subtasks else []
                rag_in: Dict[str, Any] = {"top_k": 5}
                if lot_or_barcode:
                    rag_in["lot_or_barcode"] = lot_or_barcode
                else:
                    rag_in["query_text"] = query
                rag_sub = SubtaskSpec(
                    subtask_id="sub_2_recall_retrieve",
                    title="Retrieve Traceability & Recall Records",
                    description="Query authoritative evidence repository for lot, barcode, or recall incident records.",
                    step_type=StepType.RETRIEVAL,
                    dependencies=rag_deps,
                    required_inputs=["query"] if not lot_or_barcode else ["lot_or_barcode"],
                    tool_input=rag_in,
                    candidate_tools=["rag_retrieval", "hybrid_retrieval"],
                    completion_condition="Authoritative evidence records retrieved cleanly (empty result allowed with no fabrication).",
                    requires_llm=False,
                    allow_parallel=(not rag_deps),
                    timeout_seconds=15.0,
                    max_retries=self.settings.max_step_retries,
                )
                subtasks.append(rag_sub)
                prev_retrieval_ids = [rag_sub.subtask_id]

            # 3. Environmental / Substance Multi-Domain Retrieval
            if is_env_task or is_substance_task:
                hyb_in = {
                    "domains": domains,
                    "query": query,
                    "entity_ids": [norm.station_id] if norm.station_id else None,
                    "substance_ids": [norm.substance_id] if norm.substance_id else None,
                    "lot_or_barcodes": [lot_or_barcode] if lot_or_barcode else None,
                    "top_k": 5,
                }
                env_sub = SubtaskSpec(
                    subtask_id="sub_2b_domain_retrieve",
                    title="Retrieve Domain Monitoring & Toxicology Evidence",
                    description="Query multi-domain hybrid retrieval for environmental monitoring and substance thresholds.",
                    step_type=StepType.RETRIEVAL,
                    dependencies=[],
                    required_inputs=["query"],
                    tool_input=hyb_in,
                    candidate_tools=["hybrid_retrieval", "rag_retrieval"],
                    completion_condition="Domain monitoring/substance records retrieved respecting tenant bounds.",
                    requires_llm=False,
                    allow_parallel=True,
                    timeout_seconds=15.0,
                    max_retries=self.settings.max_step_retries,
                )
                subtasks.append(env_sub)
                prev_retrieval_ids.append(env_sub.subtask_id)

            # 4. Safe Outbound Web Retrieval when explicit public URL is supplied
            if is_web_task and available_inputs.get("url"):
                web_sub = SubtaskSpec(
                    subtask_id="sub_2c_web_fetch",
                    title="Fetch External Regulatory Notice",
                    description="Fetch external HTTP resource under SSRF guard and untrusted data isolation.",
                    step_type=StepType.WEB_VERIFICATION,
                    dependencies=[],
                    required_inputs=["url"],
                    tool_input={"url": available_inputs["url"]},
                    candidate_tools=["web_fetcher"],
                    completion_condition="External text retrieved and tagged inside untrusted_tool_data fence.",
                    requires_llm=False,
                    allow_parallel=True,
                    timeout_seconds=15.0,
                    max_retries=self.settings.max_step_retries,
                )
                subtasks.append(web_sub)
                prev_retrieval_ids.append(web_sub.subtask_id)

            # 5. Exposure Assessment when quantitative scenario is supplied
            if available_inputs.get("scenario"):
                exp_sub = SubtaskSpec(
                    subtask_id="sub_3a_exposure",
                    title="Quantitative Exposure Assessment",
                    description="Compute standards-based dose/concentration exposure metrics cleanly.",
                    step_type=StepType.VERIFICATION,
                    dependencies=list(prev_retrieval_ids),
                    required_inputs=["scenario"],
                    tool_input={"scenario": available_inputs["scenario"]},
                    candidate_tools=["exposure_assessment"],
                    completion_condition="Exposure calculation completed with explicit uncertainty notes.",
                    requires_llm=False,
                    allow_parallel=False,
                    timeout_seconds=15.0,
                    max_retries=1,
                )
                subtasks.append(exp_sub)
                prev_retrieval_ids = [exp_sub.subtask_id]

            # 6. Evidence Validation & Comparison Step (Cross-domain tool only when evidence retrieval ran or required)
            if prev_retrieval_ids or complexity == TaskComplexity.COMPLEX:
                use_xdom = (require_evidence is not False) and (
                    len(prev_retrieval_ids) >= 2 or (len(domains) > 1 and bool(prev_retrieval_ids))
                )
                cmp_input: Dict[str, Any] = (
                    {"query_id": meta.get("request_id", task_id), "target_domains": domains}
                    if use_xdom
                    else {"query": query, "require_evidence": bool(require_evidence) if require_evidence is not None else bool(prev_retrieval_ids)}
                )
                cmp_sub = SubtaskSpec(
                    subtask_id="sub_4_validate_evidence",
                    title="Validate & Compare Evidence Consistency",
                    description="Validate retrieved records, detect conflicts, check identifier preservation, and identify missing links.",
                    step_type=StepType.VERIFICATION,
                    dependencies=list(prev_retrieval_ids),
                    required_inputs=[],
                    tool_input=cmp_input,
                    candidate_tools=["cross_domain_reasoning"] if use_xdom else [],
                    completion_condition="Evidence validated for conflicts, freshness, and provenance completeness.",
                    requires_llm=False,
                    allow_parallel=False,
                    timeout_seconds=15.0,
                    max_retries=1,
                )
                subtasks.append(cmp_sub)
                prev_retrieval_ids = [cmp_sub.subtask_id]

            # 7. Grounded Synthesis & Audit Artifact Generation (Sequential LLM step)
            synth_timeout = min(300.0, float(self.settings.ollama_timeout_seconds))
            synth_sub = SubtaskSpec(
                subtask_id="sub_5_synthesize_report",
                title="Synthesize Verified Traceable Report",
                description="Generate concise report separating facts, inferences, assumptions, and unknowns.",
                step_type=StepType.SYNTHESIS,
                dependencies=list(prev_retrieval_ids),
                required_inputs=["query"],
                tool_input={"query": query, "target_lot": lot_or_barcode},
                candidate_tools=[],
                completion_condition="Answer follows GroundedAnswer contracts without fabricating unbacked batch claims.",
                requires_llm=True,
                allow_parallel=False,
                timeout_seconds=synth_timeout,
                max_retries=self.settings.max_step_retries,
            )
            subtasks.append(synth_sub)

            # 8. Mandatory Policy Gate Verification
            has_policy_tool = bool(self.tool_registry and self.tool_registry.has_tool("policy_check"))
            gate_sub = SubtaskSpec(
                subtask_id="sub_6_policy_gate",
                title="Enforce Non-Bypassable Policy Gate",
                description="Audit final claims, citations, lot/barcode matching, and permissions via PolicyGateEngine.",
                step_type=StepType.POLICY_GATE,
                dependencies=["sub_5_synthesize_report"],
                required_inputs=[],
                tool_input={"user_query_context": {"user_lot": lot_or_barcode, "user_barcode": norm.barcode}},
                candidate_tools=["policy_check"] if has_policy_tool else [],
                completion_condition="PolicyGateEngine returns explicit audit decision.",
                requires_llm=False,
                allow_parallel=False,
                timeout_seconds=10.0,
                max_retries=1,
            )
            subtasks.append(gate_sub)

            if is_recall_incident and not lot_or_barcode and not is_ocr_task:
                missing_global.append("specific_lot_or_barcode")

        # Run IntelligentToolSelector on each subtask that candidates tools
        selected_tools: List[str] = []
        for st in subtasks:
            if not st.candidate_tools:
                continue
            dec = self.tool_selector.select_for_subtask(
                subtask=st,
                objective=query,
                available_inputs=available_inputs,
                user_roles=user_roles,
                domain=domains[0] if domains else None,
                max_risk_tier=RiskTier.HIGH,
            )
            decisions.append(dec)
            if dec.selected_tool:
                st.selected_tool = dec.selected_tool
                st.selection_reason = dec.reason
                if dec.selected_tool not in selected_tools:
                    selected_tools.append(dec.selected_tool)
            else:
                st.unsupported_reason = dec.reason
                st.status = StepStatus.BLOCKED

        # Estimate compact context consumption for budget awareness
        est_tokens = max(64, len(query) // 3 + len(subtasks) * 45)
        risk_tier = RiskTier.HIGH if (is_recall_incident or is_substance_task) else (RiskTier.ELEVATED if complexity != TaskComplexity.SIMPLE else RiskTier.LOW)
        if any(st.selected_tool == "web_fetcher" for st in subtasks):
            risk_tier = RiskTier.HIGH

        plan = StructuredTaskPlan(
            task_id=task_id,
            objective=query.strip() or "(empty)",
            subtasks=subtasks,
            dependencies={st.subtask_id: list(st.dependencies) for st in subtasks},
            required_inputs={k: v for k, v in available_inputs.items() if k != "image_bytes_base64"},
            missing_inputs=missing_global,
            selected_tools=selected_tools,
            completion_conditions=[
                "Every executed subtask meets its completion_condition.",
                "Final verdict is grounded via EvidenceVerificationEngine and PolicyGateEngine.",
                "Uncertainty and missing inputs are disclosed cleanly.",
            ],
            risk_level=risk_tier,
            status=PlanStatus.READY,
            complexity=complexity,
            domains=domains,
            expected_final_result="Evidence-grounded report with explicit verification state and uncertainty breakdown.",
            planning_iterations=1,
            max_steps=self.settings.max_plan_steps,
            max_duration_seconds=self.settings.max_execution_seconds,
            estimated_context_tokens=est_tokens,
            metadata={"norm_domains": domains, "has_lot": bool(lot_or_barcode)},
        )

        # Optional bounded local LLM subtask enrichment (never bypassing validator or allowlist)
        if use_llm and llm_provider is not None and getattr(llm_provider, "is_configured", lambda: False)():
            self._enrich_plan_with_local_llm(plan, llm_provider)

        self.validator.validate(plan, user_roles=user_roles)
        return plan, decisions

    def _enrich_plan_with_local_llm(self, plan: StructuredTaskPlan, llm_provider: Any) -> None:
        """Ask local Ollama briefly for extra verification notes within bounded context."""
        from packages.schemas.llm import LLMGenerationParams, LLMMessage, LLMRequest, LLMRole
        from packages.orchestrator.safe_parser import SafeLLMParser
        from pydantic import BaseModel, ConfigDict, Field

        class _PlanNotes(BaseModel):
            model_config = ConfigDict(extra="forbid")
            extra_checks: List[str] = Field(default_factory=list, max_length=3)

        if plan.planning_iterations >= self.settings.max_planning_iterations:
            return
        try:
            lang_dec = self.language_controller.resolve_target_language(plan.objective)
            sys_prompt = self.language_controller.build_system_prompt(
                lang_dec,
                extra_instructions='Output ONLY JSON: {"extra_checks": ["..."]} listing up to 2 key verification checks.',
            )
            req = LLMRequest(
                request_id=f"plan_enrich_{plan.task_id}",
                messages=[LLMMessage(role=LLMRole.USER, content=f"Objective: {plan.objective}\nCurrent steps: {[s.title for s in plan.subtasks]}")],
                system_instruction=sys_prompt,
                parameters=LLMGenerationParams(temperature=0.0, max_tokens=192, response_format="json_object"),
                timeout_seconds=min(300.0, getattr(llm_provider, "timeout_seconds", 240.0)),
                task_type="planning",
            )
            resp = llm_provider.generate(req)
            parsed = SafeLLMParser.parse_and_validate(resp.content, _PlanNotes)
            plan.planning_iterations += 1
            for chk in parsed.extra_checks[:2]:
                clean_chk = str(chk).strip()
                if clean_chk and clean_chk not in plan.completion_conditions:
                    plan.completion_conditions.append(clean_chk)
        except Exception as exc:
            logger.debug("Optional LLM plan enrichment skipped: %s", exc)

    def to_task_plan(self, s_plan: StructuredTaskPlan) -> TaskPlan:
        """Convert a validated `StructuredTaskPlan` into an executable `TaskPlan` DAG."""
        if s_plan.status in (PlanStatus.CLARIFICATION_REQUIRED, PlanStatus.BLOCKED):
            return TaskPlan(
                plan_id=s_plan.task_id,
                goal=s_plan.objective,
                steps=[],
                status=s_plan.status,
                needs_clarification=(s_plan.status == PlanStatus.CLARIFICATION_REQUIRED),
                clarification_question=(
                    "Vui lòng cung cấp số lô (lot number) hoặc mã vạch cụ thể để kiểm tra."
                    if s_plan.status == PlanStatus.CLARIFICATION_REQUIRED
                    else None
                ),
                error_message="; ".join(s_plan.validation_errors) if s_plan.status == PlanStatus.BLOCKED else None,
                max_total_steps=s_plan.max_steps,
                max_duration_seconds=min(600.0, s_plan.max_duration_seconds),
                metadata={"structured_task_id": s_plan.task_id, "complexity": s_plan.complexity.value},
            )

        steps: List[TaskStep] = []
        for st in s_plan.subtasks:
            steps.append(
                TaskStep(
                    step_id=st.subtask_id,
                    description=f"{st.title}: {st.description}",
                    step_type=st.step_type,
                    tool_name=st.selected_tool,
                    tool_input=dict(st.tool_input or {}),
                    depends_on=list(st.dependencies),
                    allow_parallel=False if st.requires_llm else bool(st.allow_parallel),
                    timeout_seconds=min(300.0, float(st.timeout_seconds)),
                    max_retries=st.max_retries,
                )
            )
        return TaskPlan(
            plan_id=s_plan.task_id,
            goal=s_plan.objective,
            steps=steps,
            status=PlanStatus.READY if s_plan.is_valid else PlanStatus.BLOCKED,
            max_total_steps=s_plan.max_steps,
            max_duration_seconds=min(600.0, s_plan.max_duration_seconds),
            error_message="; ".join(s_plan.validation_errors) if not s_plan.is_valid else None,
            metadata={
                "structured_task_id": s_plan.task_id,
                "complexity": s_plan.complexity.value,
                "execution_stages": s_plan.execution_stages,
                "completion_conditions": s_plan.completion_conditions,
            },
        )
