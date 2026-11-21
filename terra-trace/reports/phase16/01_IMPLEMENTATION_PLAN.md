# PHASE 16 — IMPLEMENTATION PLAN
## Multi-Agent Foundation & Grounded LLM Synthesis

**Project:** Terra Trace  
**Repository:** `D:\Terra_ai\terra-trace`  
**Git Baseline Commit:** `363e99b27102d5a142a8241d2dc8033d59778b60` on branch `master`  
**Phase:** 16  
**Date:** 2026-11-18  

---

## 1. SCOPE AND CORE OBJECTIVES

Phase 16 transforms Terra Trace from a predominantly deterministic expert system into a modular, evidence-grounded multi-agent AI architecture.

### In Scope
1. **Agent Foundation:** Build `BaseAgent`, strict lifecycle state machine (`IDLE -> INITIALIZING -> RUNNING -> VERIFYING -> COMPLETED`), failure states (`FAILED`, `TIMED_OUT`, `CANCELLED`, `REJECTED`), budget and timeout controls.
2. **Typed Agent Contracts:** Build `AgentTask`, `AgentRequest`, `AgentResponse`, `AgentEvidence`, `AgentFinding`, `AgentConflict`, `AgentExecutionTrace`, `AgentWorkflowResult`, `Claim`.
3. **Four Independent Domain Agents:**
   - Product Intelligence Agent (`DomainID.PRODUCT`)
   - Environmental Intelligence Agent (`DomainID.ENVIRONMENT`)
   - Substance Intelligence Agent (`DomainID.SUBSTANCE`)
   - Synthetic Clinical Intelligence Agent (`DomainID.HEALTH`)
4. **Supervisor & Orchestrator:** Dynamic intent classification, query decomposition, single/sequential/parallel execution, cycle prevention, execution budgets, and conflict detection.
5. **Agent Tool Registry:** Explicit capability-to-tool mapping restricting agents to allowed tools.
6. **Real LLM Integration & Reusability:** Leverage `packages/providers/llm.py` (`MockLLMProvider`, `GeminiRESTProvider`, `OpenAICompatibleProvider`, `DeterministicFallbackProvider`).
7. **Evidence-Grounded Synthesis:** Structure claims with explicit verification statuses (`VERIFIED`, `PARTIALLY_SUPPORTED`, `CONTRADICTED`, `UNSUPPORTED`, `INSUFFICIENT_EVIDENCE`), citation verification, and strict Policy Gate enforcement.
8. **Observability & Failure Handling:** Trace workflows, log metrics without secrets, and test 15 failure conditions.
9. **Testing & Benchmarks:** Comprehensive test suite in `tests/agents/` and regression coverage for 20 reasoning scenarios and 50 benchmark cases (specifically preserving TC-30, TC-33, TC-34).

### Strict Out of Scope
- No expansion of KMS, IAM, Encryption, Firewall, Cryptographic key rotation, or General security infrastructure.
- Existing Policy Gate (`PolicyGateEngine`, `independent_verifier.py`) and verification controls remain intact and non-bypassable.
- No git reset, no clean, no stash, no commit, no push.

---

## 2. COMPONENT ARCHITECTURE & DIRECTORY STRUCTURE

```
packages/agents/
  ├── __init__.py               # Public exports for agents module
  ├── exceptions.py             # Granular typed exception hierarchy
  ├── models.py                 # Structured agent communication contracts
  ├── context.py                # Execution context, budgets, tracing
  ├── base.py                   # Reusable BaseAgent with lifecycle FSM
  ├── registry.py               # Tool & Agent capability registry
  ├── supervisor.py             # SupervisorAgent (decomposition, delegation)
  ├── synthesizer.py            # GroundedSynthesizer (claims, citations)
  ├── orchestrator.py           # Multi-agent workflow orchestrator
  └── domain/
      ├── __init__.py
      ├── product.py            # Product Intelligence Agent
      ├── environmental.py      # Environmental Intelligence Agent
      ├── substance.py          # Substance Intelligence Agent
      └── synthetic_clinical.py # Synthetic Clinical Intelligence Agent
```

---

## 3. IMPLEMENTATION SCHEDULE & DEPENDENCY SEQUENCE

```mermaid
flowchart TD
    Step1[Step 1: Baseline Verification] --> Step2[Step 2: BaseAgent & Contracts]
    Step2 --> Step3[Step 3: Tool Registry]
    Step3 --> Step4[Step 4: 4 Domain Agents]
    Step4 --> Step5[Step 5: Supervisor & Orchestrator]
    Step5 --> Step6[Step 6: LLM Integration]
    Step6 --> Step7[Step 7: Grounded Synthesis]
    Step7 --> Step8[Step 8: Policy Gate Integration]
    Step8 --> Step9[Step 9: Observability & Resilience]
    Step9 --> Step10[Step 10: Tests & Benchmarks]
    Step10 --> Step11[Step 11: Regression Validation]
    Step11 --> Step12[Step 12: Final Deliverables]
```

---

## 4. ACCEPTANCE CRITERIA

- 100% of new agent foundation and domain agent tests pass.
- Four domain agents are genuinely independent and independently executable.
- Supervisor coordinates single-agent, sequential, and parallel workflows.
- Synthesizer grounds claims in verifiable evidence IDs; ungrounded claims are rejected.
- Policy Gate cannot be bypassed.
- Regression suite verifies all prior benchmarks (20/20 reasoning, 47+/50 benchmark cases).
- All 13 deliverables in `reports/phase16/` and master artifact created.
