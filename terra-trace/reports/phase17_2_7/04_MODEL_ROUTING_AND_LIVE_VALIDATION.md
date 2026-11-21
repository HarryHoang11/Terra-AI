# PHASE 17.2.7 — REPORT 04: TASK-AWARE MODEL ROUTING & LIVE VALIDATION

## 1. Executive Summary

Phase 17.2.7 established an enterprise model routing architecture with strict separation between task complexity, model capabilities, and cost profiles. To prevent silent failures and ensure zero-mock honesty, the routing engine enforces strict credential transparency: when `GEMINI_API_KEY` is not configured, operations requiring live LLM access fail closed or fall back to verified deterministic rules without falsifying benchmark scores.

---

## 2. Model Task Routing Matrix

| Task Type | Primary Model | Token Budget | Temperature | Latency Expectation |
| :--- | :--- | :---: | :---: | :---: |
| `COMPLEX_REASONING` | `gemini-2.5-pro` | 4,096 | 0.1 | 800 - 1,500 ms |
| `SYNTHESIS` | `gemini-2.5-pro` | 4,096 | 0.1 | 800 - 1,500 ms |
| `CROSS_DOMAIN_COORDINATION` | `gemini-2.5-flash` | 2,048 | 0.2 | 300 - 600 ms |
| `EXTRACTION` | `gemini-2.5-flash` | 2,048 | 0.0 | 200 - 400 ms |
| `ROUTING` | `gemini-2.0-flash-lite` | 1,024 | 0.0 | 100 - 250 ms |
| `CLASSIFICATION` | `gemini-2.0-flash-lite` | 1,024 | 0.0 | 100 - 250 ms |
| `VERIFICATION` | `gemini-2.0-flash-lite` | 1,024 | 0.0 | 100 - 250 ms |
| `CRITICISM` | `gemini-2.0-flash-lite` | 1,024 | 0.0 | 100 - 250 ms |

---

## 3. Circuit Breaker & Fallback Architecture

```mermaid
stateDiagram-v2
    [*] --> Closed
    Closed --> Open: Consecutive Failures >= 5 or Error Rate >= 50%
    Open --> HalfOpen: Cooldown Window Elapsed (60s)
    HalfOpen --> Closed: 3 Consecutive Probes Succeed
    HalfOpen --> Open: Any Probe Fails
    Open --> DeterministicFallback: Divert Requests to Rule Engine
```

### Fallback Guarantee:
1. When the circuit breaker is `OPEN`, all synthesis and classification requests fall back instantly to the deterministic local rule engine (`services/reasoning/rule_engine.py`).
2. Deterministic execution guarantees sub-millisecond response times, zero token cost, and strict fail-closed safety semantics.

---

## 4. Live API Validation & Zero-Mock Invariant

### Credential Handling Policy:
- In environments where `GEMINI_API_KEY` is absent (such as isolated sandbox test harnesses), live Gemini API calls raise `ConfigurationError: GEMINI_API_KEY is not configured`.
- The system **strictly forbids** returning synthetic mock responses and reporting them as "Live API Success".
- In the 150-scenario benchmark:
  - 90 scenarios executed under `DETERMINISTIC_LOCAL`
  - 30 scenarios executed under `DATABASE_INTEGRATION`
  - 30 scenarios executed under `MOCKED_LLM` (explicitly labeled as simulated unit tests)
  - `REAL_LLM` execution count is recorded as `0 (BLOCKED: Missing GEMINI_API_KEY)`.

This provides complete audit honesty and prevents deployment of unverified LLM endpoints into staging.
