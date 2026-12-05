# TASK A — AGENT FOUNDATION REPORT
**System:** Terra Trace Multi-Agent Subsystem  
**Module:** `packages/agents/`  
**Phase:** 16 (Multi-Agent Foundation & Grounded LLM Synthesis)  
**Date:** 2026-11-18  

---

## 1. COMPONENT ARCHITECTURE & DESIGN

Task A establishes a modular, strongly typed, and resilient agent foundation for Terra Trace, replacing procedural function calls with autonomous agent components.

```
+---------------------------------------------------------------------------------------------------+
|                                  BASE AGENT ARCHITECTURE & FSM                                    |
|                                                                                                   |
|  [IDLE] --------> [INITIALIZING] --------> [RUNNING] --------> [VERIFYING] --------> [COMPLETED]   |
|                          |                     |                     |                            |
|                          v                     v                     v                            |
|                       [FAILED]             [FAILED]              [FAILED]                         |
|                      [CANCELLED]          [TIMED_OUT]           [REJECTED]                        |
|                                           [CANCELLED]                                             |
|                                           [REJECTED]                                              |
+---------------------------------------------------------------------------------------------------+
```

### Core Abstractions Implemented
1. **`BaseAgent` (`packages/agents/base.py`):**
   - Abstract Base Class enforcing the formal Finite State Machine (FSM).
   - Strict state transitions: invalid transitions raise `AgentStateError`.
   - Tool calling is mediated by `AgentToolRegistry`, which strictly forbids calling tools outside the agent's declared `capabilities`.
   - Bounded retries and execution timeouts are handled natively in `execute()`.
2. **`AgentExecutionContext` (`packages/agents/context.py`):**
   - Tracks correlation ID, workflow ID, authenticated tenant and user context.
   - Enforces token budgets and cost limits; raises `AgentBudgetExceededError`.
   - Supports safe context spawning (`spawn_child_context()`) with recursion depth limits to prevent cyclic delegation deadlocks.
3. **Communication Contracts (`packages/agents/models.py`):**
   - Strongly typed Pydantic models with `model_config = ConfigDict(extra="forbid")`.
   - `AgentTask`, `AgentResponse`, `AgentFinding`, `AgentEvidence`, `AgentConflict`, `Claim`, `AgentWorkflowResult`.
4. **Scoped Tool Registry (`packages/agents/registry.py`):**
   - Maps `AgentCapability` to allowable tool names.
   - Blocks unauthorized tool invocation fail-closed with `AgentSecurityError`.

---

## 2. STATE MACHINE VERIFICATION & SAFETY INVARIANTS

| Source State | Permitted Target States | Prohibited Target States | Exception Raised |
|:---|:---|:---|:---|
| `IDLE` | `INITIALIZING` | `RUNNING`, `VERIFYING`, `COMPLETED`, `FAILED` | `AgentStateError` |
| `INITIALIZING` | `RUNNING`, `FAILED`, `CANCELLED` | `IDLE`, `COMPLETED`, `VERIFYING` | `AgentStateError` |
| `RUNNING` | `VERIFYING`, `FAILED`, `TIMED_OUT`, `CANCELLED`, `REJECTED` | `IDLE`, `INITIALIZING`, `COMPLETED` | `AgentStateError` |
| `VERIFYING` | `COMPLETED`, `FAILED`, `REJECTED` | `IDLE`, `RUNNING`, `CANCELLED` | `AgentStateError` |
| `COMPLETED` *(Terminal)* | *None* | All states | `AgentStateError` |
| `FAILED` *(Terminal)* | *None* | All states | `AgentStateError` |
| `TIMED_OUT` *(Terminal)* | *None* | All states | `AgentStateError` |
| `CANCELLED` *(Terminal)* | *None* | All states | `AgentStateError` |
| `REJECTED` *(Terminal)* | *None* | All states | `AgentStateError` |

---

## 3. RESOURCE & DELEGATION CONTROLS

- **Max Delegation Depth:** Default `4` (configurable). Prevents runaway delegation loops between peer agents.
- **Token Budget:** Default `8,000` tokens per workflow context.
- **Cost Budget:** Default `$0.50` USD per workflow context.
- **Timeout Limit:** Default `15.0s` per agent task, `30.0s` per workflow context.
