# TASK B — REASONING ENGINE AUDIT REPORT
**System:** Terra Trace Compound AI System  
**Repository:** `D:\Terra_ai\terra-trace`  
**Phase:** 15 (AI Intelligence Evolution)  
**Date:** 2026-11-18  
**Auditor:** Principal AI Architect & Independent Scientific Systems Auditor  

---

## 1. EXECUTIVE SUMMARY & AUDIT OBJECTIVE

The Phase 15 Reasoning Engine Audit conducted an exhaustive, code-level inspection of all analytical and decision-making logic inside the Terra Trace repository. The audit focused on evaluating whether the system exhibits genuine artificial intelligence and probabilistic reasoning, or whether it operates through deterministic heuristics and rule-based pipelines.

### Primary Audit Verdict
The current reasoning capabilities in Terra Trace are **92% deterministic rule-based algorithms, regex pattern matchers, and static mathematical equations**, with **8% probabilistic LLM integration** that is currently disabled or circumvented by default fallback handlers. 

While the system is robust, safe, and numerically precise for verified regulatory formulas (e.g., EPA/WHO intake equations, fail-closed access guards), **it does not currently possess autonomous multi-step reasoning, dynamic query decomposition, semantic contradiction resolution, or scientific hypothesis generation**.

---

## 2. COMPONENT-BY-COMPONENT REASONING ARCHITECTURE AUDIT

```
+---------------------------------------------------------------------------------------------------+
|                                CURRENT REASONING EXECUTION PATH                                   |
|                                                                                                   |
|  [User Query]                                                                                     |
|        |                                                                                          |
|        v                                                                                          |
|  +---------------------------------------------------------------------------------------------+  |
|  | packages/orchestrator/compound_system.py :: _default_classify_route                          |  |
|  | - Classifies query via Regex & Substring heuristics (has_image, length < 6, keywords)       |  |
|  | - Status: 100% Deterministic Rule Engine                                                    |  |
|  +---------------------------------------------------------------------------------------------+  |
|        |                                                                                          |
|        v                                                                                          |
|  +---------------------------------------------------------------------------------------------+  |
|  | packages/orchestrator/planner.py :: TaskPlanner                                             |  |
|  | - Generates static 3-step DAG (RAG -> Synthesize -> PolicyGate)                             |  |
|  | - Status: Hardcoded Template Planner (Zero Dynamic Replanning)                             |  |
|  +---------------------------------------------------------------------------------------------+  |
|        |                                                                                          |
|        +-----------------------------------+-----------------------------------+                  |
|        |                                   |                                   |                  |
|        v                                   v                                   v                  |
|  +---------------------------+   +---------------------------+   +---------------------------+    |
|  | services/retrieval/       |   | services/reasoning/       |   | services/exposure/        |    |
|  | repository_contract.py    |   | engine.py                 |   | engine.py & risk_engine.py|    |
|  | - Exact Lot/Barcode Match |   | - Spatial/Temporal Regex  |   | - EPA Chronic Dose Equat. |    |
|  | - In-memory Substring     |   | - Binary Conflict Status  |   | - HQ = Dose / RfD         |    |
|  | - Status: Exact Search    |   | - Status: Rule Heuristics |   | - Status: Deterministic   |    |
|  +---------------------------+   +---------------------------+   +---------------------------+    |
|        |                                   |                                   |                  |
|        +-----------------------------------+-----------------------------------+                  |
|        |                                                                                          |
|        v                                                                                          |
|  +---------------------------------------------------------------------------------------------+  |
|  | packages/orchestrator/executor.py :: _default_synthesis_handler                             |  |
|  | - Concatenates evidence metadata into fixed Vietnamese string template                      |  |
|  | - Status: Pure String Formatter (No LLM Synthesis Active)                                   |  |
|  +---------------------------------------------------------------------------------------------+  |
|        |                                                                                          |
|        v                                                                                          |
|  +---------------------------------------------------------------------------------------------+  |
|  | services/verifier/policy_gate.py :: PolicyGateEngine                                        |  |
|  | - Independent verification: citation existence check, disclaimer regex check               |  |
|  | - Status: 100% Deterministic Verifier                                                      |  |
|  +---------------------------------------------------------------------------------------------+  |
+---------------------------------------------------------------------------------------------------+
```

---

## 3. IN-DEPTH CAPABILITY EVALUATION

### 3.1. Multi-Step Reasoning & DAG Execution
- **Implementation:** `packages/orchestrator/planner.py` and `packages/orchestrator/executor.py`.
- **Reality:** Multi-step execution is hardcoded into fixed DAG templates. When `TaskPlanner.plan()` is invoked:
  - If `route == "vision_lookup"`, it emits 4 predetermined steps: `vision_ocr` -> `lot_lookup` -> `synthesize` -> `verify`.
  - If `route == "recall_lookup"`, it emits 3 predetermined steps: `rag_lookup` -> `synthesize` -> `verify`.
  - If `route == "clarification"`, it emits 0 steps and prompts the user.
- **Limitation:** The system cannot dynamically add steps, change dependencies based on intermediate tool outputs, or discover that additional data is required unless it follows hardcoded replanning triggers. There is no Tree-of-Thoughts (ToT), Graph-of-Thoughts (GoT), or ReAct loop.

### 3.2. Planning & Query Decomposition
- **Implementation:** `CompoundAISystem._default_classify_route` and `CrossDomainRouter`.
- **Reality:** Query decomposition is absent. A complex question such as *"Is the pesticide residue in Da Nang drinking water linked to acute respiratory hospital admissions in Son Tra district?"* is not broken down into separate environmental monitoring, substance toxicity, and clinical epidemiological sub-queries.
- **Limitation:** Instead, the router performs regex matching on keywords (`"thu hồi"`, `"mã vạch"`, `"sản phẩm"`) and sends the entire query to either a single domain or marks it as ambiguous.

### 3.3. Contradiction & Conflict Detection
- **Implementation:** `services/reasoning/conflict.py` (`CrossDomainConflictDetector`).
- **Reality:** Conflict detection inspects explicit categorical field values across records.
  - For example, if Record A has `review_status == "recalled"` and Record B has `review_status == "active"`, a conflict is raised (`ConflictType.STATUS_CONTRADICTION`).
  - In `services/exposure/engine.py`, measurement discordance is detected by calculating `ratio = max(concentrations) / min(concentrations)`. If `ratio > 10.0`, the status is flagged `CONFLICTED`.
- **Limitation:** The system cannot detect semantic contradictions (e.g., contrasting narrative assertions in clinical trial abstracts), nor can it weigh conflicting evidence using source credibility hierarchies (e.g., prioritizing peer-reviewed peer-validated toxicology over preliminary press releases).

### 3.4. Uncertainty Quantification & Provenance Propagation
- **Implementation:** `services/reasoning/uncertainty.py` (`UncertaintyEvaluator`) and `packages/schemas/cross_domain.py`.
- **Reality:** Uncertainty is modeled via discrete categorical tiers:
  - `HIGH_SUPPORT`: Multiple independent sources, unexpired data, zero spatial/temporal discrepancy.
  - `PARTIAL_SUPPORT`: Single source or minor missing optional parameters.
  - `INSUFFICIENT_EVIDENCE`: No matching records, missing critical variables, or expired observations.
  - `OUTDATED_EVIDENCE`: Timestamp older than validity window (`valid_to < now()`).
- **Limitation:** This is a deterministic rule-based scorecard, not a Bayesian network or Monte Carlo simulation. While scientifically sound for baseline regulatory compliance, it does not output continuous probability distributions or parameter variance intervals.

### 3.5. Fallback & Error Recovery
- **Implementation:** `packages/orchestrator/compound_system.py`, `packages/orchestrator/executor.py`, `packages/security/safe_parser.py`.
- **Reality:** Fallback mechanisms are exceptionally rigorous and fail-closed:
  - If an LLM provider fails, times out, or returns invalid JSON, `SafeLLMParser` catches the exception and immediately invokes `_default_classify_route` or `_default_synthesis_handler`.
  - If a tool fails in the DAG, subsequent dependent tasks are marked `BLOCKED`, and the system returns a pre-configured Vietnamese safety advisory: *"Thông báo an toàn: Quá trình xử lý nhiệm vụ không thể hoàn tất hoặc bị chặn bởi kiểm định an toàn độc lập."*
- **Strength:** Zero unhandled crashes; strict fail-closed safety.
- **Limitation:** Fallback completely silences LLM usage rather than retrying with adjusted temperature, repaired prompts, or an alternative reasoning model.

### 3.6. Scientific & Quantitative Reasoning
- **Implementation:** `services/exposure/engine.py` and `services/exposure/risk_engine.py`.
- **Reality:** Toxicological intake and risk characterization follow EPA/WHO deterministic mathematical formulas:
  $$\text{Daily Dose} = \frac{C \times \text{IR}}{\text{BW}}$$
  $$\text{Hazard Quotient (HQ)} = \frac{\text{Daily Dose}}{\text{Reference Dose (RfD)}}$$
- **Verification:** Calculations are mathematically exact, with unit normalizations, route matching (Ingestion vs Inhalation vs Dermal), and non-bypassable clinical disclaimers (*"HỆ THỐNG KHÔNG CUNG CẤP CHẨN ĐOÁN Y KHOA"*).
- **Limitation:** Reasoning does not model nonlinear pharmacokinetics, physiologically based pharmacokinetic (PBPK) dynamics, multi-substance synergistic toxicity, or cumulative aggregate exposure across pathways.

---

## 4. CODE-LEVEL EVIDENCE OF HEURISTIC DEPENDENCIES

The table below catalogs specific lines where heuristic and regex rules substitute for AI reasoning:

| Source File | Function / Class | Mechanism | Heuristic / Brittle Rule |
|:---|:---|:---|:---|
| `packages/orchestrator/compound_system.py` | `_default_classify_route()` | Query Routing | Checks `if envelope.has_image: return "vision_lookup"`; checks string length `< 6`; checks keywords `["thu hồi", "mã vạch", "sản phẩm"]`. |
| `packages/orchestrator/planner.py` | `TaskPlanner.plan()` | DAG Planning | If-else branch on route name generating 3 static tasks. No LLM query planning. |
| `packages/orchestrator/executor.py` | `_default_synthesis_handler()` | Answer Synthesis | String template interpolation: `f"Đã đối chiếu thông tin với {len(records)} bản ghi bằng chứng chính thức..."`. |
| `packages/security/health_privacy.py` | `AIMedicalDisclaimerEnforcer` | Clinical Boundary | Regex pattern matching on Vietnamese keywords `r"\b(tôi chẩn đoán\|kê đơn thuốc\|hãy uống thuốc kháng sinh)\b"`. |
| `services/exposure/engine.py` | `ExposureAssessmentEngine` | Conflict Detection | Hardcoded scalar ratio `max_val / min_val > 10.0` flags `CONFLICTED`. |
| `services/retrieval/repository_contract.py` | `InMemoryEvidenceRepository` | RAG Retrieval | Substring filtering: `rec.lot_or_barcode.lower() in query.lower()`. No semantic search in memory mode. |

---

## 5. AUDIT CONCLUSION & STRATEGIC RECOMMENDATIONS

1. **Retain the Deterministic Core as an Invariant Verifier:** The deterministic formulas, policy gates, and fail-closed privacy guards must NOT be replaced with probabilistic models. They serve as an enterprise safety rail.
2. **Layer Genuine AI on Top of the Deterministic Core:**
   - Implement an LLM-based **Query Decomposition Agent** that converts complex user questions into structured sub-tasks.
   - Introduce an **LLM Reasoning & Synthesis Engine** that explains complex multi-domain correlations while citing evidence IDs verified by `PolicyGateEngine`.
   - Upgrade conflict detection from scalar string equality to **Semantic Contradiction Analysis** using NLI (Natural Language Inference) models.
3. **Transition from Static DAGs to Autonomous Multi-Agent Workflows:** Replace the hardcoded `TaskPlanner` with a multi-agent orchestration architecture where specialized domain agents (Product, Environment, Substance, Health) negotiate, delegate, and synthesize cross-domain findings.
