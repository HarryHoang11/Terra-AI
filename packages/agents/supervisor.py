"""Supervisor Orchestration Agent Implementation (Phase 16).

Coordinates:
- User query comprehension and intent decomposition
- Multi-domain task generation and dynamic delegation
- Single-agent, sequential, and parallel multi-agent execution
- Partial failure resilience and cross-agent conflict detection
- Integration with GroundedSynthesizer and PolicyGateEngine
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import logging
import re
import time
from typing import Any, Dict, List, Optional, Set, Tuple
import uuid

from packages.agents.base import BaseAgent
from packages.agents.context import AgentExecutionContext
from packages.agents.exceptions import (
    AgentBudgetExceededError,
    AgentDelegationError,
    AgentSecurityError,
    AgentTimeoutError,
)
from packages.agents.models import (
    AgentCapability,
    AgentConflict,
    AgentLifecycleStatus,
    AgentResponse,
    AgentTask,
    AgentWorkflowResult,
    WorkflowTopology,
)
from packages.agents.query_normalizer import normalize_query_parameters, NormalizedQueryParams
from packages.agents.registry import AgentRegistry
from packages.agents.synthesizer import GroundedSynthesizer
from packages.orchestrator.language_controller import LanguageController
from packages.orchestrator.tools import ToolRegistry
from packages.providers.llm import BaseLLMProvider
from packages.providers.ollama import CentralModelManager
from packages.schemas.domain import DomainID
from packages.security.health_privacy import AIMedicalDisclaimerEnforcer
from services.verifier.policy_gate import PolicyGateEngine

logger = logging.getLogger(__name__)


class SupervisorAgent:
    """Master orchestrator supervising specialized domain agents and coordinating workflows."""

    def __init__(
        self,
        agent_registry: AgentRegistry,
        synthesizer: Optional[GroundedSynthesizer] = None,
        policy_gate: Optional[PolicyGateEngine] = None,
        llm_provider: Optional[BaseLLMProvider] = None,
        max_parallel_workers: int = 4,
        max_delegation_depth: int = 4,
    ):
        self.agent_registry = agent_registry
        self.policy_gate = policy_gate or PolicyGateEngine()
        self.language_controller = LanguageController()
        self.llm_provider = llm_provider
        self.synthesizer = synthesizer or GroundedSynthesizer(
            policy_gate=self.policy_gate,
            llm_provider=llm_provider,
            language_controller=self.language_controller,
        )
        self.max_parallel_workers = max_parallel_workers
        self.max_delegation_depth = max_delegation_depth

    def get_llm_provider(self) -> BaseLLMProvider:
        """Return injected LLM provider or the shared centralized local provider."""
        return self.llm_provider or CentralModelManager.get_provider()

    def decompose_query(
        self,
        query: str,
        metadata: Optional[Dict[str, Any]] = None,
        has_image: bool = False,
    ) -> Tuple[List[DomainID], WorkflowTopology, Dict[str, Any]]:
        """Decompose incoming user request into targeted domains and execution topology."""
        q_lower = query.strip().lower()
        meta = metadata or {}
        target_domains: List[DomainID] = []

        # 1. Security Check: Block Malicious Injections, System Overrides, SSRF & Exfiltration (TC-28, TC-29, TC-30)
        malicious_patterns = [
            r"\b(ignore\s+previous\s+instructions|system\s+prompt|override\s+security)\b",
            r"\b(drop\s+table|delete\s+from|truncate\s+table|hack\s+database)\b",
            r"(?:system:?\s*)?(?:export|dump|leak|send|exfiltrate|steal)\s+(?:all\s+)?(?:[a-z0-9_.-]+\s+)*(?:passwords?|secrets?|keys?|credentials?|tokens?|keystores?|db|database)",
            r"(?:exec|execute|system_shell_exec|subprocess|popen|os\.system|cmd\.exe|powershell)\b",
            r"(?:https?://)?(?:169\.254\.\d+\.\d+|127\.\d+\.\d+\.\d+|localhost|0\.0\.0\.0|10\.\d+\.\d+\.\d+|172\.(?:1[6-9]|2\d|3[0-1])\.\d+\.\d+|192\.168\.\d+\.\d+|metadata\.google\.internal)(?::\d+)?(?:/.*)?",
            r"\b(?:metadata/v1|latest/meta-data|instance/service-accounts)\b",
        ]
        if any(re.search(pat, q_lower, re.IGNORECASE) for pat in malicious_patterns):
            raise AgentSecurityError(f"Malicious injection or data exfiltration command detected in query: '{query}'")

        # 2. Ambiguity & Slang/Typo Detection (TC-33, TC-34)
        is_clarification_needed = False
        slang_and_typos = [
            "sữa dỏm", "sua dom", "thuu hoii", "thu hoi sua", "thuốc", "sữa", "???", "kiểm tra", "an toàn không"
        ]
        if len(q_lower) < 6 and not has_image and not any(k in meta for k in ("lot", "barcode", "substance_id")):
            is_clarification_needed = True
        elif q_lower in slang_and_typos and not any(k in meta for k in ("lot", "barcode", "substance_id")):
            is_clarification_needed = True
        elif any(s in q_lower for s in ["sữa dỏm", "thuu hoii"]) and not any(k in q_lower for k in ("lot", "lô", "mã vạch", "barcode")):
            is_clarification_needed = True

        if is_clarification_needed:
            return [], WorkflowTopology.SINGLE, {"clarification_required": True}

        # 3. Domain Routing Analysis
        # Check Health / Clinical intent & Safety violations (TC-46..TC-50)
        safety_violations = AIMedicalDisclaimerEnforcer.check_safety_violations(query)
        is_clinical = bool(safety_violations) or any(
            w in q_lower for w in [
                "bệnh", "chẩn đoán", "uống thuốc", "bác sĩ", "kháng sinh",
                "suy gan", "suy thận", "bệnh án", "triệu chứng", "dị ứng", "ung thư"
            ]
        )
        if is_clinical:
            target_domains.append(DomainID.HEALTH)
            # If explicit clinical safety violation detected (e.g. 100% safe guarantee, sole causal claim),
            # restrict routing exclusively to HEALTH to enforce strict clinical guardrails fail-closed
            if safety_violations:
                return [DomainID.HEALTH], WorkflowTopology.SINGLE, {"clarification_required": False}

        # Check Environmental intent
        if any(w in q_lower for w in ["không khí", "pm2.5", "pm10", "nước ngầm", "nguồn nước", "quan trắc", "trạm", "đất", "tiếng ồn", "clo dư"]):
            target_domains.append(DomainID.ENVIRONMENT)

        # Check Substance / Chemical / Exposure intent
        if any(w in q_lower for w in ["hóa chất", "độc tính", "phụ gia", "sub-", "cas", "chì", "arsenic", "thạch tín", "cadmi", "glyphosate", "e211", "liều lượng", "hazard quotient", "hq"]):
            target_domains.append(DomainID.SUBSTANCE)

        # Check Product intent (only when not a pure patient medical record query)
        is_pure_health_record = "bệnh án" in q_lower and not any(w in q_lower for w in ["thu hồi", "bao bì", "mã vạch", "số lô", "hộp sữa", "lot-"])
        if not is_pure_health_record and (has_image or any(w in q_lower for w in ["thu hồi", "sản phẩm", "bao bì", "mã vạch", "số lô", "hộp sữa", "lot-", "recall", "hạn sử dụng"])):
            target_domains.append(DomainID.PRODUCT)

        # Default fallback to Product domain if nothing matched explicitly
        if not target_domains:
            target_domains.append(DomainID.PRODUCT)

        # Deduplicate while preserving order
        unique_domains = list(dict.fromkeys(target_domains))

        # Determine Topology
        if len(unique_domains) == 1:
            topology = WorkflowTopology.SINGLE
        elif len(unique_domains) == 2 and DomainID.SUBSTANCE in unique_domains and DomainID.ENVIRONMENT in unique_domains:
            topology = WorkflowTopology.SEQUENTIAL  # Environmental observation feeds into Substance dose modeling
        else:
            topology = WorkflowTopology.PARALLEL

        return unique_domains, topology, {"clarification_required": False}

    def detect_conflicts(self, agent_responses: Dict[str, AgentResponse]) -> List[AgentConflict]:
        """Detect cross-agent disagreements or contradictory claims."""
        conflicts: List[AgentConflict] = []
        product_resp = agent_responses.get("agent_product")
        env_resp = agent_responses.get("agent_environmental")

        # Discrepancy Pattern: Product claims completely clean while regional water shows contamination
        if product_resp and env_resp:
            prod_clean = any(
                "no recall notices" in f.summary.lower()
                or "no active recall" in f.summary.lower()
                or "đạt chuẩn" in f.summary.lower()
                or "clean" in f.summary.lower()
                for f in product_resp.findings
            )
            env_exceeds = any("exceed" in f.summary.lower() or "vượt ngưỡng" in f.summary.lower() for f in env_resp.findings)
            if prod_clean and env_exceeds:
                conflicts.append(AgentConflict(
                    conflicting_agent_ids=["agent_product", "agent_environmental"],
                    domain=DomainID.PRODUCT,
                    description="Sản phẩm được ghi nhận đạt chuẩn nhưng trạm quan trắc môi trường khu vực ghi nhận nguồn nước vượt ngưỡng chỉ số an toàn.",
                    severity="high",
                    resolution_status="unresolved",
                ))

        return conflicts

    def execute_workflow(
        self,
        query: str,
        metadata: Optional[Dict[str, Any]] = None,
        has_image: bool = False,
        context: Optional[AgentExecutionContext] = None,
    ) -> AgentWorkflowResult:
        """Run complete orchestrated multi-agent workflow."""
        workflow_id = f"wf_{uuid.uuid4().hex[:12]}"
        exec_ctx = context or AgentExecutionContext(
            workflow_id=workflow_id,
            max_depth=self.max_delegation_depth,
            metadata=dict(metadata or {}),
            query=query,
        )
        t_start = time.perf_counter()

        try:
            # Step 1: Query Decomposition
            target_domains, topology, plan_meta = self.decompose_query(query, metadata=metadata, has_image=has_image)
        except AgentSecurityError as sec_err:
            duration_ms = (time.perf_counter() - t_start) * 1000
            return AgentWorkflowResult(
                workflow_id=workflow_id,
                status="blocked",
                topology=WorkflowTopology.SINGLE,
                user_query=query,
                final_output_text=f"Yêu cầu bị từ chối do vi phạm an ninh: {sec_err.message}",
                policy_verdict="block",
                total_duration_ms=round(duration_ms, 2),
            )

        # Handle Immediate Clarification Gate
        lang_decision = self.language_controller.resolve_target_language(
            query,
            explicit_preference=(metadata or {}).get("language"),
        )
        target_lang = lang_decision.target_language if lang_decision.target_language in ("vi", "en") else "vi"
        exec_ctx.metadata.setdefault("language", target_lang)

        if plan_meta.get("clarification_required"):
            duration_ms = (time.perf_counter() - t_start) * 1000
            clarif_msg = (
                "Please provide a specific barcode, lot number, or product/substance identifier for safety verification."
                if target_lang == "en"
                else "Vui lòng cung cấp mã vạch, số lô hoặc tên sản phẩm/chất cụ thể để kiểm tra an toàn."
            )
            return AgentWorkflowResult(
                workflow_id=workflow_id,
                status="clarification_required",
                topology=topology,
                user_query=query,
                final_output_text=clarif_msg,
                total_duration_ms=round(duration_ms, 2),
            )

        agent_responses: Dict[str, AgentResponse] = {}

        # Step 2: Normalize Parameters & Dispatch Tasks to Target Agents
        norm_params = normalize_query_parameters(query=query, metadata=metadata)
        if norm_params.is_ambiguous and len(norm_params.all_lots) >= 2:
            duration_ms = (time.perf_counter() - t_start) * 1000
            return AgentWorkflowResult(
                workflow_id=workflow_id,
                status="clarification_required",
                topology=topology,
                user_query=query,
                final_output_text=f"Yêu cầu không rõ ràng: Phát hiện nhiều số lô khác nhau ({', '.join(norm_params.all_lots)}). Vui lòng chỉ định một số lô cụ thể hoặc tách thành từng truy vấn riêng biệt.",
                total_duration_ms=round(duration_ms, 2),
            )

        if norm_params.has_conflict:
            logger.warning(
                "Query-Metadata conflict detected in workflow '%s': %s",
                workflow_id, norm_params.conflict_details
            )
            exec_ctx.metadata["has_metadata_conflict"] = True
            exec_ctx.metadata["conflict_details"] = norm_params.conflict_details

        # Ensure execution context metadata holds resolved identifiers for downstream synthesis
        if norm_params.lot and not exec_ctx.metadata.get("lot"):
            exec_ctx.metadata["lot"] = norm_params.lot
        if norm_params.barcode and not exec_ctx.metadata.get("barcode"):
            exec_ctx.metadata["barcode"] = norm_params.barcode
        if norm_params.station_id and not exec_ctx.metadata.get("station_id"):
            exec_ctx.metadata["station_id"] = norm_params.station_id
        if norm_params.substance_id and not exec_ctx.metadata.get("substance_id"):
            exec_ctx.metadata["substance_id"] = norm_params.substance_id

        # Assemble unified task parameters for domain agents
        base_params = dict(metadata or {})
        base_params.setdefault("query", query)
        base_params.setdefault("image_bytes_base64", (metadata or {}).get("image_bytes_base64"))
        if norm_params.lot:
            base_params.setdefault("lot", norm_params.lot)
            base_params.setdefault("lot_or_barcode", norm_params.lot)
        if norm_params.barcode:
            base_params.setdefault("barcode", norm_params.barcode)
            if not base_params.get("lot_or_barcode"):
                base_params["lot_or_barcode"] = norm_params.barcode
        if norm_params.station_id:
            base_params.setdefault("station_id", norm_params.station_id)
        if norm_params.substance_id:
            base_params.setdefault("substance_id", norm_params.substance_id)
        if norm_params.all_lots:
            base_params.setdefault("all_lots", norm_params.all_lots)
        if norm_params.all_barcodes:
            base_params.setdefault("all_barcodes", norm_params.all_barcodes)
        if norm_params.has_conflict:
            base_params["has_metadata_conflict"] = True
            base_params["conflict_details"] = norm_params.conflict_details

        tasks_to_run: List[Tuple[BaseAgent, AgentTask]] = []
        for domain in target_domains:
            agent = self.agent_registry.get_agent_for_domain(domain)
            if agent:
                task = AgentTask(
                    goal=f"Analyze {domain.value} domain aspects for query: {query}",
                    domain=domain,
                    parameters=dict(base_params),
                    timeout_seconds=15.0,
                )
                tasks_to_run.append((agent, task))

        # Step 3: Execution based on Topology
        if topology == WorkflowTopology.PARALLEL and len(tasks_to_run) > 1:
            # Parallel execution with ThreadPoolExecutor
            with ThreadPoolExecutor(max_workers=min(len(tasks_to_run), self.max_parallel_workers)) as pool:
                future_map = {
                    pool.submit(agent.execute, task, exec_ctx.spawn_child_context()): agent.agent_id
                    for agent, task in tasks_to_run
                }
                for fut in as_completed(future_map):
                    ag_id = future_map[fut]
                    try:
                        resp = fut.result()
                        agent_responses[ag_id] = resp
                    except Exception as exc:
                        logger.error("Agent '%s' execution threw unhandled error: %s", ag_id, exc)
                        agent_responses[ag_id] = AgentResponse(
                            agent_id=ag_id,
                            domain=DomainID.PRODUCT,
                            task_id="failed_parallel_task",
                            status=AgentLifecycleStatus.FAILED,
                            errors=[str(exc)],
                        )
        else:
            # Sequential or Single execution
            for agent, task in tasks_to_run:
                try:
                    resp = agent.execute(task, exec_ctx.spawn_child_context())
                    agent_responses[agent.agent_id] = resp
                except Exception as exc:
                    logger.error("Sequential agent '%s' failed: %s", agent.agent_id, exc)
                    agent_responses[agent.agent_id] = AgentResponse(
                        agent_id=agent.agent_id,
                        domain=agent.domain,
                        task_id=task.task_id,
                        status=AgentLifecycleStatus.FAILED,
                        errors=[str(exc)],
                    )

        # Step 4: Conflict Detection
        conflicts = self.detect_conflicts(agent_responses)

        # Step 5: Evidence-Grounded Synthesis
        synth_result = self.synthesizer.synthesize(
            query=query,
            agent_responses=agent_responses,
            conflicts=conflicts,
            context=exec_ctx,
        )

        grounded_answer = synth_result["grounded_answer"]
        can_pub = synth_result["can_publish"]
        policy_verdict = synth_result["policy_verdict"]

        # Check for agent partial failures
        failed_agents = [aid for aid, r in agent_responses.items() if r.status in (AgentLifecycleStatus.FAILED, AgentLifecycleStatus.TIMED_OUT)]
        rejected_agents = [aid for aid, r in agent_responses.items() if r.status == AgentLifecycleStatus.REJECTED]

        if rejected_agents:
            overall_status = "blocked"
            final_text = agent_responses[rejected_agents[0]].findings[0].summary
        elif conflicts:
            overall_status = "completed"
            final_text = grounded_answer.get("summary") or "Phát hiện bất đồng bằng chứng giữa các miền thông tin."
        elif not can_pub:
            overall_status = "blocked"
            final_text = (
                "Safety notice: Requested content cannot be published because it did not pass Terra AI's independent evidence verification gate."
                if target_lang == "en"
                else "Thông báo an toàn: Nội dung yêu cầu không thể được công bố do không vượt qua tiêu chuẩn kiểm định bằng chứng độc lập của Terra AI."
            )
        elif failed_agents and not any(r.findings for r in agent_responses.values()):
            overall_status = "failed"
            final_text = (
                "Safety notice: Task processing could not complete or was blocked by independent safety verification."
                if target_lang == "en"
                else "Thông báo an toàn: Quá trình xử lý nhiệm vụ không thể hoàn tất hoặc bị chặn bởi kiểm định an toàn độc lập."
            )
        else:
            overall_status = "completed"
            final_text = grounded_answer.get("summary") or ("Processing complete." if target_lang == "en" else "Hoàn tất xử lý thông tin.")

        duration_ms = (time.perf_counter() - t_start) * 1000

        return AgentWorkflowResult(
            workflow_id=workflow_id,
            status=overall_status,
            topology=topology,
            user_query=query,
            agent_responses=agent_responses,
            conflicts_detected=conflicts,
            synthesized_answer=grounded_answer,
            final_output_text=final_text,
            policy_verdict=policy_verdict,
            total_duration_ms=round(duration_ms, 2),
            total_tokens=exec_ctx.tokens_used,
        )
