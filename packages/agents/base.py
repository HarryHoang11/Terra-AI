"""Abstract Base Agent Abstraction with State Machine & Budget Rails (Phase 16)."""

from __future__ import annotations

from abc import ABC, abstractmethod
import logging
import time
from typing import Any, Dict, List, Optional, Set

from packages.agents.context import AgentExecutionContext
from packages.agents.exceptions import (
    AgentBudgetExceededError,
    AgentConfigurationError,
    AgentException,
    AgentSecurityError,
    AgentStateError,
    AgentTimeoutError,
    AgentToolExecutionError,
)
from packages.agents.models import (
    AgentCapability,
    AgentExecutionTrace,
    AgentFinding,
    AgentLifecycleStatus,
    AgentResponse,
    AgentTask,
)
from packages.agents.registry import AgentToolRegistry
from packages.config.settings import get_settings
from packages.orchestrator.tools import ToolRegistry, ToolResult
from packages.providers.llm import BaseLLMProvider
from packages.providers.ollama import CentralModelManager
from packages.schemas.domain import DomainID

logger = logging.getLogger(__name__)

# Valid state machine transitions
ALLOWED_TRANSITIONS: Dict[AgentLifecycleStatus, Set[AgentLifecycleStatus]] = {
    AgentLifecycleStatus.IDLE: {
        AgentLifecycleStatus.INITIALIZING,
    },
    AgentLifecycleStatus.INITIALIZING: {
        AgentLifecycleStatus.RUNNING,
        AgentLifecycleStatus.FAILED,
        AgentLifecycleStatus.CANCELLED,
    },
    AgentLifecycleStatus.RUNNING: {
        AgentLifecycleStatus.VERIFYING,
        AgentLifecycleStatus.FAILED,
        AgentLifecycleStatus.TIMED_OUT,
        AgentLifecycleStatus.CANCELLED,
        AgentLifecycleStatus.REJECTED,
    },
    AgentLifecycleStatus.VERIFYING: {
        AgentLifecycleStatus.COMPLETED,
        AgentLifecycleStatus.FAILED,
        AgentLifecycleStatus.REJECTED,
    },
    # Terminal states
    AgentLifecycleStatus.COMPLETED: set(),
    AgentLifecycleStatus.FAILED: set(),
    AgentLifecycleStatus.TIMED_OUT: set(),
    AgentLifecycleStatus.CANCELLED: set(),
    AgentLifecycleStatus.REJECTED: set(),
}


class BaseAgent(ABC):
    """Abstract base class for all autonomous domain and supervisor agents."""

    def __init__(
        self,
        agent_id: str,
        domain: DomainID,
        description: str,
        capabilities: Set[AgentCapability],
        tool_registry: ToolRegistry,
        llm_provider: Optional[BaseLLMProvider] = None,
        model_config: Optional[Dict[str, Any]] = None,
        timeout_seconds: float = 15.0,
        max_retries: int = 2,
    ):
        if not agent_id or not agent_id.strip():
            raise AgentConfigurationError("Agent must declare a non-empty 'agent_id'.")
        self.agent_id = agent_id
        self.domain = domain
        self.description = description
        self.capabilities = capabilities
        self.llm_provider = llm_provider
        self.model_config = model_config or {"model": get_settings().ollama_model, "temperature": 0.0}
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries

        # Build capability-scoped tool registry
        self.tool_registry = AgentToolRegistry(
            base_registry=tool_registry,
            allowed_capabilities=capabilities,
            agent_id=self.agent_id,
        )
        self._status = AgentLifecycleStatus.IDLE
        self._execution_trace = AgentExecutionTrace()

    def get_llm_provider(self) -> BaseLLMProvider:
        """Return injected LLM provider or the shared centralized local provider."""
        return self.llm_provider or CentralModelManager.get_provider()

    @property
    def status(self) -> AgentLifecycleStatus:
        """Current lifecycle status."""
        return self._status

    def transition_to(self, target_status: AgentLifecycleStatus, reason: Optional[str] = None) -> None:
        """Transition agent lifecycle state, enforcing strict FSM transitions."""
        allowed = ALLOWED_TRANSITIONS.get(self._status, set())
        if target_status not in allowed:
            msg = (
                f"Invalid agent state transition for '{self.agent_id}': "
                f"cannot transition from '{self._status.value}' to '{target_status.value}'. "
                f"Allowed targets: {[s.value for s in allowed]}."
            )
            logger.error(msg)
            raise AgentStateError(msg, agent_id=self.agent_id, domain=self.domain.value)

        logger.debug(
            "Agent '%s' transitioned: %s -> %s (reason: %s)",
            self.agent_id,
            self._status.value,
            target_status.value,
            reason or "normal",
        )
        self._status = target_status

    def reset_status(self) -> None:
        """Reset agent from a terminal state back to IDLE for subsequent task execution."""
        self._status = AgentLifecycleStatus.IDLE
        self._execution_trace = AgentExecutionTrace()

    def call_tool(
        self,
        tool_name: str,
        tool_input: Dict[str, Any],
        context: AgentExecutionContext,
    ) -> ToolResult:
        """Execute a tool through the scoped tool registry, auditing latency and tracing."""
        context.check_limits()
        t0 = time.perf_counter()

        res = self.tool_registry.execute(tool_name, tool_input, context=context.metadata)
        duration_ms = (time.perf_counter() - t0) * 1000

        self._execution_trace.tool_calls.append({
            "tool_name": tool_name,
            "success": res.success,
            "latency_ms": round(duration_ms, 2),
            "evidence_count": len(res.evidence_records),
            "error": res.error,
        })
        return res

    def execute(self, task: AgentTask, context: AgentExecutionContext) -> AgentResponse:
        """Execute assigned task with lifecycle state management, timeouts, and retries."""
        # Reset state to IDLE before execution
        self.reset_status()
        t_start = time.perf_counter()

        # Step 1: Pre-execution domain check
        if task.domain != self.domain and self.domain != DomainID.PRODUCT:
            # Domain mismatch
            self.transition_to(AgentLifecycleStatus.INITIALIZING)
            self.transition_to(AgentLifecycleStatus.FAILED, reason="Domain mismatch")
            return AgentResponse(
                agent_id=self.agent_id,
                domain=self.domain,
                task_id=task.task_id,
                status=AgentLifecycleStatus.FAILED,
                errors=[f"Domain mismatch: task targeted '{task.domain.value}', but agent owns '{self.domain.value}'."],
                duration_ms=(time.perf_counter() - t_start) * 1000,
            )

        self.transition_to(AgentLifecycleStatus.INITIALIZING)

        # Step 2: Transition to RUNNING
        self.transition_to(AgentLifecycleStatus.RUNNING)

        allowed_attempts = task.max_retries + 1
        last_error: Optional[str] = None

        for attempt in range(allowed_attempts):
            try:
                context.check_limits()
                sub_context = context.spawn_child_context(sub_timeout=task.timeout_seconds)

                # Execute domain-specific logic
                response = self._run_task(task, sub_context)
                sub_context.check_limits()

                # Step 3: Transition to VERIFYING
                self.transition_to(AgentLifecycleStatus.VERIFYING)

                # Validate response integrity
                if response.status == AgentLifecycleStatus.REJECTED:
                    self.transition_to(AgentLifecycleStatus.REJECTED, reason="Task was rejected by domain guardrail")
                    duration_ms = (time.perf_counter() - t_start) * 1000
                    response.duration_ms = round(duration_ms, 2)
                    response.execution_trace = self._execution_trace
                    response.execution_trace.duration_ms = round(duration_ms, 2)
                    return response

                if response.status == AgentLifecycleStatus.FAILED:
                    self.transition_to(AgentLifecycleStatus.FAILED, reason="Task reported failure")
                    duration_ms = (time.perf_counter() - t_start) * 1000
                    response.duration_ms = round(duration_ms, 2)
                    response.execution_trace = self._execution_trace
                    response.execution_trace.duration_ms = round(duration_ms, 2)
                    return response

                # Step 4: Transition to COMPLETED
                self.transition_to(AgentLifecycleStatus.COMPLETED)
                duration_ms = (time.perf_counter() - t_start) * 1000
                response.status = AgentLifecycleStatus.COMPLETED
                response.duration_ms = round(duration_ms, 2)
                response.execution_trace = self._execution_trace
                response.execution_trace.duration_ms = round(duration_ms, 2)
                return response

            except AgentTimeoutError as timeout_err:
                last_error = f"Timeout on attempt {attempt + 1}: {timeout_err}"
                if attempt == allowed_attempts - 1:
                    self.transition_to(AgentLifecycleStatus.TIMED_OUT, reason=str(timeout_err))
                    return AgentResponse(
                        agent_id=self.agent_id,
                        domain=self.domain,
                        task_id=task.task_id,
                        status=AgentLifecycleStatus.TIMED_OUT,
                        errors=[last_error],
                        duration_ms=(time.perf_counter() - t_start) * 1000,
                        execution_trace=self._execution_trace,
                    )
            except AgentBudgetExceededError as budget_err:
                self.transition_to(AgentLifecycleStatus.FAILED, reason=str(budget_err))
                return AgentResponse(
                    agent_id=self.agent_id,
                    domain=self.domain,
                    task_id=task.task_id,
                    status=AgentLifecycleStatus.FAILED,
                    errors=[f"Resource budget exceeded: {budget_err}"],
                    duration_ms=(time.perf_counter() - t_start) * 1000,
                    execution_trace=self._execution_trace,
                )
            except AgentSecurityError as sec_err:
                self.transition_to(AgentLifecycleStatus.REJECTED, reason=str(sec_err))
                return AgentResponse(
                    agent_id=self.agent_id,
                    domain=self.domain,
                    task_id=task.task_id,
                    status=AgentLifecycleStatus.REJECTED,
                    errors=[f"Security policy violation: {sec_err}"],
                    duration_ms=(time.perf_counter() - t_start) * 1000,
                    execution_trace=self._execution_trace,
                )
            except Exception as unhandled_err:
                last_error = f"Exception on attempt {attempt + 1}: {unhandled_err}"
                if attempt == allowed_attempts - 1:
                    self.transition_to(AgentLifecycleStatus.FAILED, reason=str(unhandled_err))
                    return AgentResponse(
                        agent_id=self.agent_id,
                        domain=self.domain,
                        task_id=task.task_id,
                        status=AgentLifecycleStatus.FAILED,
                        errors=[last_error],
                        duration_ms=(time.perf_counter() - t_start) * 1000,
                        execution_trace=self._execution_trace,
                    )

        # Retries exhausted
        self.transition_to(AgentLifecycleStatus.FAILED, reason="Retries exhausted")
        return AgentResponse(
            agent_id=self.agent_id,
            domain=self.domain,
            task_id=task.task_id,
            status=AgentLifecycleStatus.FAILED,
            errors=[last_error or "Retries exhausted without successful outcome."],
            duration_ms=(time.perf_counter() - t_start) * 1000,
            execution_trace=self._execution_trace,
        )

    @abstractmethod
    def _run_task(self, task: AgentTask, context: AgentExecutionContext) -> AgentResponse:
        """Domain-specific task execution implementation."""
        pass
