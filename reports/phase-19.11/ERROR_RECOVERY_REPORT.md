# TERRA AI — PHASE 19.11 ERROR RECOVERY & REPLANNING REPORT

**Components Covered:**  
- [failure_classifier.py](file:///D:/Terra_ai/terra-trace/packages/orchestrator/failure_classifier.py) (`FailureCategory`, `RecoveryAction`, `FailureClassifier`)  
- [replanner.py](file:///D:/Terra_ai/terra-trace/packages/orchestrator/replanner.py) (`AdaptiveReplanner`)  
- [executor.py](file:///D:/Terra_ai/terra-trace/packages/orchestrator/executor.py) (`TaskExecutionEngine`)  
- [reasoning_engine.py](file:///D:/Terra_ai/terra-trace/packages/orchestrator/reasoning_engine.py) (`DeepSeekReasoningEngine.solve`)

---

## 1. Failure Classification Matrix (`FailureClassifier`)

Phase 19.11 expands `FailureClassifier` to distinguish every operational, AI, security, and evidence failure condition cleanly:

| Failure Mode | `FailureCategory` | `RecoveryAction` | Safe to Retry/Replan? |
|---|---|---|---|
| Audit / Crypto / SSRF / PolicyGate / Elevation | `CRITICAL_SECURITY_OR_AUDIT` | `FAIL` | Never (`is_security_violation=True`) |
| RBAC / Missing Caller Permission | `PERMISSION_DENIED` | `FAIL` | Never (fail-closed) |
| Local Ollama Daemon / Model Missing | `OLLAMA_UNAVAILABLE` | `FAIL` | Never silent cloud fallback; preserves gathered evidence |
| Local Model Timeout | `MODEL_TIMEOUT` | `RETRY` -> `FAIL` | Bounded by `max_retries`; halts cleanly on exhaustion |
| Invalid / Unparseable Model JSON or `<think>` Exhaustion | `INVALID_MODEL_OUTPUT` | `REPLAN` | Bounded repair/strict JSON step (`max_replans`) |
| Transient Socket / Tool Timeout | `TRANSIENT_RETRYABLE` | `RETRY` -> `FAIL` | Only if `is_idempotent=True` and within `max_retries` |
| Missing Required Input (without OCR fix) | `MISSING_INPUT` | `CLARIFICATION_REQUIRED` | Halts cleanly without guessing |
| Missing/Invalid Lot Recoverable from Upstream OCR | `INPUT_CORRECTABLE` | `REPLAN` | Bounded replacement using OCR extraction |
| Empty Primary Retrieval | `INSUFFICIENT_EVIDENCE` | `REPLAN` | Fallback `rag_retrieval` -> `hybrid_retrieval` with fingerprint dedup |
| Conflicting Retrieved Evidence | `CONFLICTING_EVIDENCE` | `FAIL` | Halts synthesis; abstains safely |
| Expired / `RAW` / `REJECTED` Only Evidence | `INVALID_EVIDENCE` | `FAIL` | Preserves diagnostic without promotion |
| Incomplete / Schema-Invalid Step Output | `INCOMPLETE_EXECUTION` | `FAIL` | Fails closed without fabricating completion |

---

## 2. Idempotency, State Preservation & Loop Prevention

- **Non-Idempotent Side-Effect Protection:** Both `TaskExecutionEngine._execute_single_step()` and `FailureClassifier` verify `getattr(tool, "is_idempotent", True)`; non-idempotent tools never retry or replan on uncertain failures.
- **Evidence Preservation on Local Model Failure:** When `deepseek-r1:8b` is unavailable or times out during synthesis after evidence retrieval succeeded, `DeepSeekReasoningEngine.solve()` preserves all retrieved `EvidenceRecord` citations, logs `error_history`, sets `status="partial"`, `verification_state=UNVERIFIED`, `can_publish=False`, and avoids invoking redundant QC retries (`circuit_breaker` fast-fail respected).
- **In-Plan Deduplication & Loop Prevention:** `AdaptiveReplanner` hashes candidate replacement steps (`attempted_fingerprints`) to prevent cycle repeats, purges stale failed-step evidence while retaining upstream valid step outputs, and `TaskExecutionEngine` maintains an in-plan idempotent `IntermediateResultCache` eliminating redundant duplicate tool invocations.
