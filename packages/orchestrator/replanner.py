"""Adaptive Replanner for Compound AI Task Execution (Phase 11B).

Implements bounded, fail-closed adaptive replanning when a task step fails:
1. Retains all valid outputs and evidence from previously succeeded steps (zero re-execution).
2. Identifies the failed step and its transitive dependent subgraph.
3. Generates safe replacement steps strictly for the affected partition.
4. Purges stale, unverified, or corrupted outputs/evidence from the failed attempt.
5. Strict DAG re-validation: cycle prevention (Kahn's algorithm), dependency satisfaction.
6. Security invariants: strictly enforces tool allowlist and policy gate; loop prevention.
7. Provenance tracking: tags replacement steps with generation and source step links.
"""

from __future__ import annotations

import copy
import hashlib
import json
import logging
from typing import Any, Callable, Dict, List, Optional, Set, Tuple
import uuid

from packages.orchestrator.failure_classifier import FailureCategory, FailureClassification, RecoveryAction
from packages.orchestrator.planner import ALLOWLISTED_TOOLS, TaskPlanningError
from packages.orchestrator.tools import ToolRegistry
from packages.schemas.plan import PlanStatus, StepStatus, StepType, TaskPlan, TaskStep

logger = logging.getLogger(__name__)


class AdaptiveReplanner:
    """Bounded, fail-closed DAG replanner for recovering from correctable step failures."""

    def __init__(
        self,
        max_replans: int = 2,
        tool_registry: Optional[ToolRegistry] = None,
        custom_recovery_generator: Optional[Callable[[TaskStep, TaskPlan, Dict[str, Any]], Optional[List[TaskStep]]]] = None,
    ):
        self.max_replans = max(1, min(5, int(max_replans)))
        self.tool_registry = tool_registry
        self.custom_recovery_generator = custom_recovery_generator

    def can_replan(
        self,
        plan: TaskPlan,
        failed_step: TaskStep,
        classification: FailureClassification,
    ) -> bool:
        """Evaluate whether a plan and failed step are eligible for adaptive replanning."""
        # 1. Security / Audit violations NEVER permit replan
        if classification.is_security_violation:
            return False

        if not classification.replan_allowed:
            return False

        # 2. Replan budget check
        current_replan_count = plan.metadata.get("replan_count", 0)
        if current_replan_count >= self.max_replans:
            logger.info("Replan budget exhausted (%d/%d) for plan '%s'.", current_replan_count, self.max_replans, plan.plan_id)
            return False

        # 3. Plan must be in an active recoverable state
        if plan.status in (PlanStatus.CLARIFICATION_REQUIRED, PlanStatus.BLOCKED):
            return False

        return True

    def get_transitive_dependents(self, step_id: str, plan: TaskPlan) -> Set[str]:
        """Compute the set of all step IDs that transitively depend on the given step."""
        dependents: Set[str] = set()
        frontier = {step_id}
        while frontier:
            next_frontier = set()
            for step in plan.steps:
                if step.step_id not in dependents and step.step_id != step_id:
                    if any(dep in frontier for dep in step.depends_on):
                        dependents.add(step.step_id)
                        next_frontier.add(step.step_id)
            frontier = next_frontier
        return dependents

    def replan(
        self,
        plan: TaskPlan,
        failed_step: TaskStep,
        classification: FailureClassification,
        ephemeral_context: Dict[str, Any],
        collected_evidence: Dict[str, Any],
        tool_registry: Optional[ToolRegistry] = None,
    ) -> Tuple[bool, Optional[str]]:
        """Perform adaptive replanning in-place on the TaskPlan.
        
        Returns:
            (success: bool, error_message: Optional[str])
        """
        registry = tool_registry or self.tool_registry

        if not self.can_replan(plan, failed_step, classification):
            return False, "Plan is not eligible for adaptive replanning."

        replan_gen = plan.metadata.get("replan_count", 0) + 1
        affected_dep_ids = self.get_transitive_dependents(failed_step.step_id, plan)

        # 1. Invalidate stale outputs and evidence from the failed step
        if failed_step.step_id in ephemeral_context:
            del ephemeral_context[failed_step.step_id]

        if failed_step.provenance_evidence_ids:
            for eid in list(failed_step.provenance_evidence_ids):
                if eid in collected_evidence:
                    del collected_evidence[eid]
                if "collected_evidence" in plan.metadata and eid in plan.metadata["collected_evidence"]:
                    del plan.metadata["collected_evidence"][eid]

        # 2. Generate replacement step(s)
        replacement_steps: List[TaskStep] = []
        if self.custom_recovery_generator:
            custom_steps = self.custom_recovery_generator(failed_step, plan, ephemeral_context)
            if custom_steps:
                replacement_steps = custom_steps

        if not replacement_steps:
            replacement_steps = self._generate_default_replacements(
                failed_step=failed_step,
                plan=plan,
                classification=classification,
                ephemeral_context=ephemeral_context,
                replan_gen=replan_gen,
            )

        if not replacement_steps:
            return False, f"Could not determine safe alternative execution strategy for '{failed_step.step_id}'."

        # 3. Security Check: verify all replacement tools against security allowlist and registry
        for r_step in replacement_steps:
            if r_step.tool_name:
                if r_step.tool_name not in ALLOWLISTED_TOOLS:
                    raise TaskPlanningError(f"Replacement step '{r_step.step_id}' uses unapproved tool '{r_step.tool_name}'.")
                if registry and not registry.has_tool(r_step.tool_name):
                    raise TaskPlanningError(f"Replacement step '{r_step.step_id}' uses unregistered tool '{r_step.tool_name}'.")

        # 4. Loop Prevention: Detect if identical recovery plan was already attempted
        fingerprint = self._compute_step_fingerprint(replacement_steps)
        attempted = plan.metadata.setdefault("attempted_fingerprints", [])
        if fingerprint in attempted:
            return False, "Loop detected: equivalent recovery strategy already failed previously."
        attempted.append(fingerprint)

        # 5. Archive / Skip the failed step
        failed_step.status = StepStatus.SKIPPED
        failed_step.error_message = f"Superseded by replan generation {replan_gen}: {classification.reason}"

        # 6. Rewire dependencies: downstream steps that depended on failed_step now depend on the last replacement step
        last_replacement_id = replacement_steps[-1].step_id
        for step in plan.steps:
            if step.step_id in affected_dep_ids:
                new_deps = []
                for dep in step.depends_on:
                    if dep == failed_step.step_id:
                        new_deps.append(last_replacement_id)
                    else:
                        new_deps.append(dep)
                step.depends_on = new_deps
                # Reset downstream step status back to PENDING so it can be re-evaluated
                if step.status == StepStatus.BLOCKED:
                    step.status = StepStatus.PENDING
                    step.error_message = None

        # 7. Insert replacement steps into plan right after the failed step
        failed_idx = next(i for i, s in enumerate(plan.steps) if s.step_id == failed_step.step_id)
        for offset, r_step in enumerate(replacement_steps, start=1):
            plan.steps.insert(failed_idx + offset, r_step)

        # 8. Re-validate DAG Integrity (Kahn's cycle check, duplicate IDs, missing dependencies)
        try:
            plan.validate_dag_integrity()
        except ValueError as dag_err:
            return False, f"Re-planned DAG integrity violation: {dag_err}"

        # 9. Update plan metadata and provenance
        plan.metadata["replan_count"] = replan_gen
        plan.metadata.setdefault("replan_history", []).append({
            "generation": replan_gen,
            "failed_step_id": failed_step.step_id,
            "category": classification.category.value,
            "reason": classification.reason,
            "replacement_step_ids": [s.step_id for s in replacement_steps],
        })

        logger.info(
            "Plan '%s' successfully replanned (gen %d): step '%s' replaced with %s.",
            plan.plan_id,
            replan_gen,
            failed_step.step_id,
            [s.step_id for s in replacement_steps],
        )
        return True, None

    def _generate_default_replacements(
        self,
        failed_step: TaskStep,
        plan: TaskPlan,
        classification: FailureClassification,
        ephemeral_context: Dict[str, Any],
        replan_gen: int,
    ) -> List[TaskStep]:
        """Generate safe deterministic replacement steps tailored to failure category."""
        rep_id = f"{failed_step.step_id}_alt{replan_gen}"

        # Case A: Input Correctable - RAG retrieval missing lot but OCR extracted barcode/lot
        if classification.category == FailureCategory.INPUT_CORRECTABLE:
            if failed_step.tool_name not in ALLOWLISTED_TOOLS:
                return []
            alt_lot = None
            for k, v in ephemeral_context.items():
                if isinstance(v, dict) and "extracted_fields" in v:
                    ext = v["extracted_fields"]
                    if ext.get("lot_or_barcode"):
                        alt_lot = ext["lot_or_barcode"].get("normalized_value") or ext["lot_or_barcode"].get("raw_value")
                    elif ext.get("barcode"):
                        alt_lot = ext["barcode"].get("normalized_value") or ext["barcode"].get("raw_value")
                    if alt_lot:
                        break

            if alt_lot:
                new_input = dict(failed_step.tool_input)
                new_input["lot_or_barcode"] = alt_lot
                return [
                    TaskStep(
                        step_id=rep_id,
                        description=f"Thử lại truy xuất với định danh trích xuất từ OCR ({alt_lot}).",
                        step_type=failed_step.step_type,
                        tool_name=failed_step.tool_name,
                        tool_input=new_input,
                        depends_on=list(failed_step.depends_on),
                        timeout_seconds=failed_step.timeout_seconds,
                        max_retries=failed_step.max_retries,
                    )
                ]

        # Case B: Insufficient Evidence - Query expansion or fallback hybrid retrieval
        if classification.category == FailureCategory.INSUFFICIENT_EVIDENCE:
            if failed_step.tool_name == "rag_retrieval":
                query = ephemeral_context.get("user_query") or plan.goal
                if self.tool_registry and self.tool_registry.has_tool("hybrid_retrieval"):
                    return [
                        TaskStep(
                            step_id=rep_id,
                            description="Mở rộng truy xuất đa miền (hybrid_retrieval) để bổ sung bằng chứng.",
                            step_type=StepType.RETRIEVAL,
                            tool_name="hybrid_retrieval",
                            tool_input={"domains": ["product"], "query": query, "top_k": 8},
                            depends_on=list(failed_step.depends_on),
                            timeout_seconds=failed_step.timeout_seconds,
                            max_retries=failed_step.max_retries,
                        )
                    ]
                return [
                    TaskStep(
                        step_id=rep_id,
                        description="Truy vấn mở rộng để bổ sung bằng chứng liên quan.",
                        step_type=StepType.RETRIEVAL,
                        tool_name="rag_retrieval",
                        tool_input={"query_text": query, "top_k": 5},
                        depends_on=list(failed_step.depends_on),
                        timeout_seconds=failed_step.timeout_seconds,
                        max_retries=failed_step.max_retries,
                    )
                ]

        # Case C: Invalid Model Output - Bounded retry with stricter deterministic fallback flag
        if classification.category == FailureCategory.INVALID_MODEL_OUTPUT:
            new_input = dict(failed_step.tool_input or {})
            new_input["strict_compact_json"] = True
            return [
                TaskStep(
                    step_id=rep_id,
                    description="Tạo lại đầu ra có cấu trúc với chế độ kiểm soát định dạng nghiêm ngặt.",
                    step_type=failed_step.step_type,
                    tool_name=failed_step.tool_name,
                    tool_input=new_input,
                    depends_on=list(failed_step.depends_on),
                    allow_parallel=False,
                    timeout_seconds=failed_step.timeout_seconds,
                    max_retries=0,
                )
            ]

        return []

    def _compute_step_fingerprint(self, steps: List[TaskStep]) -> str:
        """Compute a deterministic hash of replacement steps to detect infinite replan cycles."""
        tokens = []
        for s in steps:
            # Sort tool_input keys for deterministic JSON encoding
            inp_str = json.dumps(s.tool_input, sort_keys=True)
            tokens.append(f"{s.tool_name}:{inp_str}")
        raw = "|".join(tokens)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
