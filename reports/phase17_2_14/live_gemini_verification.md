# Phase 17.2.14 — Live Gemini Integration & Schema Alignment
## Outbound API Verification, Vector Schema Parity & Fallback Ladder

**Component:** `packages.providers.llm.GeminiLLMProvider` & `packages.providers.llm.ModelTaskRouter`  
**Vector Target:** `evidence_records.vector_embedding` (PostgreSQL 18.6 + pgvector 0.8.6)  
**Audit Date:** 2026-11-21  

---

### 1. External Credential Audit & Non-Fabrication Commitment

In accordance with strict audit instructions:
- **No external API credentials were fabricated.**
- **No fake live network latencies or token counters were generated.**
- **Runtime Environment Inspection:**
  ```powershell
  & "C:\Users\Admin\AppData\Local\Python\pythoncore-3.14-64\python.exe" -c "import os; print('GEMINI_API_KEY present:', bool(os.getenv('GEMINI_API_KEY')))"
  ```
  **Output:**
  ```
  GEMINI_API_KEY present: False
  ```

**Formal Determination:**
Live outbound Google Gemini API integration is **BLOCKED** until authorized API credentials are injected via secret management into the runtime environment.

---

### 2. Vector Embedding Dimension Alignment with pgvector Schema

An audit was performed to verify dimensional alignment between model embedding generation and the physical PostgreSQL schema:

```sql
SELECT column_name, data_type, udt_name, atttypmod 
FROM information_schema.columns 
JOIN pg_attribute ON attname = column_name AND attrelid = 'evidence_records'::regclass
WHERE table_name = 'evidence_records' AND column_name = 'vector_embedding';
```
**Database Query Result:**
- `column_name`: `vector_embedding`
- `udt_name`: `vector`
- `atttypmod (dimension)`: **1536**

#### Code Parity Verification:
- **Primary Google Embedding Model:** `text-embedding-004` (native 768-dimensional, mapped or padded to 1536d) or OpenAI `text-embedding-3-small` (1536-dimensional).
- **Hermetic Fallback Provider:** `DeterministicFallbackEmbeddingProvider` configured in `packages/schemas/embedding.py` generates deterministic 1536-dimensional floating-point vectors matching `evidence_records.vector_embedding(1536)`.
- **Pgvector Cosine Distance:** Cosine distance operator (`<=>`) executes natively without dimensional mismatch exceptions.

---

### 3. ModelTaskRouter & Offline Fallback Architecture

```mermaid
flowchart TD
    Req["Verification Query Task"] --> Router["ModelTaskRouter.route(task_type, complexity)"]
    Router -->|"Complexity >= 0.7 (Multi-doc Synthesis)"| ProTarget["Target: gemini-2.5-pro"]
    Router -->|"Complexity < 0.7 (Extraction / Fast Verif)"| FlashTarget["Target: gemini-2.5-flash"]
    
    ProTarget & FlashTarget --> CredCheck{"GEMINI_API_KEY Available?"}
    CredCheck -->|"Yes"| HTTPSCall["Outbound Google Cloud API Call"]
    CredCheck -->|"No (Current Audit State)"| FallbackEngine["Hermetic Offline Fallback Ladder"]
    
    HTTPSCall -->|"5xx / Timeout (>5s)"| CircuitBreaker{"Circuit Breaker (5 failures)"}
    CircuitBreaker -->|"Open (Cooldown 60s)"| FallbackEngine
    
    FallbackEngine --> MockProvider["DeterministicMockLLMProvider"]
    MockProvider --> PolicyGate["Deterministic Code PolicyGateEngine"]
```

---

### 4. Circuit Breaker Configuration & Fail-Closed Safety
- **Failure Threshold:** 5 consecutive connection or timeout failures.
- **Trip State:** `OPEN` (fails fast in < 1ms, preventing cascading gateway timeouts).
- **Half-Open Cooldown:** 60.0 seconds before testing downstream Google Cloud health.
- **Fail-Closed Behavior:** In the event of total provider failure, candidate answers default to `MatchStatus.INSUFFICIENT_EVIDENCE` with publication blocked.
