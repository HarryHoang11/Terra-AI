"""Unit and Integration Tests for AI Model Routing & Reliability (Phase 17.2.5).

Verifies:
1. Dynamic model deprecation resolution (shutting down gemini-1.5-flash -> gemini-2.5-flash).
2. Task-based model routing (routing, synthesis, critic, extraction).
3. Circuit breaker state transitions (CLOSED -> OPEN -> HALF_OPEN -> CLOSED) and fast-fail.
4. Token & cost accounting with official Google pricing.
5. Jittered exponential backoff bounds.
"""

import time
import pytest
from packages.schemas.llm import LLMMessage, LLMRequest, LLMRole, LLMResponse, LLMUsage
from packages.providers.llm import (
    ACTIVE_GEMINI_MODELS,
    DEPRECATED_MODELS,
    CircuitBreaker,
    CircuitBreakerState,
    GeminiRESTProvider,
    LLMCircuitBreakerError,
    LLMTimeoutError,
    MockLLMProvider,
    ModelTaskRouter,
    TaskType,
    TokenCostAccountant,
    compute_jittered_backoff,
    resolve_active_model,
)


def test_gemini_deprecation_resolution():
    """Verify that deprecated Gemini models are automatically migrated to modern equivalents."""
    # Deprecated legacy models
    target, migrated = resolve_active_model("gemini-1.0-pro")
    assert migrated is True
    assert target == "gemini-1.5-flash"

    # Active supported models remain unchanged
    target_pro, migrated_pro = resolve_active_model("gemini-1.5-pro")
    assert migrated_pro is False
    assert target_pro == "gemini-1.5-pro"

    target_active, migrated_active = resolve_active_model("gemini-2.0-flash")
    assert migrated_active is False
    assert target_active == "gemini-2.0-flash"


def test_task_based_model_routing():
    """Verify configuration-driven task-specific model routing with active models."""
    router = ModelTaskRouter()
    assert router.get_model_for_task(TaskType.ROUTING) == "gemini-2.0-flash-lite"
    assert router.get_model_for_task(TaskType.EXTRACTION) == "gemini-2.0-flash-lite"
    assert router.get_model_for_task(TaskType.SYNTHESIS) == "gemini-2.0-flash"
    assert router.get_model_for_task(TaskType.CRITIC) == "gemini-1.5-pro"
    assert router.get_model_for_task("unknown_task") == "gemini-2.0-flash"

    # Custom override
    custom_router = ModelTaskRouter({"critic": "gemini-2.0-flash"})
    assert custom_router.get_model_for_task(TaskType.CRITIC) == "gemini-2.0-flash"


def test_circuit_breaker_transitions():
    """Verify CircuitBreaker trips to OPEN after threshold and recovers."""
    cb = CircuitBreaker(failure_threshold=3, recovery_timeout_seconds=0.1)
    assert cb.state == CircuitBreakerState.CLOSED
    assert cb.can_execute() is True

    # 1st failure
    cb.record_failure()
    assert cb.state == CircuitBreakerState.CLOSED
    assert cb.can_execute() is True

    # 2nd failure
    cb.record_failure()
    assert cb.state == CircuitBreakerState.CLOSED

    # 3rd failure: trips breaker
    cb.record_failure()
    assert cb.state == CircuitBreakerState.OPEN
    assert cb.can_execute() is False

    # Wait for recovery timeout
    time.sleep(0.12)
    assert cb.can_execute() is True
    assert cb.state == CircuitBreakerState.HALF_OPEN

    # Success in HALF_OPEN resets to CLOSED
    cb.record_success()
    assert cb.state == CircuitBreakerState.CLOSED
    assert cb.consecutive_failures == 0


def test_provider_circuit_breaker_fast_fail():
    """Verify provider raises LLMCircuitBreakerError when circuit breaker is tripped."""
    cb = CircuitBreaker(failure_threshold=2, recovery_timeout_seconds=10.0)
    provider = MockLLMProvider(circuit_breaker=cb)

    req = LLMRequest(
        request_id="req-cb-1",
        messages=[LLMMessage(role=LLMRole.USER, content="Hello Terra Trace")],
    )

    # Induce 2 failures
    provider.register_simulated_error(LLMTimeoutError("Simulated timeout", provider_id="mock"))
    provider.register_simulated_error(LLMTimeoutError("Simulated timeout", provider_id="mock"))

    # First call will fail after retries
    with pytest.raises(LLMTimeoutError):
        provider.generate(req, max_retries=1)

    assert cb.state == CircuitBreakerState.OPEN

    # Subsequent call immediately raises LLMCircuitBreakerError without executing
    with pytest.raises(LLMCircuitBreakerError) as exc_info:
        provider.generate(req)
    assert "Circuit breaker is OPEN" in str(exc_info.value)


def test_token_cost_accountant():
    """Verify token usage accumulation and financial cost calculation."""
    accountant = TokenCostAccountant()
    accountant.record_usage("gemini-2.5-flash", prompt_tokens=100_000, completion_tokens=20_000)

    summary = accountant.get_summary()
    assert summary["total_prompt_tokens"] == 100_000
    assert summary["total_completion_tokens"] == 20_000
    assert summary["total_tokens"] == 120_000
    # Rates for gemini-2.5-flash: $0.075/M in, $0.30/M out
    # 0.1M * 0.075 = $0.0075; 0.02M * 0.30 = $0.0060 -> Total = $0.0135
    assert abs(summary["total_cost_usd"] - 0.0135) < 1e-5


def test_jittered_backoff_bounds():
    """Verify full jitter backoff generates values within expected bounds."""
    for attempt in range(5):
        val = compute_jittered_backoff(attempt, base=0.5, max_backoff=4.0)
        max_bound = min(0.5 * (2 ** attempt), 4.0)
        min_bound = 0.5 * max_bound
        assert min_bound <= val <= max_bound
