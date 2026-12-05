"""High-Level Multi-Agent Orchestrator & Backward-Compatibility Gateway (Phase 16)."""

from __future__ import annotations

import logging
from typing import Any, Dict, Optional

from packages.agents.domain.environmental import EnvironmentalIntelligenceAgent
from packages.agents.domain.product import ProductIntelligenceAgent
from packages.agents.domain.substance import SubstanceIntelligenceAgent
from packages.agents.domain.synthetic_clinical import SyntheticClinicalIntelligenceAgent
from packages.agents.models import AgentWorkflowResult
from packages.agents.registry import AgentRegistry
from packages.agents.supervisor import SupervisorAgent
from packages.agents.synthesizer import GroundedSynthesizer
from packages.orchestrator.compound_system import CompoundSystemResponse
from packages.orchestrator.tools import ToolRegistry, create_default_tool_registry
from packages.providers.llm import BaseLLMProvider
from packages.providers.ollama import CentralModelManager
from packages.schemas.plan import PlanStatus, TaskPlan
from packages.schemas.router import RouterInputEnvelope
from services.verifier.policy_gate import PolicyGateEngine

logger = logging.getLogger(__name__)


class AgentOrchestrator:
    """Master facade for multi-agent system initialization, execution, and backward compatibility."""

    def __init__(
        self,
        supervisor: SupervisorAgent,
        agent_registry: AgentRegistry,
        tool_registry: ToolRegistry,
        policy_gate: Optional[PolicyGateEngine] = None,
        llm_provider: Optional[BaseLLMProvider] = None,
    ):
        self.supervisor = supervisor
        self.agent_registry = agent_registry
        self.tool_registry = tool_registry
        self.policy_gate = policy_gate or PolicyGateEngine()
        self.llm_provider = llm_provider

    @classmethod
    def create_default(
        cls,
        evidence_repository: Optional[Any] = None,
        tool_registry: Optional[ToolRegistry] = None,
        policy_gate: Optional[PolicyGateEngine] = None,
        llm_provider: Optional[BaseLLMProvider] = None,
    ) -> AgentOrchestrator:
        """Instantiate a fully wired multi-agent orchestrator with all 4 domain agents."""
        p_gate = policy_gate or PolicyGateEngine()
        provider = llm_provider or CentralModelManager.get_provider()

        # Tools
        t_registry = tool_registry or create_default_tool_registry(
            evidence_repository=evidence_repository,
            policy_gate=p_gate,
        )

        # Domain Agents
        registry = AgentRegistry()
        product_agent = ProductIntelligenceAgent(tool_registry=t_registry, llm_provider=provider)
        env_agent = EnvironmentalIntelligenceAgent(tool_registry=t_registry, llm_provider=provider)
        substance_agent = SubstanceIntelligenceAgent(tool_registry=t_registry, llm_provider=provider)
        clinical_agent = SyntheticClinicalIntelligenceAgent(tool_registry=t_registry, llm_provider=provider)

        registry.register(product_agent)
        registry.register(env_agent)
        registry.register(substance_agent)
        registry.register(clinical_agent)

        synthesizer = GroundedSynthesizer(policy_gate=p_gate, llm_provider=provider)
        supervisor = SupervisorAgent(
            agent_registry=registry,
            synthesizer=synthesizer,
            policy_gate=p_gate,
            llm_provider=provider,
        )

        return cls(
            supervisor=supervisor,
            agent_registry=registry,
            tool_registry=t_registry,
            policy_gate=p_gate,
            llm_provider=provider,
        )

    def run(
        self,
        query: str,
        metadata: Optional[Dict[str, Any]] = None,
        has_image: bool = False,
    ) -> AgentWorkflowResult:
        """Direct multi-agent workflow invocation returning AgentWorkflowResult."""
        return self.supervisor.execute_workflow(query=query, metadata=metadata, has_image=has_image)

    def process(self, envelope: RouterInputEnvelope) -> CompoundSystemResponse:
        """Backward-compatibility adapter accepting RouterInputEnvelope and returning CompoundSystemResponse."""
        wf_res = self.supervisor.execute_workflow(
            query=envelope.user_query,
            metadata=envelope.metadata,
            has_image=envelope.has_image,
        )

        plan_status = PlanStatus.COMPLETED
        if wf_res.status == "clarification_required":
            plan_status = PlanStatus.CLARIFICATION_REQUIRED
        elif wf_res.status == "blocked":
            plan_status = PlanStatus.BLOCKED
        elif wf_res.status == "failed":
            plan_status = PlanStatus.FAILED

        dummy_plan = TaskPlan(
            plan_id=wf_res.workflow_id,
            goal=envelope.user_query,
            status=plan_status,
            steps=[],
            clarification_question=wf_res.final_output_text if wf_res.status == "clarification_required" else None,
            error_message=wf_res.final_output_text if wf_res.status in ("blocked", "failed") else None,
            metadata={"request_id": envelope.request_id},
        )

        return CompoundSystemResponse(
            request_id=envelope.request_id,
            status=wf_res.status,
            final_output_text=wf_res.final_output_text,
            plan=dummy_plan,
            publish_response=None,
            audit_event_count=len(wf_res.agent_responses),
        )
