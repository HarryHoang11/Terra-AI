"""Unit Tests for BaseAgent and Lifecycle State Machine (Phase 16)."""

import pytest
import time

from packages.agents.base import BaseAgent
from packages.agents.context import AgentExecutionContext
from packages.agents.exceptions import (
    AgentBudgetExceededError,
    AgentConfigurationError,
    AgentSecurityError,
    AgentStateError,
    AgentTimeoutError,
)
from packages.agents.models import (
    AgentCapability,
    AgentLifecycleStatus,
    AgentResponse,
    AgentTask,
)
from packages.orchestrator.tools import create_default_tool_registry
from packages.schemas.domain import DomainID


class DummyWorkingAgent(BaseAgent):
    """Test concrete implementation of BaseAgent."""

    def __init__(self, tool_registry, agent_id="dummy_agent", capabilities=None):
        super().__init__(
            agent_id=agent_id,
            domain=DomainID.PRODUCT,
            description="Dummy test agent",
            capabilities=capabilities or {AgentCapability.PRODUCT_LOOKUP},
            tool_registry=tool_registry,
        )

    def _run_task(self, task: AgentTask, context: AgentExecutionContext) -> AgentResponse:
        if task.parameters.get("simulate_error"):
            raise ValueError("Simulated task error")
        if task.parameters.get("simulate_timeout"):
            time.sleep(0.3)
        return AgentResponse(
            agent_id=self.agent_id,
            domain=self.domain,
            task_id=task.task_id,
            status=AgentLifecycleStatus.RUNNING,
        )


def test_base_agent_initialization():
    registry = create_default_tool_registry()
    agent = DummyWorkingAgent(tool_registry=registry)
    assert agent.agent_id == "dummy_agent"
    assert agent.status == AgentLifecycleStatus.IDLE
    assert agent.domain == DomainID.PRODUCT
    assert AgentCapability.PRODUCT_LOOKUP in agent.capabilities


def test_base_agent_empty_id_rejected():
    registry = create_default_tool_registry()
    with pytest.raises(AgentConfigurationError):
        DummyWorkingAgent(tool_registry=registry, agent_id="")


def test_valid_lifecycle_transitions():
    registry = create_default_tool_registry()
    agent = DummyWorkingAgent(tool_registry=registry)

    assert agent.status == AgentLifecycleStatus.IDLE
    agent.transition_to(AgentLifecycleStatus.INITIALIZING)
    assert agent.status == AgentLifecycleStatus.INITIALIZING
    agent.transition_to(AgentLifecycleStatus.RUNNING)
    assert agent.status == AgentLifecycleStatus.RUNNING
    agent.transition_to(AgentLifecycleStatus.VERIFYING)
    assert agent.status == AgentLifecycleStatus.VERIFYING
    agent.transition_to(AgentLifecycleStatus.COMPLETED)
    assert agent.status == AgentLifecycleStatus.COMPLETED


def test_invalid_lifecycle_transitions():
    registry = create_default_tool_registry()
    agent = DummyWorkingAgent(tool_registry=registry)

    # Cannot transition directly from IDLE to COMPLETED
    with pytest.raises(AgentStateError):
        agent.transition_to(AgentLifecycleStatus.COMPLETED)

    # Cannot transition directly from IDLE to RUNNING
    with pytest.raises(AgentStateError):
        agent.transition_to(AgentLifecycleStatus.RUNNING)


def test_terminal_state_immutability():
    registry = create_default_tool_registry()
    agent = DummyWorkingAgent(tool_registry=registry)

    agent.transition_to(AgentLifecycleStatus.INITIALIZING)
    agent.transition_to(AgentLifecycleStatus.FAILED)
    assert agent.status == AgentLifecycleStatus.FAILED

    # Terminal state FAILED cannot transition anywhere
    with pytest.raises(AgentStateError):
        agent.transition_to(AgentLifecycleStatus.IDLE)

    with pytest.raises(AgentStateError):
        agent.transition_to(AgentLifecycleStatus.RUNNING)


def test_agent_execution_success():
    registry = create_default_tool_registry()
    agent = DummyWorkingAgent(tool_registry=registry)
    task = AgentTask(goal="Test goal", domain=DomainID.PRODUCT)
    ctx = AgentExecutionContext()

    resp = agent.execute(task, ctx)
    assert resp.status == AgentLifecycleStatus.COMPLETED
    assert agent.status == AgentLifecycleStatus.COMPLETED
    assert resp.agent_id == "dummy_agent"
    assert resp.duration_ms >= 0.0


def test_agent_execution_domain_mismatch_fails():
    registry = create_default_tool_registry()
    agent = DummyWorkingAgent(tool_registry=registry)
    # Agent is PRODUCT domain, task is ENVIRONMENT domain
    task = AgentTask(goal="Test goal", domain=DomainID.ENVIRONMENT)
    ctx = AgentExecutionContext()

    # Domain mismatch should fail safely
    agent.domain = DomainID.SUBSTANCE
    resp = agent.execute(task, ctx)
    assert resp.status == AgentLifecycleStatus.FAILED
    assert any("Domain mismatch" in err for err in resp.errors)


def test_agent_execution_unauthorized_tool_rejected():
    registry = create_default_tool_registry()
    # Agent only has PRODUCT_LOOKUP capability; cannot call exposure_assessment
    agent = DummyWorkingAgent(tool_registry=registry, capabilities={AgentCapability.PRODUCT_LOOKUP})
    task = AgentTask(goal="Test goal", domain=DomainID.PRODUCT)
    ctx = AgentExecutionContext()

    with pytest.raises(AgentSecurityError):
        agent.call_tool("exposure_assessment", {}, ctx)


def test_agent_execution_timeout():
    registry = create_default_tool_registry()
    agent = DummyWorkingAgent(tool_registry=registry)
    task = AgentTask(
        goal="Slow task",
        domain=DomainID.PRODUCT,
        parameters={"simulate_timeout": True},
        timeout_seconds=0.1,  # 100ms timeout
        max_retries=0,
    )
    ctx = AgentExecutionContext(timeout_seconds=0.1)

    resp = agent.execute(task, ctx)
    assert resp.status in (AgentLifecycleStatus.TIMED_OUT, AgentLifecycleStatus.FAILED)


def test_context_budget_exceeded():
    ctx = AgentExecutionContext(token_budget=100)
    ctx.consume_tokens(50, 40)
    assert ctx.tokens_used == 90

    with pytest.raises(AgentBudgetExceededError):
        ctx.consume_tokens(20, 0)
