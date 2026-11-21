# TASK I — OBSERVABILITY REPORT
**System:** Terra Trace Multi-Agent Subsystem  
**Phase:** 16 (Multi-Agent Foundation & Grounded LLM Synthesis)  
**Date:** 2026-11-18  

---

## 1. STRUCTURED AUDIT TRACING & TELEMETRY

In compliance with enterprise privacy standards, agent observability is unified with `PrivacyAuditLogger` and structured logging:

```
+---------------------------------------------------------------------------------------------------+
|                                     OBSERVABILITY DATA CONTRACT                                   |
|                                                                                                   |
|  Field                    Type        Description                                                 |
|  -----------------------------------------------------------------------------------------------  |
|  workflow_id              string      Root correlation identifier for end-to-end multi-agent run. |
|  task_id                  string      Granular task identifier assigned to individual agent.      |
|  agent_id                 string      Executing agent identity (e.g. 'agent_product').            |
|  domain                   string      Intelligence domain (product, environment, substance, etc.) |
|  model_id                 string      Model or provider invoked (e.g. 'gemini-2.0-flash').        |
|  duration_ms              float       Precise execution duration in milliseconds.                 |
|  status                   string      AgentLifecycleStatus (completed, failed, blocked, etc.)     |
|  tokens_used              integer     Accrued prompt + completion tokens.                         |
|  tool_calls               array       List of tools executed, input keys, and latencies.          |
|  evidence_citations       array       Verified EvidenceRecord IDs cited in findings.              |
|  verification_outcome     string      PolicyGate decision (publish, block, revise).               |
+---------------------------------------------------------------------------------------------------+
```

---

## 2. PRIVACY & SECRET HYGIENE INVARIANTS

1. **Zero Secret Logging:** `sanitize_provider_error()` scrubs Bearer tokens, API keys (`sk-...`, `AIza...`), and basic auth credentials before writing to logs.
2. **PII Sanitization:** Clinical and patient data are masked; user identifiers are restricted to cryptographically salted keys.
3. **Local Audit Ledger:** All execution events are written to the persistent, tamper-evident append-only ledger (`JsonlAuditBackend` / `PostgresAuditBackend`).
