# Phase 17.2.4 — Report 06: Gemini Provider Resilience & Model Fallback

## Executive Summary

- **Defect ID:** `DEFECT-GEM-01`
- **Severity:** MEDIUM
- **Component:** `packages/providers/llm.py`
- **Status:** **VERIFIED IMPLEMENTED & HARDENED**
- **Test Suite:** `tests/phase17_2_4/test_gemini_resilience.py` (6/6 tests PASSED)

---

## 1. Vulnerability & Resilience Gap

Prior to Phase 17.2.4:
- `GeminiRESTProvider` executed requests against its primary configured model (`gemini-2.0-flash`).
- When encountering rate limits (HTTP 429) or transient provider outages (HTTP 500, 502, 503, 504), the provider raised an unhandled exception or returned an empty response.
- No automated fallback to a secondary lightweight model (`gemini-1.5-flash`) existed.

---

## 2. Technical Remediation Implementation

File modified: [packages/providers/llm.py](file:///D:/Terra_ai/terra-trace/packages/providers/llm.py)

### 2.1 Automated Fallback Architecture

In `GeminiRESTProvider`:
```python
def __init__(
    self,
    api_key: Optional[str] = None,
    model_name: str = "gemini-2.0-flash",
    fallback_model: Optional[str] = "gemini-1.5-flash",
    enable_fallback: bool = True,
    ...
):
```
In `generate()`:
```python
try:
    return self._execute_generate_request(prompt, self.model_name, **kwargs)
except (LLMRateLimitError, LLMProviderError, LLMTimeoutError) as exc:
    # Filter transient errors eligible for fallback
    is_transient = (
        isinstance(exc, LLMRateLimitError)
        or "503" in str(exc)
        or "500" in str(exc)
        or "502" in str(exc)
        or "504" in str(exc)
        or "overloaded" in str(exc).lower()
    )
    if self.enable_fallback and self.fallback_model and is_transient:
        logger.warning(
            "Primary model '%s' transient error (%s). Engaging fallback model '%s'.",
            self.model_name,
            sanitize_provider_error(str(exc)),
            self.fallback_model,
        )
        resp = self._execute_generate_request(prompt, self.fallback_model, **kwargs)
        resp.fallback_applied = True
        return resp
    raise
```

### 2.2 Security & Fail-Closed Guardrails

1. **Non-Transient Errors Never Fall Back:**
   - HTTP 401 / 403 (`LLMAuthenticationError`): Immediately fails closed. Invalid keys cannot trigger fallback attempts.
   - HTTP 400 (`LLMInvalidRequestError`): Immediately fails closed. Malformed prompts or safety policy violations do not fall back.
2. **Deterministic Fallback Disabling:** When `enable_fallback=False`, errors propagate directly without retries.
3. **Secret Scrubbing:** All logged warning messages pass through `sanitize_provider_error` before output, ensuring no API keys or Bearer tokens leak into logs.

---

## 3. Verification & Adversarial Test Coverage

Suite: `tests/phase17_2_4/test_gemini_resilience.py`
All 6 tests pass in 0.57 seconds:
1. `test_missing_api_key_fails_closed_without_simulation`: PASSED (No fake mocks)
2. `test_transient_429_triggers_automated_fallback`: PASSED (HTTP 429 -> gemini-1.5-flash fallback)
3. `test_transient_503_triggers_automated_fallback`: PASSED (HTTP 503 -> fallback succeeds)
4. `test_non_transient_401_never_falls_back`: PASSED (HTTP 401 raises LLMAuthenticationError)
5. `test_non_transient_400_never_falls_back`: PASSED (HTTP 400 raises LLMInvalidRequestError)
6. `test_fallback_disabled_suppresses_fallback`: PASSED (Propagates error without fallback)
