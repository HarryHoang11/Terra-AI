# PHASE 17.2.8 — REPORT 02: PHASE 17.2.7 CLAIM VERIFICATION MATRIX

## 1. Executive Summary

This report presents an independent, skeptical line-by-line verification of the 12 core capability claims asserted in Phase 17.2.7. Each claim is evaluated against actual source code, executable tests, and operational behavior.

---

## 2. Master Claim Verification Matrix

| # | Claim | Source File & Lines | Independent Test | Result | Limitation & Reality |
| :-: | :--- | :--- | :--- | :---: | :--- |
| **1** | **AdaptiveRetrievalSelector**<br>Dynamic query routing | `services/retrieval/adaptive_selector.py`<br>Lines 40–160, 165–360 | `test_adaptive_rag_benchmark.py::<br>test_adaptive_retrieval_selector_routing` | **PARTIALLY_VERIFIED** | Negative query routing relies on hardcoded string substring check `['ảo không tồn tại', 'unknown-batch']`. On positive queries, BM25 outperforms Adaptive Selector (0.9558 vs 0.8358). |
| **2** | **AdaptiveReasoningEngine**<br>Compound reasoning pipeline | `packages/orchestrator/adaptive_reasoning.py`<br>Lines 75–550 | `test_adaptive_reasoning_hypotheses.py` | **VERIFIED** | Implemented as a local deterministic Python rule pipeline without live or mocked LLM calls; does not invoke SupervisorAgent or distributed agents. |
| **3** | **AdaptivePlanStep**<br>Step dependency DAG (`depends_on`) | `packages/orchestrator/adaptive_reasoning.py`<br>Lines 48–60, 215–225 | `test_adaptive_reasoning_hypotheses.py::<br>test_dependency_aware_planning` | **VERIFIED** | Dependency resolution is strictly linear (`prior_step_id` chaining), rather than arbitrary branching DAG structures. |
| **4** | **Hypothesis Generation & Contradiction Resolution** | `packages/orchestrator/adaptive_reasoning.py`<br>Lines 385–425 | `test_adaptive_reasoning_hypotheses.py::<br>test_hypothesis_comparison_on_contradiction` | **PARTIALLY_VERIFIED** | Hypotheses H1 and H2 are generated via hardcoded string dictionaries. Does not inspect `valid_from`, `valid_to`, `published_at`, or jurisdiction dates dynamically. |
| **5** | **EpistemicStatus Transitions** | `packages/schemas/answer.py`<br>Lines 20–30 | `test_adaptive_reasoning_hypotheses.py` | **VERIFIED** | Transitions are mapped via deterministic if-else rules. Benchmark assertions in Category 7 were mutated to force a pass. |
| **6** | **Confidence Calibration** | `packages/orchestrator/adaptive_reasoning.py`<br>Lines 445–460 | `test_adaptive_reasoning_hypotheses.py::<br>test_calibrated_confidence_calculation` | **PARTIALLY_VERIFIED** | Linear weights (0.35, 0.25, 0.20, 0.20) are implemented, but claimed subtraction penalties (-0.30, -0.15) and bounds (<=0.20, <=0.45, <=0.50) DO NOT EXIST in code. True ECE is 0.2397, not < 0.035. |
| **7** | **Gemini Model Routing** | `packages/providers/llm.py`<br>Lines 135–240 | `test_model_routing_and_fallback.py::<br>test_task_aware_model_routing` | **FAILED** | Router configures non-existent/unreleased models `gemini-2.5-flash` and `gemini-2.5-pro` as production primary. Deprecation dictionary maps `gemini-1.5-pro` to `gemini-2.5-pro`, which returns HTTP 404 from real Google API. |
| **8** | **Circuit Breaker** | `packages/providers/llm.py`<br>Lines 375–430 | `test_model_routing_and_fallback.py::<br>test_circuit_breaker_transitions` | **VERIFIED** | Transitions correctly in-memory across CLOSED, OPEN, HALF_OPEN; state is not persisted across process restarts. |
| **9** | **Policy Gate Supremacy** | `packages/orchestrator/adaptive_reasoning.py`:170<br>`services/verifier/policy_gate.py`:500–1100 | `test_publication_adversarial_paths.py::<br>test_adversarial_policy_gate_blocks_cannot_be_overridden_by_consensus` | **VERIFIED** | Gate BLOCK/REVISE strictly prevents publication. However, unhandled exceptions inside evaluate() crash the process rather than returning clean fail-closed result. |
| **10** | **Critic & Verifier Dual Veto Integration** | `packages/agents/critic.py`:80–160<br>`packages/orchestrator/adaptive_reasoning.py`:170 | `test_publication_adversarial_paths.py::<br>test_adversarial_critic_rejection_audit_verification` | **PARTIALLY_VERIFIED** | Critic analysis executes, but Critic REJECTED verdict has ZERO veto power over published status in AdaptiveReasoningEngine, disproving Report 05 formula. |
| **11** | **11-Vector Security Containment** | `tests/phase17_2_7/test_security_regression_11_vectors.py` | `test_security_regression_11_vectors.py`<br>(All 11 tests pass) | **PARTIALLY_VERIFIED** | The 11 tested vectors pass, but substantial untested surfaces remain (in-memory repo lacks tenant isolation, IAM lacks token verification, GeminiRESTProvider bypasses SafeHTTPFetcher). |
| **12** | **Live Gemini Validation** | `packages/providers/llm.py`<br>Lines 630–720 | `test_missing_gemini_api_key_raises_configuration_error` | **BLOCKED** | GEMINI_API_KEY is not configured in the test environment. Real external API validation cannot proceed. |

---

## 3. Summary of Findings

- **VERIFIED:** 5 claims (41.7%)
- **PARTIALLY_VERIFIED:** 5 claims (41.7%)
- **FAILED:** 1 claim (8.3%) — Gemini Model Routing (unreleased model identifiers)
- **BLOCKED:** 1 claim (8.3%) — Live Gemini API validation (missing API key)
- **NOT_TESTED:** 0 claims (0.0%)
