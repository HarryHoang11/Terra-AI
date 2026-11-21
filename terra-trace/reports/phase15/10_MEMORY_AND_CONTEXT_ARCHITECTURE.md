# TASK G — MEMORY & CONTEXT MANAGEMENT ARCHITECTURE
**System:** Terra Trace Compound AI System  
**Repository:** `D:\Terra_ai\terra-trace`  
**Phase:** 15 (AI Intelligence Evolution)  
**Date:** 2026-11-18  
**Auditor:** Principal AI Systems & Memory Architecture Specialist  

---

## 1. AUDIT OF CURRENT MEMORY & CONTEXT STATE

### 1.1. Current Reality: 100% Stateless Pipeline
The Terra Trace architecture is completely stateless between consecutive user requests:
- **No Session Storage:** There are no session cookies, conversation IDs, or stateful token stores.
- **Ephemeral DAG Context:** In `packages/orchestrator/executor.py`, state exists only during the execution of a single query plan as an in-memory dictionary:
  ```python
  # packages/orchestrator/executor.py:
  ephemeral_context: Dict[str, Any] = {}
  ```
  Once the final step finishes, `ephemeral_context` is garbage collected.

### 1.2. Key Deficiencies Identified
1. **Inability to Conduct Multi-Turn Dialogue:**
   If a user asks *"Is this baby formula recalled?"* and the system asks *"Please provide the lot number"*, the user's subsequent reply *"LOT-101"* fails because the system has already forgotten the context of baby formula.
2. **Context Window Overflow Vulnerability:**
   There is no token budgeting or window truncation mechanism. If an OCR extraction or document ingestion produces 50,000 tokens of raw text, passing it directly to a downstream LLM would crash or incur severe token costs.
3. **Absence of Long-Term Intelligence:**
   The platform does not learn from past queries or retain user-specific vulnerability profiles (e.g. an individual who has chronic kidney disease or severe peanut allergy).

---

## 2. TARGET MULTI-TIER MEMORY ARCHITECTURE

```
+---------------------------------------------------------------------------------------------------+
|                                  MULTI-TIER MEMORY HIERARCHY                                      |
|                                                                                                   |
|  Tier 1: Working Memory (Lifetime: Single Request / Sub-Turn | Storage: Local RAM / Process)       |
|  - Active DAG step outputs, raw OCR tokens, intermediate candidate lists, tool arguments.         |
|                                                                                                   |
|  Tier 2: Session Memory (Lifetime: Active Conversation, TTL: 30 mins | Storage: Redis / PG)       |
|  - Multi-turn message history, tracked entities (current product, lot), user intent state.        |
|                                                                                                   |
|  Tier 3: Long-Term User Memory (Lifetime: Persistent | Storage: Encrypted PostgreSQL)             |
|  - User preferences, verified family profiles (e.g. toddler in household), geo-location anchor.   |
|                                                                                                   |
|  Tier 4: Episodic Institutional Memory (Lifetime: Permanent | Storage: pgvector + Graph)          |
|  - Past verified product recalls, resolved regulatory disputes, proven reasoning templates.       |
+---------------------------------------------------------------------------------------------------+
```

---

## 3. CONTEXT WINDOW MANAGEMENT & COMPACTION

To ensure predictable performance, cost control, and prevention of context window exhaustion:

```mermaid
flowchart TD
    RawHistory[Raw Multi-Turn Chat History] --> TokenCounter{Total Tokens > 4,000?}
    TokenCounter -->|No| PromptAssembly[Assemble LLM Context]
    TokenCounter -->|Yes| Compaction[Recursive Summarization & Compactor]
    
    Compaction --> SysSummary[System Structured State Summary\n- Target Product: Milk Brand X\n- Verified Lot: LOT-88\n- Suspected Contaminant: Melamine]
    Compaction --> SlidingWindow[Recent 3 Conversation Turns]
    
    SysSummary --> PromptAssembly
    SlidingWindow --> PromptAssembly
    PromptAssembly --> ModelCall[Model Inference Call]
```

### Context Budgeting Formula
For a model with an $N$-token context window:
- System Prompt & Safety Rails: $15\%$
- Knowledge Graph & RAG Evidence: $45\%$
- Conversation History / Memory: $20\%$
- Output Generation Reserve: $20\%$

---

## 4. MULTI-TENANT ISOLATION, SECURITY & PRIVACY COMPLIANCE

### 4.1. Cryptographic Multi-Tenant Memory Partitioning
Memory leaks between tenants or users represent a catastrophic compliance violation:
- **Tenant Key Salting:** All session keys in Redis / PostgreSQL must be cryptographically partitioned using the tenant ID and user ID:
  $$\text{Memory Key} = \text{HMAC-SHA256}(\text{TenantID} \mathbin{\Vert} \text{UserID}, \text{SessionID})$$
- **Row-Level Security (RLS):** All persistent memory tables in PostgreSQL enforce RLS matching `current_setting('app.current_user_id')`.

### 4.2. Right to Be Forgotten & Privacy Lifecycles
In compliance with GDPR Article 17 and Vietnam Decree 13/2023/ND-CP on Personal Data Protection:
1. **Automated Ephemeral TTL:** Session memory in Redis expires automatically after 30 minutes of inactivity.
2. **Deterministic Forgetting API:** When a user clicks *"Delete Chat History"*, the system issues a single atomic delete command across Redis and PostgreSQL memory partitions.
3. **Zero-PII Storage Rule:** Prior to persisting conversational turns to long-term memory, an in-line sanitizer (`PrivacyAuditLogger`) scrubs Vietnamese Citizen IDs (CCCD), phone numbers, email addresses, and specific clinical diagnostic remarks.
