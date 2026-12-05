"""Safe Parsing and Bounded Retry Wrapper for LLM Outputs in Terra AI.

Prevents unhandled crashes from malformed, truncated, or hallucinated JSON.
Strips stray markdown fences, validates against target Pydantic contracts,
and enforces bounded retries with deterministic fallback to safe clarification/abstention.
"""

from __future__ import annotations

import json
import re
from typing import Any, Callable, Dict, Optional, Type, TypeVar
from pydantic import BaseModel, ValidationError

from packages.schemas.router import (
    RiskLevel,
    RouteType,
    RouterDecision,
    RouterIntent,
    RouterLanguage,
)

T = TypeVar("T", bound=BaseModel)

REGEX_CODE_FENCE = re.compile(r"^\s*```(?:json)?\s*([\s\S]*?)\s*```\s*$", re.MULTILINE)
REGEX_THINK_BLOCK = re.compile(r"<think>[\s\S]*?</think>", re.IGNORECASE)
REGEX_THINK_UNCLOSED = re.compile(r"<think>[\s\S]*$", re.IGNORECASE)
REGEX_DS_THOUGHT = re.compile(r"<[|｜]begin_of_thought[|｜]>[\s\S]*?<[|｜]end_of_thought[|｜]>", re.IGNORECASE)


class SafeParserResult(BaseModel):
    """Result envelope from safe parsing operation."""
    success: bool
    data: Optional[Any] = None
    retries_used: int = 0
    error_message: Optional[str] = None
    fallback_applied: bool = False


class SafeLLMParser:
    """Robust parser with DeepSeek reasoning isolation, fence stripping, and bounded retry."""

    @classmethod
    def strip_thinking_blocks(cls, raw_text: str) -> str:
        """Strip DeepSeek `<think>...</think>` or thought delimiters before JSON parsing."""
        if not raw_text:
            return ""
        text = REGEX_THINK_BLOCK.sub("", str(raw_text))
        text = REGEX_DS_THOUGHT.sub("", text)
        text = REGEX_THINK_UNCLOSED.sub("", text)
        return text.strip()

    @classmethod
    def strip_code_fences(cls, raw_text: str) -> str:
        """Strip reasoning tags and markdown code block fences if present in raw LLM output."""
        if not raw_text:
            return ""
        text = cls.strip_thinking_blocks(raw_text)
        match = REGEX_CODE_FENCE.search(text)
        if match:
            return match.group(1).strip()
        # Fallback strip prefix/suffix backticks
        if text.startswith("```json"):
            text = text[7:]
        elif text.startswith("```"):
            text = text[3:]
        if text.endswith("```"):
            text = text[:-3]
        return text.strip()

    @classmethod
    def parse_and_validate(
        cls,
        raw_output: str,
        target_schema: Type[T],
    ) -> T:
        """Parse raw text string and validate against Pydantic schema."""
        clean_json_str = cls.strip_code_fences(raw_output)
        if not clean_json_str:
            raise ValueError("Empty output received from model.")

        parsed_dict = json.loads(clean_json_str)
        if not isinstance(parsed_dict, dict):
            raise ValueError(f"Expected JSON object, got {type(parsed_dict).__name__}.")

        return target_schema.model_validate(parsed_dict)

    @classmethod
    def execute_with_bounded_retry(
        cls,
        llm_caller: Callable[[], str],
        target_schema: Type[T],
        fallback_factory: Callable[[str], T],
        max_retries: int = 2,
    ) -> SafeParserResult:
        """Execute LLM call with bounded retries and safe structured fallback."""
        last_error = ""
        for attempt in range(max_retries + 1):
            try:
                raw_text = llm_caller()
                validated_obj = cls.parse_and_validate(raw_text, target_schema)
                return SafeParserResult(
                    success=True,
                    data=validated_obj,
                    retries_used=attempt,
                    fallback_applied=False,
                )
            except (json.JSONDecodeError, ValidationError, ValueError) as e:
                last_error = str(e)

        # All retries exhausted -> produce safe structured fallback
        fallback_obj = fallback_factory(last_error)
        return SafeParserResult(
            success=False,
            data=fallback_obj,
            retries_used=max_retries,
            error_message=last_error,
            fallback_applied=True,
        )

    @classmethod
    def execute_provider_with_schema(
        cls,
        provider: Any,
        request: Any,
        target_schema: Type[T],
        fallback_factory: Callable[[str], T],
        max_retries: int = 2,
    ) -> SafeParserResult:
        """Invoke an LLM provider with schema validation and safe fallback."""
        def _caller() -> str:
            resp = provider.generate(request)
            return resp.content

        return cls.execute_with_bounded_retry(
            llm_caller=_caller,
            target_schema=target_schema,
            fallback_factory=fallback_factory,
            max_retries=max_retries,
        )

    @classmethod
    def create_safe_router_fallback(cls, error_msg: str) -> RouterDecision:
        """Deterministic fallback when router output cannot be parsed after retries."""
        return RouterDecision(
            route=RouteType.FAST_LLM,
            intent=RouterIntent.GENERAL_QA,
            risk_level=RiskLevel.ELEVATED,
            risk_flags=[],
            requires_current_data=False,
            requires_visual_input=False,
            needs_clarification=True,
            clarification_question="Could you please rephrase or specify which product or topic you need assistance with?",
            language=RouterLanguage.EN,
            reason_codes=["parsing_failure_fallback", "bounded_retry_exhausted"],
        )

    @classmethod
    def create_safe_answer_fallback(cls, error_msg: str, query: str = "") -> Any:
        """Deterministic fallback when candidate answer synthesis cannot be parsed."""
        from packages.schemas.answer import GroundedAnswer, MatchStatus
        return GroundedAnswer(
            schema_version="1.0",
            answer_id="ans_fallback",
            summary=(
                "Thông báo an toàn: Hệ thống không thể tạo phản hồi được kiểm định từ mô hình "
                "do lỗi định dạng hoặc kết nối. Vui lòng thử lại hoặc liên hệ quản trị viên."
            ),
            match_status=MatchStatus.NO_MATCH,
            confidence_score=0.0,
            claims=[],
            citations=[],
        )

