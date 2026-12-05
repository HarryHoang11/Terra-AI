# TERRA AI — PHASE 19.11 PLANNING ENGINE REPORT

**Components Covered:**  
- [decomposition.py](file:///D:/Terra_ai/terra-trace/packages/orchestrator/decomposition.py) (`TaskDecomposer`, `PlanValidator`, `PlanValidationError`)  
- [planner.py](file:///D:/Terra_ai/terra-trace/packages/orchestrator/planner.py) (`TaskPlanner`, `ALLOWLISTED_TOOLS`)  
- [plan.py](file:///D:/Terra_ai/terra-trace/packages/schemas/plan.py) (`TaskStep`, `TaskPlan`, `StepType`, `PlanStatus`)  
- [reasoning.py](file:///D:/Terra_ai/terra-trace/packages/schemas/reasoning.py) (`StructuredTaskPlan`, `SubtaskSpec`, `TaskComplexity`, `RiskTier`)  
- [settings.py](file:///D:/Terra_ai/terra-trace/packages/config/settings.py) (`RuntimeSettings`)

---

## 1. Structured Task Decomposition Capabilities

`TaskDecomposer.decompose()` transforms arbitrary user requests into typed `StructuredTaskPlan` instances containing every required contract field: `task_id`, `objective`, `subtasks`, `dependencies`, `required_inputs`, `missing_inputs`, `selected_tools`, `completion_conditions`, `risk_level`, and `status`.

- **Complexity Classification (`TaskComplexity`):** Classifies incoming queries as `SIMPLE`, `MODERATE`, `COMPLEX`, or `UNSUPPORTED`.
- **Recall Incident Decomposition Example:** `"Analyze a product recall incident for lot LOT-9988 and identify affected product batches"` produces ordered, dependency-linked subtasks:
  1. `sub_2_recall_retrieve` (`StepType.RETRIEVAL`, `rag_retrieval`)
  2. `sub_4_validate_evidence` (`StepType.VERIFICATION`, evidence & identifier audit)
  3. `sub_5_synthesize_report` (`StepType.SYNTHESIS`, `requires_llm=True`, `allow_parallel=False`, `timeout_seconds=300.0`)
  4. `sub_6_policy_gate` (`StepType.POLICY_GATE`, `policy_check`)
- **Missing Inputs & Unsupported Requests:** Under-specified recall prompts lacking lot/barcode/product identifiers transition to `PlanStatus.CLARIFICATION_REQUIRED` with explicit `missing_inputs=["lot_or_barcode"]`, while prompt-injection or impossible requests transition fail-closed to `PlanStatus.BLOCKED` (`TaskComplexity.UNSUPPORTED`).

---

## 2. Dependency-Aware Planning & Hardware Serialization

- `PlanValidator.validate()` verifies all 7 pre-execution invariants:
  1. Non-empty `objective`.
  2. Defined `completion_conditions` (at plan level and per-subtask `completion_condition`).
  3. Unique `subtask_id` values and valid dependency targets (no dangling or self references).
  4. Zero cycles via Kahn's topological sort algorithm.
  5. No unresolved `missing_inputs` in executable plans and no unsupported subtasks.
  6. Every selected tool exists in `ToolRegistry` and passes both RBAC permission matching and `PolicyGateEngine.check_action_policy()`.
  7. Context estimate (`estimated_context_tokens`) and step count stay within `RuntimeSettings` caps.
- **Stage Partitioning (`execution_stages`):** Groups non-LLM retrieval/utility subtasks into parallel stages while splitting any subtask with `requires_llm=True` into single-item sequential stages so local Ollama inference (`ollama_max_concurrency=1`) never contends on the 4 GB VRAM Quadro P2000.

---

## 3. Configured Resource & Execution Bounds ([settings.py](file:///D:/Terra_ai/terra-trace/packages/config/settings.py))

| Configuration Field | Default | Schema / Safety Range | Role |
|---|---|---|---|
| `max_planning_iterations` | `3` | `1..10` | Bounds optional LLM plan enrichment loops |
| `max_plan_steps` | `10` | `1..25` | Prevents runaway subtask fan-out |
| `max_step_retries` | `2` | `0..5` | Bounds per-step transient retries |
| `max_replan_attempts` | `2` | `0..5` | Prevents infinite replanning |
| `max_execution_seconds` | `300.0` | `10.0..1800.0` | Global timeout (`TaskStep.timeout_seconds` raised to `le=300.0`, `TaskPlan.max_duration_seconds` raised to `le=600.0`) |
| `max_context_tokens` | `4096` | `512..32768` | Matches Phase 19.10 hardware-safe `num_ctx=4096` |
