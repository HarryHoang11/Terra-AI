"""Granular Typed Exceptions for Multi-Agent Architecture (Phase 16)."""

from __future__ import annotations
from typing import Optional


class AgentException(Exception):
    """Base exception for all agent subsystem errors."""

    def __init__(self, message: str, agent_id: Optional[str] = None, domain: Optional[str] = None):
        super().__init__(message)
        self.message = message
        self.agent_id = agent_id or "unknown"
        self.domain = domain or "unknown"


class AgentStateError(AgentException):
    """Raised when an invalid lifecycle state transition is attempted."""
    pass


class AgentTimeoutError(AgentException):
    """Raised when an agent or workflow exceeds its allocated execution timeout."""
    pass


class AgentToolExecutionError(AgentException):
    """Raised when a registered tool fails or raises an unexpected exception during execution."""
    pass


class AgentDelegationError(AgentException):
    """Raised when task delegation fails, creates a cyclic loop, or exceeds maximum depth."""
    pass


class AgentBudgetExceededError(AgentException):
    """Raised when an agent or workflow exhausts its token, cost, or turn budget."""
    pass


class AgentSecurityError(AgentException):
    """Raised when an agent attempts unauthorized tool invocation, cross-tenant access, or PHI violation."""
    pass


class AgentConfigurationError(AgentException):
    """Raised when agent initialization parameters or capabilities are invalid."""
    pass


class AgentEvidenceValidationError(AgentException):
    """Raised when evidence references fail citation validation or do not exist in the ledger."""
    pass
