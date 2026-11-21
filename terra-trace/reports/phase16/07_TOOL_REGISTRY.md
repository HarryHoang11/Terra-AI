# TASK G — AGENT TOOL REGISTRY REPORT
**System:** Terra Trace Multi-Agent Subsystem  
**Module:** `packages/agents/registry.py`  
**Phase:** 16 (Multi-Agent Foundation & Grounded LLM Synthesis)  
**Date:** 2026-11-18  

---

## 1. AGENT TOOL REGISTRY & CAPABILITY MAPPINGS

Task G delivers `AgentToolRegistry`, a capability-scoped access proxy wrapping the system's global `ToolRegistry`.

### Capability-to-Tool Access Control Matrix

| Domain Agent | Declared Capabilities | Allowed Tool Invocations | Blocked Tool Invocations |
|:---|:---|:---|:---|
| **Product Agent** | `PRODUCT_LOOKUP`<br>`PACKAGING_OCR` | `ocr_inspection`<br>`rag_retrieval`<br>`hybrid_retrieval`<br>`policy_check` | `exposure_assessment`<br>`risk_assessment`<br>`web_fetcher` |
| **Environmental Agent** | `ENVIRONMENTAL_MONITORING` | `hybrid_retrieval`<br>`rag_retrieval`<br>`cross_domain_reasoning` | `ocr_inspection`<br>`exposure_assessment`<br>`risk_assessment` |
| **Substance Agent** | `CHEMICAL_TOXICOLOGY`<br>`EXPOSURE_CALCULATION` | `rag_retrieval`<br>`hybrid_retrieval`<br>`exposure_assessment`<br>`risk_assessment` | `ocr_inspection`<br>`cross_domain_reasoning` |
| **Synthetic Clinical Agent** | `SYNTHETIC_CLINICAL_ANALYSIS` | `hybrid_retrieval`<br>`cross_domain_reasoning`<br>`policy_check` | `ocr_inspection`<br>`exposure_assessment`<br>`risk_assessment` |

---

## 2. FAIL-CLOSED SECURITY INVARIANTS

1. **Undeclared Tool Rejection:** If an agent attempts to execute a tool outside its allowed capability mapping, `AgentToolRegistry` immediately raises `AgentSecurityError`.
2. **Audit Tracing:** Every tool call, whether successful or failed, is recorded in the agent's `AgentExecutionTrace` with latency, evidence count, and error diagnostics.
3. **Zero Arbitrary Execution:** No dynamic imports, shell commands, or unvetted filesystem access exist within the tool registry.
