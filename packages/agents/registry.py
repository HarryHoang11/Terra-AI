"""Agent Registry and Permission-Enforcing Tool Gate (Phase 16)."""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional, Set

from packages.agents.exceptions import (
    AgentConfigurationError,
    AgentSecurityError,
)
from packages.agents.models import AgentCapability
from packages.orchestrator.tools import BaseTool, ToolRegistry, ToolResult
from packages.schemas.domain import DomainID

logger = logging.getLogger(__name__)

# Capability to tool name mapping
CAPABILITY_TOOL_MAPPING: Dict[AgentCapability, Set[str]] = {
    AgentCapability.PRODUCT_LOOKUP: {"rag_retrieval", "hybrid_retrieval", "policy_check"},
    AgentCapability.PACKAGING_OCR: {"ocr_inspection", "rag_retrieval"},
    AgentCapability.ENVIRONMENTAL_MONITORING: {"hybrid_retrieval", "rag_retrieval", "cross_domain_reasoning"},
    AgentCapability.CHEMICAL_TOXICOLOGY: {"rag_retrieval", "hybrid_retrieval", "exposure_assessment", "risk_assessment"},
    AgentCapability.EXPOSURE_CALCULATION: {"exposure_assessment", "risk_assessment"},
    AgentCapability.SYNTHETIC_CLINICAL_ANALYSIS: {"hybrid_retrieval", "cross_domain_reasoning", "policy_check"},
    AgentCapability.SYNTHESIS: {"policy_check"},
}


class AgentToolRegistry:
    """Capability-scoped wrapper over the global ToolRegistry.
    
    Guarantees:
    - An agent can ONLY invoke tools mapped to its declared capabilities.
    - Undeclared or unauthorized tool access is blocked fail-closed.
    - All tool executions are tracked in the agent's audit trace.
    """

    def __init__(
        self,
        base_registry: ToolRegistry,
        allowed_capabilities: Set[AgentCapability],
        agent_id: str,
    ):
        self.base_registry = base_registry
        self.allowed_capabilities = allowed_capabilities
        self.agent_id = agent_id

        # Compute allowable tool names from capabilities
        self._allowed_tool_names: Set[str] = set()
        for cap in allowed_capabilities:
            self._allowed_tool_names.update(CAPABILITY_TOOL_MAPPING.get(cap, set()))

    def has_tool(self, tool_name: str) -> bool:
        """Check if tool is in allowed tools and in base registry."""
        return tool_name in self._allowed_tool_names and self.base_registry.has_tool(tool_name)

    def execute(
        self,
        tool_name: str,
        tool_input: Dict[str, Any],
        context: Optional[Dict[str, Any]] = None,
    ) -> ToolResult:
        """Execute tool if permitted for this agent, otherwise reject fail-closed."""
        if tool_name not in self._allowed_tool_names:
            msg = (
                f"Security violation: Agent '{self.agent_id}' attempted to execute unauthorized tool '{tool_name}'. "
                f"Allowed tools: {sorted(list(self._allowed_tool_names))}."
            )
            logger.warning(msg)
            raise AgentSecurityError(msg, agent_id=self.agent_id)

        return self.base_registry.execute(tool_name, tool_input, context=context)


class AgentRegistry:
    """Central registry tracking active, operational domain agents."""

    def __init__(self):
        self._agents: Dict[str, Any] = {}
        self._domain_index: Dict[DomainID, str] = {}

    def register(self, agent: Any) -> None:
        """Register an agent instance."""
        if not hasattr(agent, "agent_id") or not agent.agent_id:
            raise AgentConfigurationError("Agent must have a non-empty 'agent_id'.")
        if not hasattr(agent, "domain") or not agent.domain:
            raise AgentConfigurationError("Agent must declare a valid 'domain'.")

        self._agents[agent.agent_id] = agent
        self._domain_index[agent.domain] = agent.agent_id
        logger.info("Registered agent '%s' for domain '%s'", agent.agent_id, agent.domain.value)

    def get_agent(self, agent_id: str) -> Optional[Any]:
        """Look up agent by unique ID."""
        return self._agents.get(agent_id)

    def get_agent_for_domain(self, domain: DomainID) -> Optional[Any]:
        """Look up the primary agent registered for a specific domain."""
        agent_id = self._domain_index.get(domain)
        if agent_id:
            return self._agents.get(agent_id)
        return None

    def list_agents(self) -> List[str]:
        """Return IDs of all registered agents."""
        return sorted(list(self._agents.keys()))

    def list_domains(self) -> List[DomainID]:
        """Return list of domains with registered agents."""
        return sorted(list(self._domain_index.keys()), key=lambda d: d.value)
