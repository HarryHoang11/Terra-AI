"""Typed Failure Classifier for Compound AI Task Execution (Phase 11B).

Categorizes step execution failures into deterministic recovery actions:
- TRANSIENT_RETRYABLE: Temporary network or I/O failure on an idempotent operation -> RETRY.
- INPUT_CORRECTABLE: Malformed, missing, or ambiguous arguments that can be safely
  corrected from upstream context (e.g. OCR alternatives, canonical lot/barcode) -> REPLAN.
- INSUFFICIENT_EVIDENCE: Primary query yielded no authoritative evidence or failed verification,
  where an alternate search or query expansion strategy exists -> REPLAN.
- DEPENDENCY_FAILED: Downstream step blocked by an upstream failure -> BLOCK.
- FATAL_BUSINESS_ERROR: Permanent unrecoverable business failure or corrupt payload -> FAIL.
- CRITICAL_SECURITY_OR_AUDIT: SSRF violation, unauthorized tool, policy refusal, or
  cryptographic audit chain corruption -> FAIL (FAIL-CLOSED, NEVER RETRIED OR REPLANNED).
"""

from __future__ import annotations

from enum import Enum
import logging
from typing import Any, Dict, List, Optional, Tuple, Type
from pydantic import BaseModel, ConfigDict, Field

from packages.audit.storage_backend import AuditPersistenceError, AuditChainIntegrityError
from packages.security.http_fetcher import (
    FetchTimeoutError,
    HTTPFetchError,
    ResponseTooLargeError,
    SSRFSecurityViolation,
)
from services.vision.extraction import ImageValidationError, OCREngineUnavailableError

logger = logging.getLogger(__name__)


class FailureCategory(str, Enum):
    """Normalized taxonomy of task execution failure modes."""
    TRANSIENT_RETRYABLE = "transient_retryable"
    INPUT_CORRECTABLE = "input_correctable"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"
    DEPENDENCY_FAILED = "dependency_failed"
    FATAL_BUSINESS_ERROR = "fatal_business_error"
    CRITICAL_SECURITY_OR_AUDIT = "critical_security_or_audit"


class RecoveryAction(str, Enum):
    """Prescribed deterministic recovery action following failure classification."""
    RETRY = "retry"
    REPLAN = "replan"
    BLOCK = "block"
    FAIL = "fail"
    CLARIFICATION_REQUIRED = "clarification_required"


class FailureClassification(BaseModel):
    """Structured assessment of a step failure and its permitted recovery route."""
    model_config = ConfigDict(extra="forbid")

    category: FailureCategory = Field(..., description="Classification category.")
    action: RecoveryAction = Field(..., description="Prescribed recovery action.")
    reason: str = Field(..., description="Diagnostic justification for classification.")
    replan_allowed: bool = Field(default=False, description="True if adaptive replanning is permitted.")
    retryable: bool = Field(default=False, description="True if step retry is permitted.")
    is_security_violation: bool = Field(default=False, description="True if security or audit invariant broken.")
    is_fatal: bool = Field(default=False, description="True if unrecoverable fail-closed state.")


class FailureClassifier:
    """Evaluates task step outcomes to prescribe fail-closed recovery actions."""

    def classify(
        self,
        step: Any,
        plan: Any,
        error_message: Optional[str] = None,
        exception: Optional[Exception] = None,
        tool_result: Optional[Any] = None,
        ephemeral_context: Optional[Dict[str, Any]] = None,
        tool_instance: Optional[Any] = None,
    ) -> FailureClassification:
        """Classify a step execution failure and determine allowable recovery action."""
        err_text = str(error_message or (exception if exception else "")).strip()

        # ======================================================================
        # 1. CRITICAL SECURITY OR AUDIT INTEGRITY (HIGHEST PRIORITY - FAIL CLOSED)
        # ======================================================================
        # Audit storage / cryptographic chain corruption
        if exception and isinstance(exception, (AuditPersistenceError, AuditChainIntegrityError)):
            return FailureClassification(
                category=FailureCategory.CRITICAL_SECURITY_OR_AUDIT,
                action=RecoveryAction.FAIL,
                reason=f"Critical cryptographic audit failure: {exception}",
                replan_allowed=False,
                retryable=False,
                is_security_violation=True,
                is_fatal=True,
            )

        # SSRF Security Violation
        if exception and isinstance(exception, SSRFSecurityViolation):
            return FailureClassification(
                category=FailureCategory.CRITICAL_SECURITY_OR_AUDIT,
                action=RecoveryAction.FAIL,
                reason=f"Outbound network SSRF security guard triggered: {exception}",
                replan_allowed=False,
                retryable=False,
                is_security_violation=True,
                is_fatal=True,
            )

        # Unauthorized or unregistered tool access
        if "not registered" in err_text.lower() or "not in allowed tool registry" in err_text.lower() or "unauthorized" in err_text.lower():
            return FailureClassification(
                category=FailureCategory.CRITICAL_SECURITY_OR_AUDIT,
                action=RecoveryAction.FAIL,
                reason=f"Unauthorized tool invocation blocked by security policy: {err_text}",
                replan_allowed=False,
                retryable=False,
                is_security_violation=True,
                is_fatal=True,
            )

        # Policy Gate Refusal (prompt injection, ungrounded safety claims, prohibited content)
        if "policy" in err_text.lower() and ("refus" in err_text.lower() or "block" in err_text.lower() or "violation" in err_text.lower()):
            return FailureClassification(
                category=FailureCategory.CRITICAL_SECURITY_OR_AUDIT,
                action=RecoveryAction.FAIL,
                reason=f"Policy gate strictly refused publication: {err_text}",
                replan_allowed=False,
                retryable=False,
                is_security_violation=True,
                is_fatal=True,
            )

        # ======================================================================
        # 2. DEPENDENCY FAILURES
        # ======================================================================
        if "dependency" in err_text.lower() and ("blocked" in err_text.lower() or "failed" in err_text.lower()):
            return FailureClassification(
                category=FailureCategory.DEPENDENCY_FAILED,
                action=RecoveryAction.BLOCK,
                reason=f"Upstream prerequisite dependency failed: {err_text}",
                replan_allowed=False,
                retryable=False,
                is_security_violation=False,
                is_fatal=False,
            )

        # ======================================================================
        # 3. IDEMPOTENCY / NON-IDEMPOTENT TOOL GUARDS
        # ======================================================================
        is_idempotent = getattr(tool_instance, "is_idempotent", True) if tool_instance else True
        if not is_idempotent:
            return FailureClassification(
                category=FailureCategory.FATAL_BUSINESS_ERROR,
                action=RecoveryAction.FAIL,
                reason=f"Tool '{getattr(step, 'tool_name', 'unknown')}' is non-idempotent; automatic retry/replan prohibited.",
                replan_allowed=False,
                retryable=False,
                is_security_violation=False,
                is_fatal=True,
            )

        # ======================================================================
        # 4. TRANSIENT RETRYABLE FAILURES
        # ======================================================================
        is_transient = False
        if tool_result and getattr(tool_result, "is_transient_error", False):
            is_transient = True
        elif exception and isinstance(exception, (FetchTimeoutError, TimeoutError)):
            is_transient = True
        elif "timeout" in err_text.lower() and not ("plan timed out" in err_text.lower()):
            is_transient = True

        retry_count = getattr(step, "retry_count", 0)
        max_retries = getattr(step, "max_retries", 2)

        if is_transient:
            if retry_count < max_retries:
                return FailureClassification(
                    category=FailureCategory.TRANSIENT_RETRYABLE,
                    action=RecoveryAction.RETRY,
                    reason=f"Transient failure (attempt {retry_count + 1}/{max_retries}): {err_text}",
                    replan_allowed=False,
                    retryable=True,
                    is_security_violation=False,
                    is_fatal=False,
                )
            else:
                # Max retries exhausted
                return FailureClassification(
                    category=FailureCategory.FATAL_BUSINESS_ERROR,
                    action=RecoveryAction.FAIL,
                    reason=f"Max retries ({max_retries}) exhausted for transient error: {err_text}",
                    replan_allowed=False,
                    retryable=False,
                    is_security_violation=False,
                    is_fatal=True,
                )

        # ======================================================================
        # 5. INPUT CORRECTABLE (REPLAN CANDIDATE)
        # ======================================================================
        # Check if alternative inputs (e.g. extracted lot/barcode from upstream OCR) exist
        ctx = ephemeral_context or {}
        has_alternate_lot = False
        for k, v in ctx.items():
            if isinstance(v, dict) and "extracted_fields" in v:
                ext = v["extracted_fields"]
                if "lot_or_barcode" in ext or "barcode" in ext:
                    has_alternate_lot = True
                    break

        if ("missing" in err_text.lower() or "invalid argument" in err_text.lower() or "target_lot" in err_text.lower() or "lot_or_barcode" in err_text.lower()) and has_alternate_lot:
            return FailureClassification(
                category=FailureCategory.INPUT_CORRECTABLE,
                action=RecoveryAction.REPLAN,
                reason=f"Input arguments can be safely resolved from upstream context: {err_text}",
                replan_allowed=True,
                retryable=False,
                is_security_violation=False,
                is_fatal=False,
            )

        # ======================================================================
        # 6. INSUFFICIENT EVIDENCE (REPLAN CANDIDATE)
        # ======================================================================
        if "insufficient evidence" in err_text.lower() or "no evidence records" in err_text.lower() or "not found in database" in err_text.lower():
            return FailureClassification(
                category=FailureCategory.INSUFFICIENT_EVIDENCE,
                action=RecoveryAction.REPLAN,
                reason=f"Evidence deficit in primary lookup; alternative strategy permitted: {err_text}",
                replan_allowed=True,
                retryable=False,
                is_security_violation=False,
                is_fatal=False,
            )

        # ======================================================================
        # 7. FATAL BUSINESS ERROR (DEFAULT FAIL-CLOSED)
        # ======================================================================
        # Image header corruption or non-recoverable image validation
        if exception and isinstance(exception, ImageValidationError):
            return FailureClassification(
                category=FailureCategory.FATAL_BUSINESS_ERROR,
                action=RecoveryAction.FAIL,
                reason=f"Corrupt or invalid image payload: {exception}",
                replan_allowed=False,
                retryable=False,
                is_security_violation=False,
                is_fatal=True,
            )

        return FailureClassification(
            category=FailureCategory.FATAL_BUSINESS_ERROR,
            action=RecoveryAction.FAIL,
            reason=f"Unrecoverable step execution failure: {err_text or 'Unknown failure'}",
            replan_allowed=False,
            retryable=False,
            is_security_violation=False,
            is_fatal=True,
        )

