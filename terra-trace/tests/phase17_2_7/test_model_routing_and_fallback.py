"""Unit Tests for Task-Aware Model Routing, Fallback, and Circuit Breaker (Phase 17.2.7)."""

import os
import pytest

from packages.providers.llm import (
    CircuitBreaker,
    CircuitBreakerState,
    GeminiRESTProvider,
    LLMCircuitBreakerError,
    LLMConfigurationError,
    LLMRateLimitError,
    ModelTaskRouter,
    MockLLMProvider,
    TaskType,
)
from packages.schemas.llm import LLMMessage, LLMRequest, LLMRole


def test_task_aware_model_routing():
    """Verify that each task type maps to the designated model tier."""
    router = ModelTaskRouter()
    
    assert router.get_model_for_task(TaskType.ROUTING) == "gemini-2.0-flash-lite"
    assert router.get_model_for_task(TaskType.EXTRACTION) == "gemini-2.0-flash-lite"
    assert router.get_model_for_task(TaskType.SYNTHESIS) == "gemini-2.0-flash"
    assert router.get_model_for_task(TaskType.COMPLEX_REASONING) == "gemini-1.5-pro"
    assert router.get_model_for_task(TaskType.CRITIC) == "gemini-1.5-pro"
    assert router.get_model_for_task(TaskType.CRITICISM) == "gemini-1.5-pro"
    assert router.get_model_for_task(TaskType.VERIFICATION) == "gemini-2.0-flash"


def test_circuit_breaker_transitions():
    """Verify circuit breaker trips to OPEN on repeated failures and enters HALF_OPEN on timeout."""
    cb = CircuitBreaker(failure_threshold=2, recovery_timeout_seconds=0.1)
    assert cb.state == CircuitBreakerState.CLOSED
    assert cb.can_execute() is True
    
    cb.record_failure()
    assert cb.state == CircuitBreakerState.CLOSED
    
    cb.record_failure()
    assert cb.state == CircuitBreakerState.OPEN
    assert cb.can_execute() is False
    
    # Wait for recovery timeout
    import time
    time.sleep(0.15)
    assert cb.can_execute() is True
    assert cb.state == CircuitBreakerState.HALF_OPEN
    
    cb.record_success()
    assert cb.state == CircuitBreakerState.CLOSED


def test_missing_gemini_api_key_raises_configuration_error():
    """Verify that unconfigured Gemini provider strictly raises LLMConfigurationError without mock faking."""
    # Ensure environment key is cleared for this test
    old_key = os.environ.pop("GEMINI_API_KEY", None)
    old_terra_key = os.environ.pop("TERRA_GEMINI_API_KEY", None)
    try:
        provider = GeminiRESTProvider(api_key=None)
        assert provider.is_configured() is False
        
        req = LLMRequest(
            request_id="req_test_01",
            messages=[LLMMessage(role=LLMRole.USER, content="Hello")]
        )
        with pytest.raises(LLMConfigurationError) as exc_info:
            provider.generate(req)
        assert "Missing GEMINI_API_KEY" in str(exc_info.value)
    finally:
        if old_key is not None:
            os.environ["GEMINI_API_KEY"] = old_key
        if old_terra_key is not None:
            os.environ["TERRA_GEMINI_API_KEY"] = old_terra_key
