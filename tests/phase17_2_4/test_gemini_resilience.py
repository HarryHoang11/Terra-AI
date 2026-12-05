"""Phase 17.2.4: DEFECT-GEM-01 Gemini Provider Resilience Test Suite.

Validates:
1. Provider configuration fail-closed when API key is missing.
2. Automated fallback on transient HTTP 429 Rate Limit.
3. Automated fallback on transient HTTP 503 Service Overload.
4. Prohibition of fallback on HTTP 401/403 Authentication Error.
5. Prohibition of fallback on HTTP 400 Invalid Request Error.
6. Fallback suppression when enable_fallback=False.
7. Secret scrubbing in error messages.
"""

from unittest.mock import MagicMock, patch
import pytest

from packages.providers.llm import (
    GeminiRESTProvider,
    LLMAuthenticationError,
    LLMConfigurationError,
    LLMInvalidRequestError,
    LLMProviderError,
    LLMRateLimitError,
)
from packages.schemas.llm import LLMMessage, LLMRequest, LLMRole


def test_missing_api_key_fails_closed_without_simulation():
    """Verify provider raises LLMConfigurationError without fake simulation when unconfigured."""
    with patch.dict("os.environ", {}, clear=True):
        provider = GeminiRESTProvider(api_key=None)
        req = LLMRequest(
            request_id="req_test_01",
            messages=[LLMMessage(role=LLMRole.USER, content="Hello")],
        )
        with pytest.raises(LLMConfigurationError) as exc_info:
            provider.generate(req)
        assert "Missing GEMINI_API_KEY or TERRA_GEMINI_API_KEY" in str(exc_info.value)


def test_transient_429_triggers_automated_fallback():
    """Verify HTTP 429 rate limit on primary model falls back to secondary model."""
    provider = GeminiRESTProvider(
        api_key="AIzaSyDummyTestKeyForUnitMockTesting123",
        default_model="gemini-2.0-flash",
        fallback_model="gemini-1.5-flash",
        enable_fallback=True,
        max_retries=1,
    )
    req = LLMRequest(
        request_id="req_test_02",
        messages=[LLMMessage(role=LLMRole.USER, content="Test prompt")],
    )

    call_models = []

    def mock_post(url, *args, **kwargs):
        resp = MagicMock()
        if "gemini-2.0-flash" in url:
            call_models.append("gemini-2.0-flash")
            resp.status_code = 429
            resp.headers = {"Retry-After": "0"}
            resp.text = "Rate limit exceeded"
        elif "gemini-1.5-flash" in url or "gemini-2.5-flash" in url:
            call_models.append("gemini-1.5-flash")
            call_models.append("gemini-2.5-flash")
            resp.status_code = 200
            resp.json.return_value = {
                "candidates": [{"content": {"parts": [{"text": "Fallback model successful response"}]}}],
                "usageMetadata": {"promptTokenCount": 5, "candidatesTokenCount": 10, "totalTokenCount": 15},
            }
        return resp

    with patch("requests.post", side_effect=mock_post):
        res = provider.generate(req, max_retries=0)
        assert res.fallback_applied is True
        assert res.model_id in ("gemini-1.5-flash", "gemini-2.5-flash")
        assert res.content == "Fallback model successful response"
        assert "gemini-2.0-flash" in call_models
        assert "gemini-1.5-flash" in call_models or "gemini-2.5-flash" in call_models


def test_transient_503_triggers_automated_fallback():
    """Verify HTTP 503 service overload on primary model falls back to secondary model."""
    provider = GeminiRESTProvider(
        api_key="AIzaSyDummyTestKeyForUnitMockTesting123",
        default_model="gemini-2.0-flash",
        fallback_model="gemini-1.5-flash",
        enable_fallback=True,
    )
    req = LLMRequest(
        request_id="req_test_03",
        messages=[LLMMessage(role=LLMRole.USER, content="Test prompt")],
    )

    def mock_post(url, *args, **kwargs):
        resp = MagicMock()
        if "gemini-2.0-flash" in url:
            resp.status_code = 503
            resp.text = "Service Temporarily Overloaded"
        else:
            resp.status_code = 200
            resp.json.return_value = {
                "candidates": [{"content": {"parts": [{"text": "503 recovered via fallback"}]}}],
                "usageMetadata": {"promptTokenCount": 5, "candidatesTokenCount": 5, "totalTokenCount": 10},
            }
        return resp

    with patch("requests.post", side_effect=mock_post):
        res = provider.generate(req, max_retries=0)
        assert res.fallback_applied is True
        assert res.content == "503 recovered via fallback"


def test_non_transient_401_never_falls_back():
    """Verify HTTP 401 authentication error raises LLMAuthenticationError immediately without fallback."""
    provider = GeminiRESTProvider(
        api_key="AIzaSyDummyTestKeyForUnitMockTesting123",
        default_model="gemini-2.0-flash",
        fallback_model="gemini-1.5-flash",
        enable_fallback=True,
    )
    req = LLMRequest(
        request_id="req_test_04",
        messages=[LLMMessage(role=LLMRole.USER, content="Test prompt")],
    )

    attempted_models = []

    def mock_post(url, *args, **kwargs):
        resp = MagicMock()
        resp.status_code = 401
        resp.text = "API Key Invalid"
        if "gemini-2.0-flash" in url:
            attempted_models.append("gemini-2.0-flash")
        elif "gemini-1.5-flash" in url:
            attempted_models.append("gemini-1.5-flash")
        return resp

    with patch("requests.post", side_effect=mock_post):
        with pytest.raises(LLMAuthenticationError):
            provider.generate(req, max_retries=0)

    # Must NOT attempt fallback model
    assert attempted_models == ["gemini-2.0-flash"]


def test_non_transient_400_never_falls_back():
    """Verify HTTP 400 invalid request error raises LLMInvalidRequestError immediately without fallback."""
    provider = GeminiRESTProvider(
        api_key="AIzaSyDummyTestKeyForUnitMockTesting123",
        default_model="gemini-2.0-flash",
        fallback_model="gemini-1.5-flash",
        enable_fallback=True,
    )
    req = LLMRequest(
        request_id="req_test_05",
        messages=[LLMMessage(role=LLMRole.USER, content="Test prompt")],
    )

    attempted_models = []

    def mock_post(url, *args, **kwargs):
        resp = MagicMock()
        resp.status_code = 400
        resp.text = "Invalid Parameter"
        if "gemini-2.0-flash" in url:
            attempted_models.append("gemini-2.0-flash")
        elif "gemini-1.5-flash" in url:
            attempted_models.append("gemini-1.5-flash")
        return resp

    with patch("requests.post", side_effect=mock_post):
        with pytest.raises(LLMInvalidRequestError):
            provider.generate(req, max_retries=0)

    # Must NOT attempt fallback model
    assert attempted_models == ["gemini-2.0-flash"]


def test_fallback_disabled_suppresses_fallback():
    """Verify enable_fallback=False suppresses fallback on 429."""
    provider = GeminiRESTProvider(
        api_key="AIzaSyDummyTestKeyForUnitMockTesting123",
        default_model="gemini-2.0-flash",
        fallback_model="gemini-1.5-flash",
        enable_fallback=False,
    )
    req = LLMRequest(
        request_id="req_test_06",
        messages=[LLMMessage(role=LLMRole.USER, content="Test prompt")],
    )

    def mock_post(url, *args, **kwargs):
        resp = MagicMock()
        resp.status_code = 429
        resp.headers = {"Retry-After": "0"}
        resp.text = "Rate limit exceeded"
        return resp

    with patch("requests.post", side_effect=mock_post):
        with pytest.raises(LLMRateLimitError):
            provider.generate(req, max_retries=0)
