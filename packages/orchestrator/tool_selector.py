"""Intelligent Permission-Aware Tool Selector for Terra AI (Phase 19.11.4).

Evaluates candidate tools by combining:
1. Capability and objective relevance matching.
2. Input schema completeness against currently available inputs.
3. Live availability checking (`BaseTool.check_availability()`).
4. Role/permission authorization and mandatory non-bypassable `PolicyGateEngine`.
5. Risk tier and execution cost ranking.
6. Prior execution history (deprioritizing previously failed identical calls).
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional, Set, Tuple

from packages.orchestrator.tools import BaseTool, ToolRegistry, ToolResult
from packages.schemas.reasoning import (
    RiskTier,
    SubtaskSpec,
    ToolMetadata,
    ToolSelectionDecision,
)
from services.verifier.policy_gate import PolicyGateEngine

logger = logging.getLogger(__name__)

_RISK_ORDER: Dict[RiskTier, int] = {
    RiskTier.LOW: 0,
    RiskTier.ELEVATED: 1,
    RiskTier.HIGH: 2,
    RiskTier.CRITICAL: 3,
}

_COST_PENALTY: Dict[str, float] = {
    "low": 0.0,
    "medium": 0.5,
    "high": 1.5,
}

DEFAULT_ROLE_PERMISSIONS: Dict[str, Set[str]] = {
    "guest": {"read", "policy:verify"},
    "user": {
        "read",
        "evidence:read",
        "evidence:correlate",
        "vision:ocr",
        "policy:verify",
        "exposure:compute",
        "risk:compute",
    },
    "analyst": {
        "read",
        "evidence:read",
        "evidence:correlate",
        "vision:ocr",
        "policy:verify",
        "exposure:compute",
        "risk:compute",
    },
    "auditor": {
        "read",
        "evidence:read",
        "evidence:correlate",
        "vision:ocr",
        "policy:verify",
        "exposure:compute",
        "risk:compute",
        "network:egress",
    },
    "admin": {
        "read",
        "evidence:read",
        "evidence:correlate",
        "vision:ocr",
        "policy:verify",
        "exposure:compute",
        "risk:compute",
        "network:egress",
    },
}


def resolve_caller_permissions(
    user_roles: Optional[List[str]] = None,
    explicit_permissions: Optional[Set[str]] = None,
) -> Set[str]:
    """Resolve effective permission tokens from user roles and explicit grants."""
    if explicit_permissions is not None:
        return set(explicit_permissions)
    perms: Set[str] = set(DEFAULT_ROLE_PERMISSIONS["user"])
    if not user_roles:
        return perms
    for role in user_roles:
        clean = str(role or "").strip().lower()
        if clean in DEFAULT_ROLE_PERMISSIONS:
            perms.update(DEFAULT_ROLE_PERMISSIONS[clean])
        elif clean.startswith("perm:"):
            perms.add(clean[5:])
    return perms


class IntelligentToolSelector:
    """Centralized selector matching subtasks to authorized, available, cost-efficient tools."""

    def __init__(
        self,
        tool_registry: ToolRegistry,
        policy_gate: Optional[PolicyGateEngine] = None,
        allowlisted_tools: Optional[Set[str]] = None,
    ):
        self.tool_registry = tool_registry
        self.policy_gate = policy_gate or PolicyGateEngine()
        self.allowlisted_tools = allowlisted_tools

    def select_for_subtask(
        self,
        subtask: SubtaskSpec,
        objective: str,
        available_inputs: Dict[str, Any],
        user_roles: Optional[List[str]] = None,
        caller_permissions: Optional[Set[str]] = None,
        domain: Optional[str] = None,
        max_risk_tier: RiskTier = RiskTier.HIGH,
        previous_results: Optional[List[Dict[str, Any]]] = None,
    ) -> ToolSelectionDecision:
        """Select the highest-scoring permitted, available tool for a subtask."""
        perms = resolve_caller_permissions(user_roles=user_roles, explicit_permissions=caller_permissions)
        candidates = list(subtask.candidate_tools or [])
        if not candidates:
            candidates = self.tool_registry.list_tools()

        prev_failed_tools = {
            str(r.get("tool_name"))
            for r in (previous_results or [])
            if isinstance(r, dict) and r.get("success") is False and r.get("tool_name")
        }

        rejected: Dict[str, str] = {}
        scored: List[Tuple[float, ToolMetadata, str]] = []

        objective_tokens = set(
            (objective + " " + subtask.title + " " + subtask.description).lower().split()
        )

        for t_name in candidates:
            if not self.tool_registry.has_tool(t_name):
                rejected[t_name] = "Tool is not registered in ToolRegistry."
                continue

            tool = self.tool_registry.get(t_name)
            if tool is None:
                rejected[t_name] = "Tool instance unavailable."
                continue

            meta = tool.get_metadata()

            # 1. Availability check
            if not meta.available:
                rejected[t_name] = f"Unavailable: {meta.availability_reason or 'offline'}"
                continue

            # 2. Risk ceiling check
            if _RISK_ORDER[meta.risk_classification] > _RISK_ORDER[max_risk_tier]:
                rejected[t_name] = (
                    f"Risk classification '{meta.risk_classification.value}' exceeds maximum '{max_risk_tier.value}'."
                )
                continue

            # 3. Caller permission check
            missing_perms = [p for p in meta.required_permissions if p not in perms]
            if missing_perms:
                rejected[t_name] = f"Missing required permissions: {missing_perms}"
                continue

            # 4. Mandatory PolicyGate pre-check (non-bypassable)
            policy_ctx: Dict[str, Any] = {}
            if domain:
                policy_ctx["domain"] = domain
            policy_check = self.policy_gate.check_action_policy(
                tool_name=t_name,
                tool_input=dict(subtask.tool_input or {}),
                context=policy_ctx,
                tool_registry=self.tool_registry,
                allowlisted_tools=self.allowlisted_tools,
            )
            if not policy_check.allowed:
                rejected[t_name] = f"PolicyGate denied: {policy_check.reason}"
                continue

            # 5. Schema required fields readiness check
            schema_props = (meta.input_schema or {}).get("properties") or {}
            schema_req = (meta.input_schema or {}).get("required") or []
            merged_inputs = {**available_inputs, **(subtask.tool_input or {})}
            missing_req = [
                req_k
                for req_k in schema_req
                if req_k not in merged_inputs or merged_inputs[req_k] in (None, "", [])
            ]
            if missing_req:
                rejected[t_name] = f"Missing required schema inputs: {missing_req}"
                continue

            # 6. Compute preference score
            score = 10.0
            if t_name in subtask.candidate_tools:
                idx = subtask.candidate_tools.index(t_name)
                score += max(1.0, 5.0 - idx)

            # Capability / keyword affinity
            cap_hits = 0
            for cap in meta.capabilities:
                cap_parts = set(cap.lower().replace("_", " ").split())
                if cap_parts & objective_tokens:
                    cap_hits += 1
            score += cap_hits * 2.0

            # Input affinity (e.g., optional inputs matching tool schema properties)
            prop_hits = sum(
                1
                for pk in schema_props
                if pk in merged_inputs and merged_inputs[pk] not in (None, "", [])
            )
            score += min(3.0, prop_hits * 1.0)

            # Cost and risk penalties
            score -= _COST_PENALTY.get(meta.cost_tier, 0.5)
            score -= _RISK_ORDER[meta.risk_classification] * 0.75

            # History penalty if tool already failed earlier on this workflow
            if t_name in prev_failed_tools:
                score -= 4.0

            reason = (
                f"Authorized by PolicyGate; caps={meta.capabilities}; "
                f"cost={meta.cost_tier}; risk={meta.risk_classification.value}"
            )
            scored.append((max(0.0, round(score, 2)), meta, reason))

        if not scored:
            return ToolSelectionDecision(
                subtask_id=subtask.subtask_id,
                selected_tool=None,
                reason="No registered tool passed availability, permission, input, and PolicyGate checks.",
                score=0.0,
                permission_checked=True,
                policy_allowed=False,
                fallback_tool=None,
                rejected_candidates=rejected,
            )

        scored.sort(key=lambda item: (-item[0], item[1].tool_name))
        best_score, best_meta, best_reason = scored[0]
        fallback_name = scored[1][1].tool_name if len(scored) > 1 else None

        return ToolSelectionDecision(
            subtask_id=subtask.subtask_id,
            selected_tool=best_meta.tool_name,
            reason=best_reason,
            score=best_score,
            permission_checked=True,
            policy_allowed=True,
            fallback_tool=fallback_name,
            rejected_candidates=rejected,
        )

    def authorize_and_execute(
        self,
        tool_name: str,
        tool_input: Dict[str, Any],
        user_roles: Optional[List[str]] = None,
        caller_permissions: Optional[Set[str]] = None,
        context: Optional[Dict[str, Any]] = None,
    ) -> ToolResult:
        """Execute a selected tool only after permission, availability, PolicyGate, and output checks."""
        if not self.tool_registry.has_tool(tool_name):
            return ToolResult(
                tool_name=tool_name,
                success=False,
                error=f"Invalid tool '{tool_name}': not in ToolRegistry.",
            )

        tool: Optional[BaseTool] = self.tool_registry.get(tool_name)
        if tool is None:
            return ToolResult(tool_name=tool_name, success=False, error=f"Tool '{tool_name}' missing.")

        avail, reason = tool.check_availability()
        if not avail:
            return ToolResult(
                tool_name=tool_name,
                success=False,
                error=f"Tool '{tool_name}' unavailable: {reason}",
                is_transient_error=True,
            )

        perms = resolve_caller_permissions(user_roles=user_roles, explicit_permissions=caller_permissions)
        missing_perms = [p for p in tool.required_permissions if p not in perms]
        if missing_perms:
            return ToolResult(
                tool_name=tool_name,
                success=False,
                error=f"Permission denied for '{tool_name}': missing {missing_perms}",
            )

        policy_check = self.policy_gate.check_action_policy(
            tool_name=tool_name,
            tool_input=tool_input,
            context=context,
            tool_registry=self.tool_registry,
            allowlisted_tools=self.allowlisted_tools,
        )
        if not policy_check.allowed:
            return ToolResult(
                tool_name=tool_name,
                success=False,
                error=f"PolicyGate denied tool '{tool_name}': {policy_check.reason}",
            )

        res = self.tool_registry.execute(tool_name, tool_input, context=context)
        if res.success:
            out_ok, out_err = tool.validate_output(res.data)
            if not out_ok:
                return ToolResult(
                    tool_name=tool_name,
                    success=False,
                    error=out_err or f"Tool '{tool_name}' returned invalid output structure.",
                    latency_ms=res.latency_ms,
                )
        return res
