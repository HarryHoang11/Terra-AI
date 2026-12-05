"""Phase 19.11.7 Output Quality Control Layer & Structured Response Formatter.

Validates generated answers before user release for:
- Completeness against objective and completion conditions.
- Correct language (via LanguageController; zero unrequested Chinese).
- Evidence relevance and non-contradiction.
- Valid structured JSON when requested.
- Uncertainty disclosure when verification != VERIFIED.
- Bounded retry policy (`max_output_correction_retries`).
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any, Callable, Dict, List, Optional, Type
from pydantic import BaseModel, ValidationError

from packages.config.settings import RuntimeSettings, get_settings
from packages.orchestrator.language_controller import LanguageController, LanguageDecision
from packages.orchestrator.safe_parser import SafeLLMParser
from packages.schemas.reasoning import (
    AuditableReasoningArtifact,
    EvidenceVerificationReport,
    OutputQualityReport,
    StructuredReasoningSections,
    StructuredTaskPlan,
    ToolSelectionDecision,
    VerificationState,
)

logger = logging.getLogger(__name__)

_OVERCLAIM_RE = re.compile(
    r"\b(?:100%\s+certain|guaranteed\s+safe|definitely\s+recalled|never\s+recalled|"
    r"chắc\s+chắn\s+100%|tuyệt\s+đối\s+an\s+toàn|chưa\s+từng\s+thu\s+hồi)\b",
    re.IGNORECASE,
)


class OutputQualityController:
    """Bounded validation gate separating facts, inferences, assumptions, unknowns, and next steps."""

    def __init__(
        self,
        language_controller: Optional[LanguageController] = None,
        settings: Optional[RuntimeSettings] = None,
    ):
        self.language_controller = language_controller or LanguageController()
        self.settings = settings or get_settings()

    def build_sections(
        self,
        verification_report: EvidenceVerificationReport,
        answer_text: str,
        evidence_summaries: Optional[List[str]] = None,
        language: str = "vi",
    ) -> StructuredReasoningSections:
        """Organize response knowledge strictly into Facts / Inferences / Assumptions / Unknowns / Next steps."""
        is_en = language == "en"
        facts = list(evidence_summaries or [])
        if verification_report.evidence_references and not facts:
            facts = [f"Evidence ID(s) checked: {', '.join(verification_report.evidence_references)}"]

        inferences: List[str] = []
        if answer_text and verification_report.state in (VerificationState.VERIFIED, VerificationState.PARTIALLY_VERIFIED):
            inferences.append(answer_text.strip()[:300])

        assumptions = list(verification_report.assumptions)
        unknowns = list(verification_report.missing_conditions) + list(verification_report.ocr_ambiguities)
        if not verification_report.evidence_exists and verification_report.state == VerificationState.INSUFFICIENT_INFORMATION:
            unknowns.append(
                "No matching authoritative evidence records found in current repository."
                if is_en
                else "Chưa có bản ghi bằng chứng đối chiếu tương ứng trong cơ sở dữ liệu hiện tại."
            )

        next_steps: List[str] = []
        if verification_report.state in (VerificationState.INSUFFICIENT_INFORMATION, VerificationState.UNVERIFIED):
            next_steps.append(
                "Provide exact lot number, barcode, or verified official source for re-verification."
                if is_en
                else "Cung cấp chính xác số lô, mã vạch hoặc nguồn dữ liệu chính thức để xác minh lại."
            )
        elif verification_report.state == VerificationState.CONFLICTING_EVIDENCE:
            next_steps.append(
                "Escalate conflicting records for regulatory authority reconciliation before taking action."
                if is_en
                else "Đối chiếu quyết định mới nhất từ cơ quan quản lý để xử lý mâu thuẫn bằng chứng."
            )
        elif verification_report.ocr_ambiguities:
            next_steps.append(
                "Manually confirm ambiguous packaging characters (e.g., 0/O, 1/I/l) from the physical label."
                if is_en
                else "Xác nhận thủ công các ký tự dễ nhầm lẫn (0/O, 1/I/l) trực tiếp trên bao bì."
            )
        else:
            next_steps.append(
                "Retain citation references for traceability auditability."
                if is_en
                else "Lưu giữ mã tham chiếu bằng chứng để phục vụ truy xuất nguồn gốc."
            )

        return StructuredReasoningSections(
            verified_facts=facts,
            reasonable_inferences=inferences,
            assumptions=assumptions,
            unknown_information=list(dict.fromkeys(unknowns)),
            recommended_next_steps=next_steps,
        )

    def build_audit_artifact(
        self,
        plan: StructuredTaskPlan,
        tool_decisions: List[ToolSelectionDecision],
        verification_report: EvidenceVerificationReport,
        sections: StructuredReasoningSections,
        final_conclusion: str,
    ) -> AuditableReasoningArtifact:
        """Construct concise auditable reasoning summary with ZERO private chain-of-thought."""
        return AuditableReasoningArtifact(
            task_interpretation=f"[{plan.complexity.value}] {plan.objective}",
            assumptions=list(sections.assumptions),
            execution_plan=[f"{st.subtask_id}: {st.title} -> {st.selected_tool or 'synthesis'}" for st in plan.subtasks],
            selected_tools=[
                {"subtask": td.subtask_id, "tool": str(td.selected_tool or "none"), "reason": td.reason}
                for td in tool_decisions
            ],
            evidence_collected=list(verification_report.evidence_references),
            validation_results={
                "verification_state": verification_report.state.value,
                "calculations_valid": verification_report.calculations_valid,
                "identifiers_preserved": verification_report.identifiers_preserved,
                "evidence_consistent": verification_report.evidence_consistent,
                "completion_conditions_met": verification_report.completion_conditions_met,
            },
            identified_uncertainty=list(sections.unknown_information),
            final_conclusion=final_conclusion[:600],
        )

    def validate(
        self,
        text: str,
        language_decision: LanguageDecision,
        verification_report: EvidenceVerificationReport,
        expect_json: bool = False,
        target_schema: Optional[Type[BaseModel]] = None,
        rewrite_fn: Optional[Callable[[str], str]] = None,
        max_retries: Optional[int] = None,
    ) -> tuple[str, Optional[Dict[str, Any]], OutputQualityReport]:
        """Validate response text/JSON and execute bounded correction retries if needed."""
        allowed_retries = self.settings.max_output_correction_retries if max_retries is None else max(0, int(max_retries))
        current = (text or "").strip()
        retries_used = 0
        parsed_json: Optional[Dict[str, Any]] = None

        for attempt in range(allowed_retries + 1):
            issues: List[str] = []
            missing_fields: List[str] = []
            unsupported_claims: List[str] = []
            contradictions: List[str] = []

            # 1. Strip any lingering CoT blocks cleanly
            current = SafeLLMParser.strip_thinking_blocks(current)
            completeness_ok = len(current) >= 4
            if not completeness_ok:
                missing_fields.append("non_empty_response")
                issues.append("Output is empty or trivially incomplete.")

            # 2. Language check
            lang_val = self.language_controller.validate_output(
                current,
                language_decision.target_language,
                allow_chinese=language_decision.allow_chinese,
            )
            language_ok = lang_val.is_valid
            if not language_ok:
                issues.append(f"Language policy violation: {lang_val.reason}")

            # 3. JSON schema validity check when structured output expected
            structured_ok = True
            parsed_json = None
            if expect_json or target_schema is not None:
                try:
                    clean_json_str = SafeLLMParser.strip_code_fences(current)
                    obj = json.loads(clean_json_str)
                    if not isinstance(obj, dict):
                        raise ValueError("Structured output must be a JSON object.")
                    if target_schema is not None:
                        target_schema.model_validate(obj)
                    parsed_json = obj
                except (ValueError, json.JSONDecodeError, ValidationError) as json_err:
                    structured_ok = False
                    issues.append(f"Invalid JSON structure: {json_err}")

            # 4. Overclaim / unsupported claim check vs VerificationState
            if verification_report.state != VerificationState.VERIFIED and _OVERCLAIM_RE.search(current):
                unsupported_claims.append("Response makes certainty claim unsupported by verification state.")
                issues.append(f"Certainty overclaim when state={verification_report.state.value}.")

            # 5. Logical consistency vs conflicts
            logical_ok = verification_report.identifiers_preserved and verification_report.calculations_valid
            if not verification_report.evidence_consistent:
                contradictions.extend(verification_report.conflicts_detected)
                if not any(w in current.lower() for w in ("conflict", "mâu thuẫn", "bất đồng", "abstain", "bảo lưu", "unverified", "insufficient")):
                    logical_ok = False
                    issues.append("Conflicting evidence detected but answer omitted conflict disclosure.")

            # 6. Uncertainty disclosure
            uncertainty_disclosed = True
            if verification_report.state in (
                VerificationState.INSUFFICIENT_INFORMATION,
                VerificationState.UNVERIFIED,
                VerificationState.CONFLICTING_EVIDENCE,
            ) and verification_report.state != VerificationState.VERIFIED:
                # For plain text when unverified without disclosure, ensure safe suffix or retry
                has_caution = any(
                    w in current.lower()
                    for w in (
                        "insufficient", "unverified", "cannot verify", "unable to verify", "cannot confirm",
                        "no evidence", "no records", "no recall", "not found", "conflict", "unknown",
                        "uncertain", "chưa đủ", "không đủ", "chưa xác thực", "mâu thuẫn",
                        "bất đồng", "không tìm thấy", "không có bằng chứng", "không có dữ liệu",
                        "no matching", "cảnh báo",
                    )
                )
                if not has_caution and not expect_json:
                    uncertainty_disclosed = False
                    issues.append("Unverified/insufficient result must disclose uncertainty explicitly.")

            evidence_relevant_ok = verification_report.evidence_relevant or not verification_report.evidence_exists
            passed = (
                completeness_ok
                and language_ok
                and structured_ok
                and logical_ok
                and evidence_relevant_ok
                and not unsupported_claims
                and uncertainty_disclosed
            )
            if passed:
                return current, parsed_json, OutputQualityReport(
                    passed=True,
                    completeness_ok=completeness_ok,
                    language_ok=language_ok,
                    evidence_relevant_ok=evidence_relevant_ok,
                    logical_consistency_ok=logical_ok,
                    structured_output_valid=structured_ok,
                    uncertainty_disclosed=uncertainty_disclosed,
                    missing_fields=missing_fields,
                    unsupported_claims=unsupported_claims,
                    contradictions=contradictions,
                    retries_used=retries_used,
                    issues=[],
                )

            if rewrite_fn is not None and attempt < allowed_retries:
                retries_used += 1
                try:
                    fix_prompt = (
                        f"QUALITY & COMPLIANCE CORRECTION ({'; '.join(issues)}).\n"
                        f"Target language: {language_decision.target_language}. "
                        + ("Do NOT output Chinese characters. " if not language_decision.allow_chinese else "")
                        + (
                            "Return ONLY one valid JSON object. "
                            if expect_json
                            else "Disclose uncertainty cleanly and never fabricate unverified claims. "
                        )
                        + f"\nDraft:\n{current}"
                    )
                    current = rewrite_fn(fix_prompt)
                    continue
                except Exception as exc:
                    logger.warning("Output quality retry %d failed: %s", retries_used, exc)

            # Terminal repair on exhausted retries: never pass unrequested Chinese or fabricated certainty
            if not language_ok and language_decision.target_language != "zh":
                lang_res = self.language_controller.enforce_language(current, language_decision, max_retries=0)
                current = lang_res.text
            if not uncertainty_disclosed and not expect_json:
                notice = (
                    f" [Verification: {verification_report.state.value} — insufficient verified proof for full certainty.]"
                    if language_decision.target_language == "en"
                    else f" [Trạng thái kiểm định: {verification_report.state.value} — chưa đủ bằng chứng xác thực để kết luận chắc chắn.]"
                )
                current = f"{current}{notice}"

            return current, parsed_json, OutputQualityReport(
                passed=False,
                completeness_ok=completeness_ok,
                language_ok=language_ok,
                evidence_relevant_ok=evidence_relevant_ok,
                logical_consistency_ok=logical_ok,
                structured_output_valid=structured_ok,
                uncertainty_disclosed=uncertainty_disclosed,
                missing_fields=missing_fields,
                unsupported_claims=unsupported_claims,
                contradictions=contradictions,
                retries_used=retries_used,
                issues=issues,
            )

        raise RuntimeError("Unreachable OutputQualityController loop")  # pragma: no cover
