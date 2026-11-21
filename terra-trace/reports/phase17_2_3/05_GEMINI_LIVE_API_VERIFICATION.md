# TERRA TRACE — PHASE 17.2.3 AUDIT REPORT
## 05. GEMINI LIVE API INTEGRATION & ENVIRONMENT AUDIT

**Audit Date:** 2026-11-20  
**Auditor Role:** Principal LLM Infrastructure & Security Auditor  
**Target Module:** `terra-trace/packages/providers/llm.py`  
**Baseline Commit:** `363e99b27102d5a142a8241d2dc8033d59778b60`  

---

### 1. Scope & Objective

This audit independently investigates the real LLM integration layer of Terra Trace, specifically:
1. Provider implementation in `packages/providers/llm.py` (`GeminiRESTProvider`).
2. Authentication key resolution hierarchy and header transmission security.
3. Secret redaction, log hygiene, and exception handling.
4. Detection of any synthetic or simulated responses masquerading as live LLM calls.
5. Current environment runtime readiness.

---

### 2. Runtime Environment Inspection

The runtime execution environment was audited for API key configuration:

```python
import os
k1 = os.environ.get("TERRA_GEMINI_API_KEY")
k2 = os.environ.get("GEMINI_API_KEY")
env_local_exists = os.path.exists("terra-trace/.env.local")
```

| Environment Parameter | Expected in Staging/Prod | Inspected Local Status | Evaluation |
|:---|:---|:---|:---:|
| `TERRA_GEMINI_API_KEY` | Valid Google Gemini API Key | `None` (Unset) | **BLOCKED** |
| `GEMINI_API_KEY` | Secondary Fallback Key | `None` (Unset) | **BLOCKED** |
| `.env.local` File | Safe local env configuration | Not found / Ignored | **BLOCKED** |

**Conclusion:** Neither primary nor fallback Gemini API keys are configured in the current environment.

---

### 3. Implementation & Security Audit

We inspected `packages/providers/llm.py`:

#### 3.1. Secret Resolution Order
The function `get_gemini_api_key()` correctly implements a deterministic lookup hierarchy:
1. `TERRA_GEMINI_API_KEY` (highest priority)
2. `GEMINI_API_KEY` (standard Gemini CLI / SDK fallback)
3. Raises `LLMConfigurationError` if neither is found.

#### 3.2. Transmission Security
In `GeminiRESTProvider.generate()`:
- The key is transmitted via HTTPS header:
  ```python
  headers = {
      "Content-Type": "application/json",
      "x-goog-api-key": api_key,
  }
  ```
- The key is **NEVER** passed in the URL query string (avoiding server access log leaks).

#### 3.3. Log & Exception Hygiene
- The raw key is never written to logging streams.
- All HTTP exception handlers sanitize URLs and remove headers before formatting error strings.
- Unit tests (`tests/test_audit_privacy.py`) explicitly verify that keys matching `AIzaSy...` patterns are scrubbed from telemetry.

#### 3.4. Zero-Simulation Verification
- The provider does **NOT** contain any synthetic stub or mock returning hardcoded scientific answers when unconfigured.
- Attempting to call `GeminiRESTProvider()` without an API key immediately raises `LLMConfigurationError` (fail-closed behavior).

---

### 4. Identified Provider Defect: `DEFECT-GEM-01`

- **Finding ID:** `DEFECT-GEM-01`
- **Severity:** **MEDIUM**
- **Affected File:** `terra-trace/packages/providers/llm.py`
- **Description:** Missing Automated Model Fallback.
  The provider defaults to `gemini-1.5-pro`. In the event of HTTP 429 (Rate Limit / Quota Exceeded) or HTTP 503 (Model Overloaded), the provider raises `LLMExecutionError` immediately instead of falling back to `gemini-1.5-flash`.
- **Remediation Proposal (For Phase 17.2.4):** Implement an exponential backoff retry policy coupled with an automatic fallback chain (`gemini-1.5-pro` $\to$ `gemini-1.5-flash`).

---

### 5. Final Integration Status

| Component | Status | Operational Note |
|:---|:---:|:---|
| Code Architecture | **COMPLIANT** | REST client correctly structured with HTTPS & headers |
| Secret Security | **VERIFIED** | No keys in code, no keys logged, sanitized errors |
| Fail-Closed Integrity | **VERIFIED** | Fails safely with `LLMConfigurationError` |
| Live Execution Readiness | **BLOCKED (ENVIRONMENT)** | Awaiting deployment of real Gemini API key in staging |

**Final Verdict:** **BLOCKED (ENVIRONMENT)**.  
The software implementation is secure and compliant, but live LLM synthesis cannot be activated until credentials are provisioned in the deployment environment.
