# PHASE 17.2.9 — REPORT 05: GEMINI PROVIDER VALIDATION & ZERO-MOCK HONESTY

## 1. Problem Statement (FINDING-GEM-01)

In Phase 17.2.5 and Phase 17.2.7, `packages/providers/llm.py` contained hardcoded mappings to fictitious non-existent model endpoints:
- `gemini-2.5-flash`
- `gemini-2.5-pro`

Google AI Studio and Vertex AI do not have `gemini-2.5-*` models. Sending live API calls to these models resulted in HTTP 404 `NOT_FOUND` errors. Furthermore, deprecation mapping in `packages/providers/llm.py` previously mapped deprecated models (`gemini-1.0-pro`, `gemini-1.5-flash-001`) to these non-existent endpoints.

## 2. Model Routing Remediation

All model definitions in `packages/providers/llm.py` have been aligned strictly to official, active Google Gemini models:

| Task Type | Target Model | Model Status | Rationale |
|---|---|---|---|
| `SYNTHESIS` | `gemini-2.0-flash` | Production Primary | High quality, low latency, primary synthesis |
| `COMPLEX_REASONING` | `gemini-1.5-pro` | Production Reasoning | Deep multi-hop reasoning and critical analysis |
| `CRITIC` | `gemini-1.5-pro` | Production Reasoning | Adversarial critique requiring high reasoning capability |
| `VERIFICATION` | `gemini-2.0-flash` | Production Primary | High precision schema and claim verification |
| `ROUTING` | `gemini-2.0-flash-lite` | Lightweight Fallback | Fast classification and domain intent routing |
| `EXTRACTION` | `gemini-2.0-flash-lite` | Lightweight Fallback | Structured JSON entity and identifier extraction |
| `FALLBACK` | `gemini-2.0-flash-lite` | Lightweight Fallback | Rapid low-cost fallback under transient rate limits |

### Deprecation Redirection:
- `gemini-1.0-pro` $\rightarrow$ `gemini-1.5-flash`
- `gemini-1.5-flash-001` $\rightarrow$ `gemini-1.5-flash`
- `gemini-1.5-flash-latest` $\rightarrow$ `gemini-1.5-flash`
- `gemini-1.5-pro-latest` $\rightarrow$ `gemini-1.5-pro`
- `gemini-pro` $\rightarrow$ `gemini-1.5-flash`

## 3. Zero-Mock Honesty & Production Status

Terra Trace operates under strict zero-mock honesty principles:
- When `GEMINI_API_KEY` (or `TERRA_GEMINI_API_KEY`) is not configured, the system **honestly reports execution mode as `offline_deterministic`** or `is_configured() == False`.
- Mock responses are never passed off as live API completions.
- Live production activation is marked **BLOCKED** until valid credentials are provided in the environment or `.env.local`.

## 4. Test Verification
All 4 tests in `tests/phase17_2_9/test_gemini_provider_repaired.py` pass:
- `test_routing_table_contains_only_real_models`: PASSED (zero 2.5 references)
- `test_deprecation_map_redirects_to_real_models`: PASSED
- `test_model_task_router_all_complexities`: PASSED
- `test_gemini_provider_unconfigured_fails_honestly`: PASSED (`is_configured() == False`)
