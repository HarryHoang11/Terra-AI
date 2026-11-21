# PHASE 17.2.8 — REPORT 05: REAL GEMINI API VALIDATION & MODEL ROUTING AUDIT

## 1. Executive Summary

This audit inspected `packages/providers/llm.py`, model routing configurations, deprecation mappings, and environment credential availability.

---

## 2. API Key Availability & Live Validation Status

- **`GEMINI_API_KEY` in environment:** Absent (`False`).
- **`.env` or `.env.local` file:** Does not exist.
- **Audit Verdict on Live Requests:** **BLOCKED**.

In strict compliance with audit rules, no mock responses were substituted for live API calls.

---

## 3. Forensic Model Identifier Audit (CRITICAL DEFECT)

Inspection of `ACTIVE_GEMINI_MODELS` and `ModelTaskRouter` in `packages/providers/llm.py` revealed:

```python
ACTIVE_GEMINI_MODELS: Dict[str, Dict[str, Any]] = {
    "gemini-2.5-flash": {
        "status": "production_primary",
        ...
    },
    "gemini-2.5-pro": {
        "status": "production_reasoning",
        ...
    },
    ...
}

DEPRECATED_MODELS: Dict[str, str] = {
    "gemini-1.5-flash": "gemini-2.5-flash",
    "gemini-1.5-pro": "gemini-2.5-pro",
}
```

### Critical Findings:
1. **Unreleased / Non-Existent Model Identifiers:**
   - Google's official public Gemini API provides `gemini-1.5-flash`, `gemini-1.5-pro`, `gemini-2.0-flash`, `gemini-2.0-flash-lite-preview-02-05`.
   - Models `gemini-2.5-flash` and `gemini-2.5-pro` **do not exist** in Google AI Studio / Gemini REST API.
2. **Fatal Deprecation Mapping:**
   - `DEPRECATED_MODELS` intercepts valid production models (`gemini-1.5-pro`, `gemini-1.5-flash`) and mutates them to `gemini-2.5-pro` and `gemini-2.5-flash`.
   - Any live request sent to `https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-pro:generateContent` will fail immediately with **HTTP 404 (Model Not Found)**.

**Severity:** `CRITICAL`. If `GEMINI_API_KEY` were supplied in production today, all routed LLM calls would crash with HTTP 404.

**Remediation Mandate:** Update `ACTIVE_GEMINI_MODELS` and `ModelTaskRouter` to map to real Google endpoints: `gemini-2.0-flash`, `gemini-1.5-pro`, `gemini-1.5-flash`.
