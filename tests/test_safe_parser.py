"""Tests for Safe LLM Parser, Bounded Retry, and Evidence State Transitions."""

import pytest
from packages.orchestrator.safe_parser import SafeLLMParser
from packages.schemas.evidence import ReviewStatus, validate_review_status_transition
from packages.schemas.router import RouteType, RouterDecision


def test_strip_markdown_code_fences():
    """Verify stripping varied markdown code block wraps."""
    raw_with_json_fence = '```json\n{"route": "fast_llm"}\n```'
    assert SafeLLMParser.strip_code_fences(raw_with_json_fence) == '{"route": "fast_llm"}'

    raw_with_bare_fence = '```\n{"route": "fast_llm"}\n```'
    assert SafeLLMParser.strip_code_fences(raw_with_bare_fence) == '{"route": "fast_llm"}'

    raw_clean = '{"route": "fast_llm"}'
    assert SafeLLMParser.strip_code_fences(raw_clean) == '{"route": "fast_llm"}'


def test_safe_parser_valid_json():
    """Verify parsing valid JSON text returns validated Pydantic model."""
    raw_output = """```json
    {
      "route": "fast_llm",
      "intent": "general_qa",
      "risk_level": "low",
      "risk_flags": [],
      "requires_current_data": false,
      "requires_visual_input": false,
      "needs_clarification": false,
      "clarification_question": null,
      "language": "en",
      "reason_codes": ["general_science_query"]
    }
    ```"""
    parsed = SafeLLMParser.parse_and_validate(raw_output, RouterDecision)
    assert parsed.route == RouteType.FAST_LLM
    assert parsed.needs_clarification is False


def test_safe_parser_bounded_retry_fallback():
    """Verify that persistent malformed JSON triggers bounded retry and safe fallback."""
    call_count = 0

    def mock_flaky_llm():
        nonlocal call_count
        call_count += 1
        return "MALFORMED UNPARSED OUTPUT {not json"

    result = SafeLLMParser.execute_with_bounded_retry(
        llm_caller=mock_flaky_llm,
        target_schema=RouterDecision,
        fallback_factory=SafeLLMParser.create_safe_router_fallback,
        max_retries=2,
    )

    # Must attempt initial + 2 retries = 3 attempts
    assert call_count == 3
    assert result.success is False
    assert result.fallback_applied is True
    assert result.data.needs_clarification is True
    assert result.data.route == RouteType.FAST_LLM
    assert "parsing_failure_fallback" in result.data.reason_codes


def test_review_status_lifecycle_transitions():
    """Verify strict adherence to allowed ReviewStatus state transitions."""
    # Allowed transitions
    assert validate_review_status_transition(ReviewStatus.RAW, ReviewStatus.NORMALIZED) is True
    assert validate_review_status_transition(ReviewStatus.NORMALIZED, ReviewStatus.REVIEWED) is True
    assert validate_review_status_transition(ReviewStatus.REVIEWED, ReviewStatus.PUBLISHED) is True
    assert validate_review_status_transition(ReviewStatus.PUBLISHED, ReviewStatus.REJECTED) is True
    assert validate_review_status_transition(ReviewStatus.PUBLISHED, ReviewStatus.PUBLISHED) is True

    # Disallowed transitions: RAW cannot jump directly to PUBLISHED
    with pytest.raises(ValueError, match="Invalid review status transition"):
        validate_review_status_transition(ReviewStatus.RAW, ReviewStatus.PUBLISHED)

    # Disallowed: REJECTED cannot jump directly to PUBLISHED without re-normalization
    with pytest.raises(ValueError, match="Invalid review status transition"):
        validate_review_status_transition(ReviewStatus.REJECTED, ReviewStatus.PUBLISHED)

