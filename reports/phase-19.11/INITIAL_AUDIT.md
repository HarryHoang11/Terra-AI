# TERRA AI — PHASE 19.11 INITIAL ARCHITECTURE AUDIT

**Audit Date:** 2026-12-01  
**Workspace:** `D:\Terra_ai\terra-trace` (Authoritative Git Root: `D:\Terra_ai`, Branch: `main`, HEAD: `ba2e223058bf5be705ae2fc2acc6827aec9d32f5`)  
**Previous Phase:** Phase 19.10 — Local DeepSeek Integration (`deepseek-r1:8b` via `http://127.0.0.1:11434`)  
**Baseline Evidence:**  
- [01_baseline_git_audit.txt](file:///D:/Terra_ai/terra-trace/reports/phase-19.11/evidence/01_baseline_git_audit.txt) (`STAGED_COUNT: 9`, preserved intact)  
- [02_baseline_pre_edit_pytest.log](file:///D:/Terra_ai/terra-trace/reports/phase-19.11/evidence/02_baseline_pre_edit_pytest.log) (`74 passed in 2.82s` across Phase 6 / 11B / 11C / 19.10 core suites)

---

## 1. Local AI Runtime & Existing Phase 19.10 State

- **Ollama Runtime:** Active daemon checked via `ollama list` / `ollama ps`, with local model `deepseek-r1:8b` (`5.2 GB`, `Q4_K_M`, `qwen3` family). Cloud tag `glm-5.3-flash:cloud` is also listed in daemon and strictly blocked by `validate_local_model_name(..., local_only=True)`.
- **Phase 19.10 Configuration Preserved ([settings.py](file:///D:/Terra_ai/terra-trace/packages/config/settings.py#L134-L147)):** `llm_provider="ollama"`, `ollama_base_url="http://127.0.0.1:11434"`, `ollama_model="deepseek-r1:8b"`, `ollama_num_ctx=4096`, `ollama_max_concurrency=1`, `ollama_max_queue_size=8`, `ollama_max_tokens=512`, `ollama_timeout_seconds=240.0`, `default_language="vi"`, `local_only_llm=True`.

---

## 2. Answers to the 12 Mandatory Architecture Audit Questions

1. **Where does request interpretation happen?**  
   - Identifier & domain extraction happens in `QueryNormalizer.normalize()` ([query_normalizer.py](file:///D:/Terra_ai/terra-trace/packages/agents/query_normalizer.py)), enforcing GTIN Mod-10 and CAS checksums, negation exclusion, and synonym expansion.  
   - Intent/route classification happens in `CompoundAISystem._default_classify_route()` / `llm_classify_route()` ([compound_system.py](file:///D:/Terra_ai/terra-trace/packages/orchestrator/compound_system.py#L303-L459)) and `SupervisorAgent.decompose_query()` ([supervisor.py](file:///D:/Terra_ai/terra-trace/packages/agents/supervisor.py#L79-L162)).  
   - Language target resolution happens in `LanguageController.resolve_target_language()` ([language_controller.py](file:///D:/Terra_ai/terra-trace/packages/orchestrator/language_controller.py#L169-L251)).
2. **How are tasks classified?**  
   - `CompoundAISystem` classifies `RouterInputEnvelope` into `RouteType` (`PRODUCT_RECALL_TOOLS`, `VISION`, `GEO_TOOLS`, `FAST_LLM`), `RouterIntent`, and `RiskLevel`.  
   - `SupervisorAgent` assigns `DomainID` lists (`PRODUCT`, `ENVIRONMENT`, `SUBSTANCE`, `HEALTH`) and `WorkflowTopology` (`SINGLE`, `SEQUENTIAL`, `PARALLEL`).  
   - **Gap:** `DeepSeekReasoningEngine.reason()` has no complexity classifier (simple vs complex vs unsupported) or structured decomposition prior to LLM generation.
3. **Does the planner currently produce a structured plan?**  
   - Yes, `TaskPlanner.create_plan()` ([planner.py](file:///D:/Terra_ai/terra-trace/packages/orchestrator/planner.py#L124-L557)) constructs a validated `TaskPlan` DAG ([plan.py](file:///D:/Terra_ai/terra-trace/packages/schemas/plan.py#L84-L186)) with `plan_id`, `goal`, `steps` (`TaskStep`), Kahn's cycle detection, and topological stage partitioning.  
   - **Critical Gaps:**  
     - Plans are static route templates (`_build_product_recall_steps`, etc.) without explicit `task_id`/`objective`/`subtasks`/`required_inputs`/`missing_inputs`/`selected_tools`/`completion_conditions`/`risk_level` fields or impossible-task detection.  
     - `TaskStep.timeout_seconds` is bounded at `le=60.0` (`default=10.0`) and `TaskPlan.max_duration_seconds` at `le=120.0` (`default=30.0`), incompatible with local `deepseek-r1:8b` inference latencies (`60–180s` per step at `1.58–4.21 tok/s`).  
     - `TaskPlanner.create_plan_with_llm()` sends an unguided prompt lacking `LanguageController`, permission pre-checks, or missing-input checks.
4. **How does the executor execute multiple steps?**  
   - `TaskExecutionEngine.execute_plan()` ([executor.py](file:///D:/Terra_ai/terra-trace/packages/orchestrator/executor.py#L89-L393)) polls `plan.get_ready_steps()`, submits ready batches to a `ThreadPoolExecutor(max_workers=4)` with deep-copied context snapshots, merges outputs/evidence deterministically, applies failure classification + adaptive replanning, and cascades `BLOCKED` on non-recoverable failure.  
   - **Gap:** `TaskExecutionEngine` does not isolate/serialize LLM-backed steps for `ollama_max_concurrency=1` and has no context token budget tracking or bounded planning iteration counter.
5. **How are tools selected?**  
   - Statically per route in `TaskPlanner`, hardcoded per `DomainAgent._run_task()`, or via compact catalog prompt inside `DeepSeekReasoningEngine`.  
   - **Gap:** `BaseTool` ([tools.py](file:///D:/Terra_ai/terra-trace/packages/orchestrator/tools.py#L70-L81)) lacks `output_schema`, `required_permissions`, `risk_classification`, `default_timeout_seconds`, live `check_availability()`, and `expected_output_type`. There is no capability/permission/cost/risk-aware `ToolSelector`, nor post-execution output validation. Also note naming skew: `ToolRegistry` registers `"web_fetcher"` while `ALLOWLISTED_TOOLS` lists `"web_search_fetcher"` (worked around only inside `DeepSeekToolAdapter`).
6. **How are tool permissions checked?**  
   - `PolicyGateEngine.check_action_policy()` ([policy_gate.py](file:///D:/Terra_ai/terra-trace/services/verifier/policy_gate.py#L89-L242)) validates tool registry membership, prohibited shell/OS tokens, allowlist membership, `DomainRegistry.is_tool_allowed()`, anti-elevation flags, dangerous argument strings, and SSRF URLs. Domain agents add capability scoping via `AgentToolRegistry` ([registry.py](file:///D:/Terra_ai/terra-trace/packages/agents/registry.py#L30-L74)).  
   - **Gap:** No uniform pre-planning permission check binding caller `user_roles` to tool `required_permissions`.
7. **How are errors propagated?**  
   - Tools return `ToolResult(success=False, is_transient_error=...)`; `FailureClassifier.classify()` ([failure_classifier.py](file:///D:/Terra_ai/terra-trace/packages/orchestrator/failure_classifier.py#L69-L261)) maps errors to `FailureCategory` & `RecoveryAction`; `OllamaProvider` raises typed `LLMProviderError` subclasses (`LLMTimeoutError`, `LLMModelUnavailableError`, `LLMResourceExhaustedError`, `LLMOutputValidationError`).  
   - **Gap:** `FailureClassifier` does not yet explicitly distinguish `Ollama unavailable`, `Model timeout`, `Invalid model output`, `Permission denial`, `Invalid retrieved evidence`, `Conflicting evidence`, or `Incomplete execution`.
8. **Can the system retry or re-plan?**  
   - Yes: `TaskExecutionEngine` retries transient idempotent failures up to `step.max_retries`; `AdaptiveReplanner` ([replanner.py](file:///D:/Terra_ai/terra-trace/packages/orchestrator/replanner.py#L30-L270)) performs bounded DAG replacement (`max_replans=2`) with fingerprint loop detection and failed-evidence purging; `AdaptiveReasoningEngine` ([adaptive_reasoning.py](file:///D:/Terra_ai/terra-trace/packages/orchestrator/adaptive_reasoning.py#L170-L183)) broadens retrieval filters on empty evidence.  
   - **Gap:** `AdaptiveReplanner._generate_default_replacements()` covers only OCR-lot recovery and repeating `rag_retrieval`, lacking fallback from `rag_retrieval -> hybrid_retrieval`, LLM output schema retry, clarification escalation on missing required inputs, and verification-driven replanning.
9. **How is evidence connected to generated answers?**  
   - `GroundedAnswer` ([answer.py](file:///D:/Terra_ai/terra-trace/packages/schemas/answer.py#L75-L153)) links `SynthesizedClaim.evidence_ids` and `GroundedCitation` to `EvidenceRecord` IDs checked by `PolicyGateEngine` and `IndependentVerifier` ([independent_verifier.py](file:///D:/Terra_ai/terra-trace/services/verifier/independent_verifier.py)).  
   - **Gap:** `DeepSeekReasoningEngine.reason()` returns `ReasoningExecutionResult` detached from `EvidenceVerification`, `OutputQualityController`, `PolicyGateEngine.evaluate()`, and `GroundedAnswer`. Conversely, deterministic synthesizers (`_default_synthesis_handler`, `GroundedSynthesizer`) bypass nuanced `VerificationState` taxonomy (`VERIFIED`, `PARTIALLY_VERIFIED`, `UNVERIFIED`, `CONFLICTING_EVIDENCE`, `INSUFFICIENT_INFORMATION`).
10. **How are intermediate results stored?**  
    - Ephemeral dicts in `TaskExecutionEngine`, `AgentExecutionContext`, and `GroundedKnowledgeMemory` ([grounded_memory.py](file:///D:/Terra_ai/terra-trace/packages/memory/grounded_memory.py)) separating `WORKING`, `QUARANTINE`, and `VERIFIED_LONG_TERM`.  
    - **Gap:** Validated intermediate tool/retrieval results are not cached or reused across identical steps or retries.
11. **How are duplicate tool executions prevented?**  
    - `DeepSeekReasoningEngine` deduplicates identical calls within one loop (`seen_calls`); `AdaptiveReplanner` tracks `attempted_fingerprints`.  
    - **Gap:** `TaskExecutionEngine` has no idempotent tool-call cache (e.g., parallel branches issuing identical read-only lookups re-execute against DB/HTTP).
12. **How does the system detect incomplete results?**  
    - `IndependentVerifier` evaluates 7 criteria -> `VerificationOutcome` (`PASS`, `FAIL`, `INSUFFICIENT_EVIDENCE`, `ERROR`), and `CriticAgent` flags unsupported claims/overconfidence.  
    - **Gap:** No unified `OutputQualityController` validating completeness vs plan `completion_conditions`, logical consistency, missing fields, structured separation of `Verified facts / Reasonable inferences / Assumptions / Unknown information / Next steps`, and bounded output retries. Also `OllamaResourceManager` does not separate queue wait time from inference time in telemetry, and `staging_app.py` only exposes `/api/v1/verify` (no general reasoning endpoint).
