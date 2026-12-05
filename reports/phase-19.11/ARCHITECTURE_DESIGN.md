# TERRA AI — PHASE 19.11 ARCHITECTURE DESIGN

**Target Runtime:** Local `deepseek-r1:8b` (`http://127.0.0.1:11434`, `num_ctx=4096`, `max_concurrency=1`, `max_queue_size=8`, `max_tokens=512`, `timeout=240.0s`, `TERRA_LOCAL_ONLY_LLM=True`)  
**Design Principle:** Extend and connect Terra AI's existing DAG orchestrator, tool registry, `LanguageController`, `DeepSeekReasoningEngine`, `PolicyGateEngine`, `IndependentVerifier`, and `OllamaResourceManager` without rewriting working abstractions or breaking existing Phase 6–19.10 contracts.

---

## 1. End-to-End Phase 19.11 Pipeline

```text
  User Query (VI / EN / Mixed) + Optional Image/Metadata + Tenant/Roles
         │
         ▼
  1. Language & Query Interpretation
     - LanguageController (dominant EN/VI resolution, explicit override, CJK suppression)
     - QueryNormalizer (Lot, GTIN Mod-10, CAS checksum, Station, Negations, Conflicts)
         │
         ▼
  2. TaskDecomposer & PlanValidator (packages/orchestrator/decomposition.py)
     - Classifies complexity (SIMPLE / MODERATE / COMPLEX / UNSUPPORTED)
     - Builds StructuredTaskPlan (task_id, objective, subtasks, dependencies,
       required_inputs, missing_inputs, selected_tools, completion_conditions, risk_level, status)
     - PlanValidator verifies DAG acyclicity (Kahn), tool existence & permissions,
       input satisfaction, completion criteria, & RuntimeSettings bounds
         │
         ▼
  3. IntelligentToolSelector & ToolRegistry (packages/orchestrator/tool_selector.py, tools.py)
     - ToolMetadata (input/output schemas, permissions, risk, timeout, availability, cost)
     - PolicyGateEngine.check_action_policy() pre-authorization (non-bypassable)
     - Output schema validation after execution
         │
         ▼
  4. Resource-Aware Bounded Execution & Recovery (executor.py, failure_classifier.py, replanner.py)
     - Sequentializes LLM steps (max_concurrency=1) vs safe non-LLM retrieval batches
     - Idempotent tool-call cache (prevents duplicate read-only lookups & reuses validated results)
     - Classifies 10 explicit failure modes (Ollama down, model timeout, invalid output,
       network, missing input, permission denial, invalid/conflicting evidence, incomplete)
     - Bounded retries & replanning preserving valid upstream outputs
         │
         ▼
  5. EvidenceVerificationEngine & Domain Rules (packages/orchestrator/evidence_verifier.py)
     - Computes mathematical/exposure checks, identifier preservation (OCR ambiguity),
       QCVN thresholds, supply-chain links, conflicts, temporal freshness
     - Maps strictly by methodology -> VERIFIED / PARTIALLY_VERIFIED / UNVERIFIED /
       CONFLICTING_EVIDENCE / INSUFFICIENT_INFORMATION
     - Paired with IndependentVerifier + non-bypassable PolicyGateEngine
         │
         ▼
  6. OutputQualityController & Auditable Reasoning Artifact (quality_control.py, staging_app.py)
     - Validates completeness, language compliance, logical consistency, JSON validity,
       uncertainty disclosure with bounded retry (max 2)
     - Outputs Verified facts / Reasonable inferences / Assumptions / Unknown info / Next steps
       + auditable artifact (zero private `<think>` leakage)
```

---

## 2. Backward-Compatibility & Security Invariants

1. **Zero Schema / Test Breakage:** `TaskPlan`, `TaskStep`, `BaseTool`, `TaskExecutionEngine`, `AdaptiveReplanner`, `PolicyGateEngine`, and `IndependentVerifier` preserve all existing required attributes/signatures; `TaskStep.timeout_seconds` expands upper bound `le=300.0` (keeping `default=10.0`) and `TaskPlan.max_duration_seconds` expands `le=600.0` (keeping `default=30.0`) solely to permit local `240s` DeepSeek steps cleanly.
2. **Policy Gate & Tenant Supremacy:** Neither `TaskDecomposer`, `IntelligentToolSelector`, `DeepSeekReasoningEngine`, nor `AdaptiveReplanner` can bypass `PolicyGateEngine.check_action_policy()`, `PolicyGateEngine.evaluate()`, `IndependentVerifier`, or `tenant_id` scoping.
3. **Hardware Memory Safety:** Parallel thread execution inside `TaskExecutionEngine` and `OllamaResourceManager` never increases `ollama_max_concurrency` above `1`; queue wait vs inference latency are measured separately and prompt budgets stay clipped inside `max_context_tokens=4096`.
4. **Epistemic Integrity:** Raw/ambiguous OCR identifiers stay `ReviewStatus.RAW`, ungrounded inferences stay in `WORKING`/`QUARANTINE` memory, and unverified answers are explicitly labeled (`UNVERIFIED` / `INSUFFICIENT_INFORMATION`) rather than fabricated.
