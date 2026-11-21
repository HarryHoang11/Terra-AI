"""Execution Context and Resource Budgeting for Agents (Phase 16)."""

from __future__ import annotations

import time
from typing import Any, Dict, Optional
import uuid

from packages.agents.exceptions import (
    AgentBudgetExceededError,
    AgentDelegationError,
    AgentTimeoutError,
)


class AgentExecutionContext:
    """Manages execution scope, token budgets, timeout enforcement, and tenant identity."""

    def __init__(
        self,
        correlation_id: Optional[str] = None,
        workflow_id: Optional[str] = None,
        user_id: Optional[str] = None,
        user_role: str = "user",
        tenant_id: Optional[str] = None,
        token_budget: int = 8000,
        cost_budget: float = 0.50,
        timeout_seconds: float = 30.0,
        depth: int = 0,
        max_depth: int = 4,
        metadata: Optional[Dict[str, Any]] = None,
        query: Optional[str] = None,
    ):
        self.correlation_id = correlation_id or f"corr_{uuid.uuid4().hex[:12]}"
        self.workflow_id = workflow_id or f"wf_{uuid.uuid4().hex[:12]}"
        self.user_id = user_id
        self.user_role = user_role
        self.tenant_id = tenant_id or "default_tenant"
        self.token_budget = token_budget
        self.tokens_used = 0
        self.cost_budget = cost_budget
        self.cost_accrued = 0.0
        self.timeout_seconds = timeout_seconds
        self.start_time = time.perf_counter()
        self.depth = depth
        self.max_depth = max_depth
        self.metadata: Dict[str, Any] = metadata or {}
        self.query = query

    @property
    def elapsed_seconds(self) -> float:
        """Elapsed time since context creation in seconds."""
        return time.perf_counter() - self.start_time

    @property
    def remaining_seconds(self) -> float:
        """Remaining execution time before timeout."""
        return max(0.0, self.timeout_seconds - self.elapsed_seconds)

    def check_limits(self) -> None:
        """Verify execution limits; raise typed exception if budget or timeout exceeded."""
        if self.elapsed_seconds > self.timeout_seconds:
            raise AgentTimeoutError(
                f"Execution timed out: elapsed {self.elapsed_seconds:.2f}s exceeds limit {self.timeout_seconds:.2f}s."
            )
        if self.tokens_used > self.token_budget:
            raise AgentBudgetExceededError(
                f"Token budget exhausted: used {self.tokens_used} tokens exceeds budget {self.token_budget}."
            )
        if self.cost_accrued > self.cost_budget:
            raise AgentBudgetExceededError(
                f"Cost budget exhausted: accrued ${self.cost_accrued:.4f} exceeds limit ${self.cost_budget:.4f}."
            )

    def consume_tokens(self, prompt_tokens: int, completion_tokens: int, cost_per_1k: float = 0.001) -> None:
        """Accrue tokens and estimated monetary cost."""
        added = prompt_tokens + completion_tokens
        self.tokens_used += added
        self.cost_accrued += (added / 1000.0) * cost_per_1k
        self.check_limits()

    def spawn_child_context(self, sub_timeout: Optional[float] = None) -> AgentExecutionContext:
        """Derive a scoped child context for delegation with loop and depth prevention."""
        if self.depth >= self.max_depth:
            raise AgentDelegationError(
                f"Delegation depth limit reached ({self.depth}/{self.max_depth}). Recursive cycle prevented."
            )
        effective_timeout = min(self.remaining_seconds, sub_timeout or self.remaining_seconds)
        if effective_timeout <= 0.0:
            raise AgentTimeoutError("Cannot delegate: parent execution timeout has expired.")

        return AgentExecutionContext(
            correlation_id=self.correlation_id,
            workflow_id=self.workflow_id,
            user_id=self.user_id,
            user_role=self.user_role,
            tenant_id=self.tenant_id,
            token_budget=self.token_budget - self.tokens_used,
            cost_budget=self.cost_budget - self.cost_accrued,
            timeout_seconds=effective_timeout,
            depth=self.depth + 1,
            max_depth=self.max_depth,
            metadata=dict(self.metadata),
        )
