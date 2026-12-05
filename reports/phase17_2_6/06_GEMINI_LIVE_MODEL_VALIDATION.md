# PHASE 17.2.6 — REPORT 06: GEMINI LIVE MODEL ADAPTER & ENDPOINT VALIDATION

**Target Module:** `terra-trace/packages/providers/llm.py`  
**Configuration Schema:** `terra-trace/packages/schemas/llm.py`  
**Adapter Class:** `GeminiRESTProvider`  
**Evaluation Status:** **REAL_LLM BLOCKED** (Missing Credentials in Sandbox)  
**Auditor Role:** LLM Integration Engineer, Cloud Security Specialist  

---

## 1. Executive Summary

An architectural and security audit of the Gemini LLM adapter framework was conducted in Phase 17.2.6.

### Primary Validation Findings:
1. **Model ID Retirement & Migration:** All retired Google models (`gemini-1.5-flash`, `gemini-1.5-pro`, `gemini-1.0-pro`) are automatically and transparently remapped to current active models (`gemini-2.5-flash`, `gemini-2.5-pro`, `gemini-2.0-flash-lite`) via `resolve_active_model()`.
2. **REST Transport Architecture:** The adapter uses pure REST calls (`requests` with bounded connection/read timeouts) without heavy third-party SDK dependencies.
3. **Fail-Closed Missing Credential Guard:** In the current environment, `GEMINI_API_KEY` and `TERRA_GEMINI_API_KEY` are unset. The provider immediately flags `is_configured() == False` and raises `LLMConfigurationError` without sending unauthenticated requests.
4. **Zero-Simulation Policy:** In strict adherence to Phase 17.2.6 guidelines, **no mock responses were fabricated to claim live integration success**. Real LLM network testing is formally recorded as **BLOCKED**.

---

## 2. Model Catalog & Deprecation Lifecycle

```
+----------------------------------------------------------------------------------------------------------+
|                                    GEMINI MODEL COMPATIBILITY CATALOG                                    |
+--------------------------+-----------------------+--------------------+----------------------------------+
| Model Identifier         | Lifecycle Status      | Target Workload    | Remapping Target (if deprecated) |
+--------------------------+-----------------------+--------------------+----------------------------------+
| gemini-2.5-flash         | **ACTIVE (DEFAULT)**  | Synthesis, General | N/A                              |
| gemini-2.5-pro           | **ACTIVE**            | Adversarial Critic | N/A                              |
| gemini-2.0-flash         | **ACTIVE**            | Multimodal Vision  | N/A                              |
| gemini-2.0-flash-lite    | **ACTIVE (FALLBACK)** | Routing, Extraction| N/A                              |
| gemini-1.5-flash         | **RETIRED**           | Legacy Default     | -> `gemini-2.5-flash`            |
| gemini-1.5-flash-001     | **RETIRED**           | Legacy Pinned      | -> `gemini-2.5-flash`            |
| gemini-1.5-pro           | **RETIRED**           | Legacy Complex     | -> `gemini-2.5-pro`              |
| gemini-1.0-pro           | **RETIRED**           | Deprecated V1      | -> `gemini-2.5-flash`            |
+--------------------------+-----------------------+--------------------+----------------------------------+
```

### Remapping Logic Verification (`packages/providers/llm.py:470-496`):
```python
def resolve_active_model(model_name: str) -> Tuple[str, bool]:
    """Resolves a model identifier to an active version, automatically upgrading retired models."""
    cleaned = (model_name or "").strip().lower()
    if cleaned in RETIRED_MODEL_MIGRATIONS:
        upgraded = RETIRED_MODEL_MIGRATIONS[cleaned]
        logger.warning("Model '%s' is retired; auto-upgraded to '%s'", cleaned, upgraded)
        return upgraded, True
    return cleaned, False
```

---

## 3. Resilience, Circuit Breaker & Fallback Architecture

### 3.1 Dual-Model Fallback Hierarchy
When `enable_fallback=True` is configured, `GeminiRESTProvider` implements automatic tier-2 failover:
1. **Primary Call:** `gemini-2.5-flash` (Timeout: 15.0s, Max Retries: 2).
2. **Transient Failures:** HTTP 429 (Rate Limit), HTTP 503 (Overloaded), or HTTP 504 (Gateway Timeout) trigger exponential backoff with jitter ($t = \text{base} \times 2^{\text{attempt}} + \text{jitter}$).
3. **Automatic Fallback:** If retries on primary fail with a transient error, the adapter automatically invokes `gemini-2.0-flash-lite`.
4. **Non-Transient Failures:** HTTP 400 (Bad Request), HTTP 401/403 (Invalid Key) do **not** trigger fallback; they fail fast immediately to avoid cascading outages.

### 3.2 Secret Scrubbing Invariant
All outgoing request logs and incoming error messages are filtered through `sanitize_provider_error()`:
- Matches API key regexes (`AIzaSy[A-Za-z0-9_-]{33}`).
- Scrubs query parameters (`?key=...` -> `?key=[SCRUBBED]`).
- Scrubs `Authorization: Bearer ...` headers.
- Tested and verified: zero credential leakage in error messages or logs.

---

## 4. Current Environment Status & Release Block

```
+--------------------------------------------------------------------------------+
|                             CREDENTIAL AUDIT STATUS                            |
+--------------------------+--------------------------------+--------------------+
| Environment Variable     | Present in Runtime?            | Status             |
+--------------------------+--------------------------------+--------------------+
| GEMINI_API_KEY           | NO                             | Missing            |
| TERRA_GEMINI_API_KEY     | NO                             | Missing            |
| GEMINI_BASE_URL          | NO (Defaults to Google v1beta) | Default Valid      |
+--------------------------+--------------------------------+--------------------+
```

### Finding:
Because no valid API key is present in the execution sandbox:
- `GeminiRESTProvider.is_configured()` evaluates to `False`.
- Attempting to call `generate()` immediately raises `LLMConfigurationError("Gemini API key is not configured...")`.
- **Release Condition:** Live deployment to staging or production requires injecting a provisioned Google AI Studio API key with access to the `gemini-2.5-flash` model. Until injected, live LLM inference is **BLOCKED**.
