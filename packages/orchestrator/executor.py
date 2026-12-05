"""Controlled Task Execution Engine with DAG State Machine (Phase 6).

Implements:
1. Finite state machine transitions for steps and plans:
   PENDING -> READY -> RUNNING -> SUCCEEDED | FAILED | BLOCKED | CANCELLED
2. Dependency gating: Step N only runs if all dependencies are SUCCEEDED.
3. Resilient retry logic distinguishing transient vs permanent errors.
4. Per-step and global execution timeouts.
5. Ephemeral context flow passing outputs between pipeline stages.
6. Cryptographically audited step observations via PrivacyAuditLogger.
"""

from __future__ import annotations

import concurrent.futures
import copy
import json
import logging
import threading
import time
from typing import Any, Callable, Dict, List, Optional
import uuid

from packages.audit.privacy_logger import PrivacyAuditLogger
from packages.audit.storage_backend import AuditPersistenceError, AuditChainIntegrityError
from packages.orchestrator.failure_classifier import (
    FailureCategory,
    FailureClassification,
    FailureClassifier,
    RecoveryAction,
)
from packages.orchestrator.language_controller import LanguageController
from packages.orchestrator.replanner import AdaptiveReplanner
from packages.orchestrator.tools import ToolRegistry, ToolResult, create_default_tool_registry
from packages.providers.ollama import IntermediateResultCache
from packages.schemas.answer import ClaimType, GroundedAnswer, GroundedCitation, MatchStatus, SynthesizedClaim
from packages.schemas.evidence import EvidenceRecord
from packages.schemas.plan import PlanStatus, StepStatus, StepType, TaskPlan, TaskStep
from packages.schemas.verification import VerifierDecision
from services.verifier.policy_gate import PolicyGateEngine

logger = logging.getLogger(__name__)


class ExecutionCancelledError(Exception):
    """Raised when plan execution is aborted or cancelled."""
    pass


class StepExecutionError(Exception):
    """Raised when an unrecoverable step failure occurs."""
    pass


class TaskExecutionEngine:
    """Production runtime orchestrating DAG task plans with fail-closed bounds."""

    def __init__(
        self,
        tool_registry: Optional[ToolRegistry] = None,
        audit_logger: Optional[PrivacyAuditLogger] = None,
        policy_gate: Optional[PolicyGateEngine] = None,
        evidence_repository: Optional[Any] = None,
        synthesis_handler: Optional[Callable[[Dict[str, Any], List[EvidenceRecord]], GroundedAnswer]] = None,
        llm_provider: Optional[Any] = None,
        max_workers: int = 4,
        enable_adaptive_replan: bool = True,
        max_replans: int = 2,
        failure_classifier: Optional[FailureClassifier] = None,
        replanner: Optional[AdaptiveReplanner] = None,
    ):
        self.tool_registry = tool_registry or create_default_tool_registry()
        self.audit_logger = audit_logger or PrivacyAuditLogger()
        self.policy_gate = policy_gate or PolicyGateEngine()
        self.evidence_repository = evidence_repository
        self.llm_provider = llm_provider
        self.max_workers = max(1, min(16, int(max_workers)))
        self.enable_adaptive_replan = enable_adaptive_replan
        self.max_replans = max_replans
        self.failure_classifier = failure_classifier or FailureClassifier()
        self.replanner = replanner or AdaptiveReplanner(max_replans=self.max_replans, tool_registry=self.tool_registry)
        self.language_controller = LanguageController()
        self._plan_lock = threading.Lock()
        self._repo_lock = threading.Lock()
        if synthesis_handler is not None:
            self.synthesis_handler = synthesis_handler
        elif llm_provider is not None:
            self.synthesis_handler = self._llm_synthesis_handler
        else:
            self.synthesis_handler = self._default_synthesis_handler

    def execute_plan(
        self,
        plan: TaskPlan,
        initial_context: Optional[Dict[str, Any]] = None,
    ) -> TaskPlan:
        """Execute a TaskPlan to completion, updating step and plan statuses in-place.
        
        Guarantees:
        - Steps run only when all dependencies have status SUCCEEDED.
        - Failures in prerequisite steps cascade to mark dependents as BLOCKED.
        - Transient errors retried up to step.max_retries.
        - All step outcomes cryptographically logged in PrivacyAuditLogger.
        - Execution strictly halts fail-closed if unrecoverable error occurs.
        """
        start_time = time.perf_counter()
        ephemeral_context: Dict[str, Any] = dict(initial_context or {})
        collected_evidence: Dict[str, EvidenceRecord] = {}
        inplan_tool_cache = IntermediateResultCache(max_entries=64, ttl_seconds=600.0)
        plan.metadata.setdefault("cache_hits", 0)

        # Log plan start safely
        self._safe_audit_log(
            event_type="TASK_PLAN_STARTED",
            payload={
                "plan_id": plan.plan_id,
                "goal": plan.goal,
                "total_steps": len(plan.steps),
                "status": plan.status.value,
            },
            plan=plan,
        )

        # Check for pre-existing non-executable state
        if plan.status in (PlanStatus.CLARIFICATION_REQUIRED, PlanStatus.BLOCKED):
            self._safe_audit_log(
                event_type="TASK_PLAN_HALTED",
                payload={"plan_id": plan.plan_id, "status": plan.status.value},
                plan=plan,
            )
            return plan

        plan.status = PlanStatus.RUNNING

        # Loop until no more steps are ready or plan is stopped
        aborted = False
        plan_abort_event = threading.Event()
        thread_pool = concurrent.futures.ThreadPoolExecutor(max_workers=self.max_workers)
        try:
            while plan.status == PlanStatus.RUNNING:
                elapsed_global = time.perf_counter() - start_time
                if elapsed_global > plan.max_duration_seconds:
                    plan_abort_event.set()
                    plan.status = PlanStatus.FAILED
                    plan.error_message = (
                        f"Plan timed out after {elapsed_global:.2f}s "
                        f"(maximum allowed: {plan.max_duration_seconds}s)."
                    )
                    self._block_remaining_steps(plan)
                    aborted = True
                    break

                ready_steps = plan.get_ready_steps()
                if ready_steps and self.llm_provider is not None:
                    # Respect Ollama max_concurrency=1: run at most ONE LLM synthesis step at a time,
                    # while keeping all non-LLM retrieval/tool steps free to execute in parallel.
                    llm_ready = [s for s in ready_steps if s.step_type == StepType.SYNTHESIS and not s.tool_name]
                    non_llm_ready = [s for s in ready_steps if not (s.step_type == StepType.SYNTHESIS and not s.tool_name)]
                    if non_llm_ready:
                        ready_steps = non_llm_ready
                    elif len(llm_ready) > 1:
                        ready_steps = [llm_ready[0]]
                if not ready_steps:
                    # No more ready steps. Check if all completed or if some are stuck
                    pending_steps = [s for s in plan.steps if s.status == StepStatus.PENDING]
                    if pending_steps:
                        # Some steps are pending but prerequisites not satisfied -> Block them
                        for s in pending_steps:
                            s.status = StepStatus.BLOCKED
                            s.error_message = "Prerequisite dependency failed or was blocked."
                        plan.status = PlanStatus.FAILED
                        plan.error_message = "Plan halted: remaining steps blocked due to upstream failures."
                    else:
                        # All steps reached a terminal state
                        failed_steps = [s for s in plan.steps if s.status in (StepStatus.FAILED, StepStatus.BLOCKED)]
                        if failed_steps:
                            plan.status = PlanStatus.FAILED
                            plan.error_message = f"{len(failed_steps)} step(s) failed or were blocked."
                        else:
                            plan.status = PlanStatus.COMPLETED
                    break

                # Calculate timeout for this batch based on step execution bounds
                batch_timeout = max(getattr(s, "timeout_seconds", 10.0) for s in ready_steps)

                # Deepcopy ephemeral_context and collected_evidence for worker isolation
                try:
                    context_snapshot = copy.deepcopy(ephemeral_context)
                except Exception:
                    context_snapshot = dict(ephemeral_context)

                try:
                    evidence_snapshot = copy.deepcopy(collected_evidence)
                except Exception:
                    evidence_snapshot = dict(collected_evidence)

                def _run_worker(step_to_run: TaskStep) -> tuple[bool, Dict[str, Any], Dict[str, EvidenceRecord]]:
                    try:
                        w_ctx = copy.deepcopy(context_snapshot)
                    except Exception:
                        w_ctx = dict(context_snapshot)
                    try:
                        w_ev = copy.deepcopy(evidence_snapshot)
                    except Exception:
                        w_ev = dict(evidence_snapshot)

                    res = self._execute_single_step(
                        step=step_to_run,
                        plan=plan,
                        ephemeral_context=w_ctx,
                        collected_evidence=w_ev,
                        abort_event=plan_abort_event,
                        tool_cache=inplan_tool_cache,
                    )
                    return res, w_ctx, w_ev

                step_futures: Dict[str, concurrent.futures.Future[tuple[bool, Dict[str, Any], Dict[str, EvidenceRecord]]]] = {
                    s.step_id: thread_pool.submit(_run_worker, s)
                    for s in ready_steps
                }

                t_batch_start = time.perf_counter()
                pending_futures = set(step_futures.values())
                done_futures = set()

                while pending_futures:
                    elapsed_batch = time.perf_counter() - t_batch_start
                    time_left = max(0.001, batch_timeout - elapsed_batch)
                    done_batch, pending_futures = concurrent.futures.wait(
                        pending_futures,
                        timeout=time_left,
                        return_when=concurrent.futures.FIRST_COMPLETED,
                    )

                    if not done_batch and pending_futures:
                        # Timeout occurred during batch execution
                        plan_abort_event.set()
                        elapsed_now = time.perf_counter() - start_time
                        plan.status = PlanStatus.FAILED
                        plan.error_message = (
                            f"Plan timed out after {elapsed_now:.2f}s "
                            f"(maximum allowed: {plan.max_duration_seconds}s)."
                        )
                        for sid, f in step_futures.items():
                            if f in pending_futures:
                                f.cancel()
                                st = next((s for s in ready_steps if s.step_id == sid), None)
                                if st and st.status in (StepStatus.PENDING, StepStatus.READY, StepStatus.RUNNING):
                                    st.status = StepStatus.BLOCKED
                                    st.error_message = "Cancelled due to step timeout."
                        self._block_remaining_steps(plan)
                        aborted = True
                        break

                    done_futures.update(done_batch)

                    # Immediate fail-closed check as each future completes
                    for f in done_batch:
                        exc = f.exception()
                        if exc and isinstance(exc, (AuditPersistenceError, AuditChainIntegrityError)):
                            plan_abort_event.set()
                            aborted = True
                            plan.status = PlanStatus.FAILED
                            plan.error_message = f"Critical audit failure: {exc}"
                            self._block_remaining_steps(plan)
                            raise exc

                if aborted:
                    break

                # Deterministic evidence and context collection from all completed steps
                for step in ready_steps:
                    fut = step_futures.get(step.step_id)
                    w_ctx: Dict[str, Any] = {}
                    w_ev: Dict[str, EvidenceRecord] = {}
                    step_success = False

                    if fut and fut in done_futures and not fut.cancelled():
                        exc = fut.exception()
                        if exc:
                            step.status = StepStatus.FAILED
                            step.error_message = f"Worker thread exception: {exc}"
                        else:
                            step_success, w_ctx, w_ev = fut.result()

                    for eid, ev in w_ev.items():
                        if eid not in collected_evidence:
                            collected_evidence[eid] = ev

                    if "candidate_answer" in w_ctx and "candidate_answer" not in ephemeral_context:
                        ephemeral_context["candidate_answer"] = w_ctx["candidate_answer"]

                    if step.status == StepStatus.SUCCEEDED:
                        ephemeral_context[step.step_id] = step.output

                # Check if cumulative plan duration exceeded max_duration_seconds
                elapsed_now = time.perf_counter() - start_time
                if elapsed_now > plan.max_duration_seconds:
                    plan_abort_event.set()
                    plan.status = PlanStatus.FAILED
                    plan.error_message = (
                        f"Plan timed out after {elapsed_now:.2f}s "
                        f"(maximum allowed: {plan.max_duration_seconds}s)."
                    )
                    self._block_remaining_steps(plan)
                    aborted = True
                    break

                # Check failures and apply cascade blocking or adaptive replan in deterministic ready_steps order
                has_failure = False
                for step in ready_steps:
                    if step.status != StepStatus.SUCCEEDED:
                        # 1. Classify failure mode
                        tool_inst = self.tool_registry.get(step.tool_name) if step.tool_name else None
                        classification = self.failure_classifier.classify(
                            step=step,
                            plan=plan,
                            error_message=step.error_message,
                            ephemeral_context=ephemeral_context,
                            tool_instance=tool_inst,
                        )

                        # 2. Check if adaptive replanning is permitted and possible
                        if (
                            self.enable_adaptive_replan
                            and classification.action == RecoveryAction.REPLAN
                            and self.replanner.can_replan(plan, step, classification)
                        ):
                            self._safe_audit_log(
                                event_type="TASK_PLAN_REPLAN_TRIGGERED",
                                payload={
                                    "plan_id": plan.plan_id,
                                    "failed_step_id": step.step_id,
                                    "category": classification.category.value,
                                    "reason": classification.reason,
                                    "replan_count": plan.metadata.get("replan_count", 0) + 1,
                                },
                                plan=plan,
                                step=step,
                            )
                            try:
                                replan_ok, replan_err = self.replanner.replan(
                                    plan=plan,
                                    failed_step=step,
                                    classification=classification,
                                    ephemeral_context=ephemeral_context,
                                    collected_evidence=collected_evidence,
                                    tool_registry=self.tool_registry,
                                )
                            except Exception as replan_exc:
                                replan_ok, replan_err = False, str(replan_exc)
                            if replan_ok:
                                self._safe_audit_log(
                                    event_type="TASK_PLAN_REPLANNED",
                                    payload={
                                        "plan_id": plan.plan_id,
                                        "failed_step_id": step.step_id,
                                        "replan_count": plan.metadata.get("replan_count", 0),
                                    },
                                    plan=plan,
                                    step=step,
                                )
                                # Replan succeeded: do not fail plan, continue while loop to run replacement steps!
                                continue
                            else:
                                logger.warning("Adaptive replan failed for step '%s': %s", step.step_id, replan_err)

                        # 3. If replanning is not permitted or failed, halt fail-closed
                        self._cascade_failure(step.step_id, plan)
                        plan.status = PlanStatus.FAILED
                        plan.error_message = f"Execution stopped: Step '{step.step_id}' failed: {step.error_message}"
                        has_failure = True
                        break

                if has_failure:
                    plan_abort_event.set()
                    break
        finally:
            if aborted:
                try:
                    thread_pool.shutdown(wait=False, cancel_futures=True)
                except Exception as clean_err:
                    logger.error("Error during thread pool shutdown on abort: %s", clean_err)
            else:
                try:
                    thread_pool.shutdown(wait=True, cancel_futures=True)
                except Exception as clean_err:
                    logger.error("Error during thread pool shutdown: %s", clean_err)

        # Store collected evidence and cache telemetry in metadata
        plan.metadata["collected_evidence"] = {
            eid: ev.model_dump(mode="json") for eid, ev in collected_evidence.items()
        }
        plan.metadata["cache_hits"] = inplan_tool_cache.hits

        # Final outcome audit logging safely
        self._safe_audit_log(
            event_type="TASK_PLAN_FINISHED",
            payload={
                "plan_id": plan.plan_id,
                "status": plan.status.value,
                "final_error": plan.error_message,
                "total_duration_ms": (time.perf_counter() - start_time) * 1000,
            },
            plan=plan,
        )

        return plan

    def _safe_audit_log(
        self,
        event_type: str,
        payload: Dict[str, Any],
        plan: TaskPlan,
        step: Optional[TaskStep] = None,
    ) -> None:
        """Helper to invoke audit logger safely without disrupting task execution on audit crash."""
        if not self.audit_logger:
            return
        try:
            self.audit_logger.log_event(event_type=event_type, payload=payload)
        except (AuditPersistenceError, AuditChainIntegrityError):
            # Critical audit storage and cryptographic integrity failures MUST halt fail-closed
            raise
        except Exception as audit_err:
            logger.error("Audit logging failed for event '%s': %s", event_type, audit_err)
            step_id = step.step_id if step else None
            with self._plan_lock:
                plan.metadata.setdefault("audit_errors", []).append({
                    "step_id": step_id,
                    "event_type": event_type,
                    "error": str(audit_err),
                })

    def _execute_single_step(
        self,
        step: TaskStep,
        plan: TaskPlan,
        ephemeral_context: Dict[str, Any],
        collected_evidence: Dict[str, EvidenceRecord],
        abort_event: Optional[threading.Event] = None,
        tool_cache: Optional[IntermediateResultCache] = None,
    ) -> bool:
        """Execute a single step with timeout, retry loop, and status updates."""
        if abort_event and abort_event.is_set():
            return False

        step.status = StepStatus.RUNNING
        step_t0 = time.perf_counter()

        self._safe_audit_log(
            event_type="TASK_STEP_RUNNING",
            payload={"plan_id": plan.plan_id, "step_id": step.step_id, "step_type": step.step_type.value},
            plan=plan,
            step=step,
        )

        while step.retry_count <= step.max_retries:
            if abort_event and abort_event.is_set():
                return False
            try:
                # Dispatch based on step_type or tool_name
                success, output_data, new_evidence, err, is_transient = self._dispatch_step(
                    step=step,
                    ephemeral_context=ephemeral_context,
                    collected_evidence=collected_evidence,
                    plan=plan,
                    tool_cache=tool_cache,
                )

                if abort_event and abort_event.is_set():
                    logger.warning("Step '%s' finished after abort signal; suppressing side effects.", step.step_id)
                    return False

                # Track evidence
                for ev in new_evidence:
                    if abort_event and abort_event.is_set():
                        break
                    collected_evidence[ev.evidence_id] = ev
                    if ev.evidence_id not in step.provenance_evidence_ids:
                        step.provenance_evidence_ids.append(ev.evidence_id)
                    if self.evidence_repository and hasattr(self.evidence_repository, "save"):
                        try:
                            with self._repo_lock:
                                self.evidence_repository.save(ev)
                        except Exception as save_err:
                            logger.warning("Failed to persist evidence record '%s': %s", ev.evidence_id, save_err)
                            with self._plan_lock:
                                plan.metadata.setdefault("persistence_errors", []).append({
                                    "step_id": step.step_id,
                                    "evidence_id": ev.evidence_id,
                                    "error": str(save_err),
                                })
                            self._safe_audit_log(
                                event_type="EVIDENCE_PERSISTENCE_FAILED",
                                payload={"evidence_id": ev.evidence_id, "error": str(save_err)},
                                plan=plan,
                                step=step,
                            )

                if abort_event and abort_event.is_set():
                    return False

                if success:
                    step.status = StepStatus.SUCCEEDED
                    step.output = output_data
                    step.latency_ms = (time.perf_counter() - step_t0) * 1000
                    ephemeral_context[step.step_id] = output_data

                    self._safe_audit_log(
                        event_type="TASK_STEP_SUCCEEDED",
                        payload={
                            "plan_id": plan.plan_id,
                            "step_id": step.step_id,
                            "latency_ms": step.latency_ms,
                            "evidence_count": len(new_evidence),
                        },
                        plan=plan,
                        step=step,
                    )
                    return True
                else:
                    if abort_event and abort_event.is_set():
                        return False
                    tool = self.tool_registry.get(step.tool_name) if step.tool_name else None
                    is_idempotent = getattr(tool, "is_idempotent", True) if tool else True
                    # Check if retryable (must be transient, within max_retries, and operation must be idempotent)
                    if is_transient and is_idempotent and step.retry_count < step.max_retries:
                        step.retry_count += 1
                        self._safe_audit_log(
                            event_type="TASK_STEP_RETRY",
                            payload={
                                "plan_id": plan.plan_id,
                                "step_id": step.step_id,
                                "retry_count": step.retry_count,
                                "transient_error": err,
                            },
                            plan=plan,
                            step=step,
                        )
                        time.sleep(0.05 * step.retry_count)  # Small backoff
                        continue
                    else:
                        step.status = StepStatus.FAILED
                        step.error_message = err or "Step execution failed."
                        step.latency_ms = (time.perf_counter() - step_t0) * 1000

                        self._safe_audit_log(
                            event_type="TASK_STEP_FAILED",
                            payload={
                                "plan_id": plan.plan_id,
                                "step_id": step.step_id,
                                "error": step.error_message,
                                "retry_count": step.retry_count,
                            },
                            plan=plan,
                            step=step,
                        )
                        return False

            except (AuditPersistenceError, AuditChainIntegrityError):
                raise
            except Exception as unhandled_err:
                if abort_event and abort_event.is_set():
                    return False
                step.status = StepStatus.FAILED
                step.error_message = f"Unhandled error: {unhandled_err}"
                step.latency_ms = (time.perf_counter() - step_t0) * 1000
                self._safe_audit_log(
                    event_type="TASK_STEP_FAILED",
                    payload={"plan_id": plan.plan_id, "step_id": step.step_id, "error": str(unhandled_err)},
                    plan=plan,
                    step=step,
                )
                return False

        return False

    def _dispatch_step(
        self,
        step: TaskStep,
        ephemeral_context: Dict[str, Any],
        collected_evidence: Dict[str, EvidenceRecord],
        plan: Optional[TaskPlan] = None,
        tool_cache: Optional[IntermediateResultCache] = None,
    ) -> tuple[bool, Dict[str, Any], List[EvidenceRecord], Optional[str], bool]:
        """Dispatch step to tool execution or internal handlers."""
        # 1. Synthesis Step Handler
        if step.step_type == StepType.SYNTHESIS and not step.tool_name:
            evidence_list = list(collected_evidence.values())
            candidate_answer = self.synthesis_handler(step.tool_input, evidence_list)
            ephemeral_context["candidate_answer"] = candidate_answer
            return True, {"synthesized_answer": candidate_answer.model_dump()}, [], None, False

        # 1b. Built-in Evidence Verification Step Handler (Phase 19.11.6)
        if step.step_type == StepType.VERIFICATION and not step.tool_name:
            from packages.orchestrator.evidence_verifier import EvidenceVerificationEngine

            ev_list = list(collected_evidence.values())
            ver_engine = EvidenceVerificationEngine()
            ver_rep = ver_engine.verify(
                query=str(step.tool_input.get("query") or ephemeral_context.get("user_query") or ""),
                answer_text="",
                records=ev_list,
                require_evidence=bool(step.tool_input.get("require_evidence", bool(ev_list))),
            )
            ephemeral_context["evidence_verification"] = ver_rep.model_dump()
            return True, ver_rep.model_dump(), [], None, False

        # 2. Tool-based Execution
        if step.tool_name:
            tool_input = dict(step.tool_input)

            # Auto-populate tool inputs from earlier step outputs if empty
            if step.tool_name == "rag_retrieval" and not tool_input.get("lot_or_barcode"):
                # Check if prior OCR step extracted a lot/barcode
                for prev_sid in step.depends_on:
                    prev_out = ephemeral_context.get(prev_sid, {})
                    ext_fields = prev_out.get("extracted_fields", {})
                    extracted_lot = None
                    if ext_fields.get("lot_or_barcode"):
                        extracted_lot = ext_fields["lot_or_barcode"].get("normalized_value") or ext_fields["lot_or_barcode"].get("raw_value")
                    elif ext_fields.get("barcode"):
                        extracted_lot = ext_fields["barcode"].get("normalized_value") or ext_fields["barcode"].get("raw_value")
                    if extracted_lot:
                        tool_input["lot_or_barcode"] = extracted_lot
                        break

            elif step.tool_name == "policy_check":
                # Supply candidate answer and evidence from context if not in tool_input
                if "candidate_answer" not in tool_input and "candidate_answer" in ephemeral_context:
                    candidate = ephemeral_context["candidate_answer"]
                    tool_input["candidate_answer"] = candidate if isinstance(candidate, GroundedAnswer) else GroundedAnswer.model_validate(candidate)
                if "evidence_records" not in tool_input:
                    tool_input["evidence_records"] = list(collected_evidence.values())

            elif step.tool_name == "cross_domain_reasoning":
                # Supply collected evidence records from parallel retrieval steps if not provided
                if not tool_input.get("evidence_records"):
                    tool_input["evidence_records"] = list(collected_evidence.values())

            # Tier 1 Pre-Execution Policy Gate Validation
            if self.policy_gate and hasattr(self.policy_gate, "check_action_policy"):
                action_check = self.policy_gate.check_action_policy(
                    tool_name=step.tool_name,
                    tool_input=tool_input,
                    context=ephemeral_context,
                    tool_registry=self.tool_registry,
                )
                if not action_check.allowed:
                    logger.warning("Tier 1 Policy Gate blocked tool action '%s': %s", step.tool_name, action_check.reason)
                    self._safe_audit_log(
                        event_type="POLICY_GATE_ACTION_BLOCKED",
                        payload={
                            "plan_id": plan.plan_id if plan else "unknown",
                            "step_id": step.step_id,
                            "tool_name": step.tool_name,
                            "reason": action_check.reason,
                            "violations": action_check.violations,
                        },
                        plan=plan,
                        step=step,
                    )
                    return False, {}, [], f"Policy gate rejected action '{step.tool_name}': {action_check.reason}", False

            # Execute via ToolRegistry (reusing validated idempotent cache only on identical completed calls)
            tool_obj = self.tool_registry.get(step.tool_name)
            is_idempotent = getattr(tool_obj, "is_idempotent", True) if tool_obj else False
            cache_key = None
            if tool_cache is not None and is_idempotent and step.tool_name != "policy_check":
                tenant_key = str((ephemeral_context or {}).get("tenant_id") or "")
                cache_key = IntermediateResultCache.make_key(step.tool_name, tool_input, tenant_id=tenant_key)
                hit, cached_res = tool_cache.get(cache_key)
                if hit and isinstance(cached_res, ToolResult) and cached_res.success:
                    out_payload = dict(cached_res.data or {})
                    out_payload["cache_hit"] = True
                    return True, out_payload, list(cached_res.evidence_records), None, False

            tool_res: ToolResult = self.tool_registry.execute(
                name=step.tool_name,
                tool_input=tool_input,
                context=ephemeral_context,
            )

            if tool_res.success:
                if cache_key is not None and tool_cache is not None:
                    tool_cache.set(cache_key, tool_res)
                return True, tool_res.data or {}, tool_res.evidence_records, None, False
            else:
                return False, {}, [], tool_res.error, tool_res.is_transient_error

        # 3. Fallback for unconfigured step
        return False, {}, [], f"Step '{step.step_id}' has no tool_name or handler assigned.", False

    def _cascade_failure(self, failed_step_id: str, plan: TaskPlan) -> None:
        """Recursively mark all downstream dependent steps as BLOCKED."""
        to_block = {failed_step_id}
        changed = True
        while changed:
            changed = False
            for step in plan.steps:
                if step.status in (StepStatus.PENDING, StepStatus.READY) and step.step_id not in to_block:
                    if any(dep in to_block for dep in step.depends_on):
                        step.status = StepStatus.BLOCKED
                        step.error_message = f"Dependency '{step.depends_on}' was blocked or failed."
                        to_block.add(step.step_id)
                        changed = True

    def _block_remaining_steps(self, plan: TaskPlan) -> None:
        """Mark all remaining pending, ready, or running steps as CANCELLED/BLOCKED."""
        for step in plan.steps:
            if step.status in (StepStatus.PENDING, StepStatus.READY, StepStatus.RUNNING):
                step.status = StepStatus.BLOCKED
                step.error_message = "Cancelled due to plan timeout."

    def _default_synthesis_handler(
        self,
        tool_input: Dict[str, Any],
        evidence_list: List[EvidenceRecord],
    ) -> GroundedAnswer:
        """Default deterministic synthesizer for grounding answers in retrieved evidence."""
        query = tool_input.get("query", "")
        target_lot = tool_input.get("target_lot")
        answer_id = f"ans_{uuid.uuid4().hex[:10]}"

        # Filter to cite only REVIEWED, VERIFIED, or PUBLISHED evidence (not RAW or REJECTED)
        seen_evidence_ids = set()
        valid_evidences = []
        for ev in evidence_list:
            status = str(getattr(ev.review_status, "value", ev.review_status) or "").lower()
            if status in ("reviewed", "verified", "published") and ev.evidence_id not in seen_evidence_ids:
                seen_evidence_ids.add(ev.evidence_id)
                valid_evidences.append(ev)

        if not valid_evidences:
            # Check if there is observational evidence (like RAW OCR)
            raw_ev = [
                ev for ev in evidence_list
                if getattr(ev.review_status, "value", ev.review_status) == "raw"
            ]
            if raw_ev:
                lot = raw_ev[0].lot_or_barcode or "chưa rõ"
                return GroundedAnswer(
                    schema_version="1.0",
                    result_type="product_verification",
                    answer_id=answer_id,
                    summary=f"Đã trích xuất thông tin bao bì (lô {lot}), nhưng không tìm thấy bản ghi thu hồi liên quan trong cơ sở dữ liệu.",
                    claims=[],
                    citations=[],
                    match_status=MatchStatus.NO_MATCH,
                    confidence_score=0.9,
                    abstention=False,
                    language="vi",
                )
            return GroundedAnswer(
                schema_version="1.0",
                result_type="product_verification",
                answer_id=answer_id,
                summary="Không tìm thấy bản ghi thu hồi hoặc cảnh báo an toàn nào trong cơ sở dữ liệu đối với thông tin đã cung cấp.",
                claims=[],
                citations=[],
                match_status=MatchStatus.NO_MATCH,
                confidence_score=0.9,
                abstention=False,
                language="vi",
            )

        target_identifier = target_lot or (valid_evidences[0].lot_or_barcode if valid_evidences else None)

        # Check for conflicting evidence statuses
        statuses = set()
        for ev in valid_evidences:
            if ev.extracted_fields and "status" in ev.extracted_fields:
                statuses.add(str(ev.extracted_fields["status"]).lower())
        if len(statuses) > 1 and ("recalled" in statuses and "cleared" in statuses):
            # Conflicting official statements: safely abstain from ungrounded conclusions
            citations: List[GroundedCitation] = [
                GroundedCitation(
                    evidence_id=ev.evidence_id,
                    source_id=ev.source_id or "src_official",
                    publisher=ev.publisher,
                    source_url=ev.source_url or "https://example.com/recall-notice",
                    published_at=ev.published_at,
                    excerpt=f"Hồ sơ đối chiếu số lô {ev.lot_or_barcode} do {ev.publisher} công bố.",
                )
                for ev in valid_evidences
            ]
            return GroundedAnswer(
                schema_version="1.0",
                result_type="product_verification",
                answer_id=answer_id,
                summary=f"Cảnh báo: Phát hiện mâu thuẫn giữa các nguồn thông tin chính thức đối với số lô {target_identifier}. Hệ thống tạm thời bảo lưu (abstain) kết luận.",
                claims=[],
                citations=citations,
                match_status=MatchStatus.INSUFFICIENT_EVIDENCE,
                confidence_score=0.3,
                abstention=True,
                language="vi",
            )

        citations: List[GroundedCitation] = []
        for ev in valid_evidences:
            citations.append(
                GroundedCitation(
                    evidence_id=ev.evidence_id,
                    source_id=ev.source_id or "src_official",
                    publisher=ev.publisher,
                    source_url=ev.source_url or "https://example.com/recall-notice",
                    published_at=ev.published_at,
                    excerpt=f"Thông báo thu hồi số lô {ev.lot_or_barcode} do cơ quan {ev.publisher} công bố.",
                )
            )

        target_id_str = f" (số lô/mã: {target_identifier})" if target_identifier else ""
        claims = [
            SynthesizedClaim(
                claim_id="claim_1",
                claim_type=ClaimType.FACT,
                text=f"Sản phẩm có bản ghi thu hồi tương ứng với số lô/mã vạch {target_identifier or ''} đã kiểm tra.",
                evidence_ids=[ev.evidence_id for ev in valid_evidences],
            )
        ]

        summary = f"Đã đối chiếu thông tin với {len(valid_evidences)} bản ghi bằng chứng chính thức{target_id_str}."

        return GroundedAnswer(
            schema_version="1.0",
            result_type="product_verification",
            answer_id=answer_id,
            summary=summary,
            claims=claims,
            citations=citations,
            match_status=MatchStatus.EXACT_MATCH,
            confidence_score=0.95,
            abstention=False,
            language="vi",
        )

    def _llm_synthesis_handler(
        self,
        tool_input: Dict[str, Any],
        evidence_list: List[EvidenceRecord],
    ) -> GroundedAnswer:
        """LLM-backed synthesis handler with strict schema parsing and safe deterministic fallback."""
        if not self.llm_provider or not getattr(self.llm_provider, "is_configured", lambda: False)():
            return self._default_synthesis_handler(tool_input, evidence_list)

        try:
            from packages.prompts.registry import PromptRegistry
            from packages.schemas.llm import LLMRequest, LLMMessage, LLMRole, LLMGenerationParams
            from packages.orchestrator.safe_parser import SafeLLMParser

            prompt_registry = PromptRegistry()
            user_query = tool_input.get("query", "")
            target_lot = tool_input.get("target_lot", "N/A")
            lang_dec = self.language_controller.resolve_target_language(user_query)
            system_instruction = self.language_controller.build_system_prompt(
                lang_dec,
                extra_instructions=prompt_registry.load_prompt_text("grounded_synthesizer"),
            )

            evidence_summary = "\n".join([
                f"[{ev.evidence_id}] Status: {getattr(ev.review_status, 'value', ev.review_status)}, "
                f"Lot: {ev.lot_or_barcode}, Publisher: {ev.publisher}, Fields: {json.dumps(ev.extracted_fields or {}, ensure_ascii=False)}"
                for ev in evidence_list
            ])

            user_content = (
                f"User Query: {user_query}\n"
                f"Target Identifier: {target_lot}\n"
                f"Evidence Ledger Records:\n{evidence_summary}\n\n"
                "Synthesize a schema-valid GroundedAnswer strictly citing legitimate evidence IDs."
            )

            req = LLMRequest(
                request_id=f"synth_{uuid.uuid4().hex[:8]}",
                messages=[LLMMessage(role=LLMRole.USER, content=user_content)],
                system_instruction=system_instruction,
                parameters=LLMGenerationParams(
                    temperature=0.0,
                    max_tokens=1024,
                    response_format="json_object",
                ),
                timeout_seconds=min(300.0, float(getattr(self.llm_provider, "timeout_seconds", 240.0))),
            )

            resp = self.llm_provider.generate(req)
            candidate = SafeLLMParser.parse_and_validate(resp.content, GroundedAnswer)
            return candidate

        except Exception as synth_err:
            logger.warning(
                "LLM synthesis failed (%s); seamlessly falling back to deterministic synthesizer.",
                synth_err,
            )
            return self._default_synthesis_handler(tool_input, evidence_list)
