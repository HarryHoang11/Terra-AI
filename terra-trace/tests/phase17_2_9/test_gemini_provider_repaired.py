"""
tests/phase17_2_9/test_gemini_provider_repaired.py
Phase 17.2.9 Gemini Provider Repair & Zero-Mock Honesty Test Suite.

Verifies:
1. Routing table points strictly to valid real Gemini models:
   - gemini-2.0-flash
   - gemini-1.5-pro
   - gemini-1.5-flash
   - gemini-2.0-flash-lite
2. Non-existent models (gemini-2.5-flash, gemini-2.5-pro) are removed from active router.
3. Deprecation mapping correctly redirects deprecated or invalid identifiers to live targets.
4. ModelTaskRouter correctly routes all TaskType enum values.
5. Zero-mock honesty: When GEMINI_API_KEY is not set or invalid, live calls are honestly reported as unavailable.
"""

import os
import pytest

from packages.providers.llm import (
    ModelTaskRouter,
    TaskType,
    DEPRECATED_MODELS,
    ACTIVE_GEMINI_MODELS,
    GeminiRESTProvider,
)


def test_routing_table_contains_only_real_models():
    """Verify all routed targets are existing, valid Google Gemini models."""
    valid_known_models = set(ACTIVE_GEMINI_MODELS.keys())

    for task_type in TaskType:
        target = ModelTaskRouter.route(task_type)
        assert target in valid_known_models, f"Task {task_type} routed to invalid model: {target}"
        # Assert non-existent 2.5 models are NEVER routed
        assert "2.5" not in target, f"Illegal non-existent model returned: {target}"


def test_deprecation_map_redirects_to_real_models():
    """Verify deprecated model strings redirect to real, supported models."""
    for deprecated_name, mapped_target in DEPRECATED_MODELS.items():
        assert mapped_target in ACTIVE_GEMINI_MODELS, (
            f"Deprecated alias {deprecated_name} points to unsupported model {mapped_target}"
        )
        assert "2.5" not in mapped_target


def test_model_task_router_all_complexities():
    """Verify each task type has an intentional, validated mapping."""
    assert ModelTaskRouter.route(TaskType.SYNTHESIS) == "gemini-2.0-flash"
    assert ModelTaskRouter.route(TaskType.COMPLEX_REASONING) == "gemini-1.5-pro"
    assert ModelTaskRouter.route(TaskType.ROUTING) == "gemini-2.0-flash-lite"
    assert ModelTaskRouter.route(TaskType.EXTRACTION) == "gemini-2.0-flash-lite"
    assert ModelTaskRouter.route(TaskType.CRITIC) == "gemini-1.5-pro"
    assert ModelTaskRouter.route(TaskType.VERIFICATION) == "gemini-2.0-flash"


def test_gemini_provider_unconfigured_fails_honestly():
    """Verify that when no API key is provided, the provider reports is_configured() is False."""
    original_key = os.environ.get("GEMINI_API_KEY")
    try:
        os.environ.pop("GEMINI_API_KEY", None)
        os.environ.pop("TERRA_GEMINI_API_KEY", None)
        provider = GeminiRESTProvider(api_key="")
        assert provider.is_configured() is False
    finally:
        if original_key is not None:
            os.environ["GEMINI_API_KEY"] = original_key
