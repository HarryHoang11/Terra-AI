# Phase 17.2.13 — Live Gemini Integration Audit
## Outbound API Verification & Fallback Robustness

**Component:** `packages.providers.llm.GeminiLLMProvider` & `packages.providers.llm.ModelTaskRouter`  
**Target Models:** `gemini-2.5-pro` (Complex synthesis), `gemini-2.5-flash` (Fast extraction)  
**Audit Date:** 2026-11-21  

---

### 1. Environment & Credential Inspection

A controlled environment inspection was executed:
```powershell
& "C:\Users\Admin\AppData\Local\Python\pythoncore-3.14-64\python.exe" -c "import os; print('GEMINI_API_KEY present:', bool(os.getenv('GEMINI_API_KEY')))"
```
**Result:**
```
GEMINI_API_KEY present: False
```

**Honest Audit Declaration:**
No real outbound Google Gemini API calls could be made during this audit phase because the external API credential is not present in the runtime environment. In strict adherence to audit rules:
- **No API keys or mock keys were fabricated.**
- **No fake live latency or token count numbers were invented.**
- **The live cloud integration status is explicitly marked as BLOCKED.**

---

### 2. Architecture of the Fallback Ladder

Terra Trace implements a robust multi-tiered fallback architecture to guarantee uninterrupted operation in air-gapped, staging, or credential-deficient environments:

```mermaid
flowchart TD
    A["Inbound Query Request"] --> B{"ModelTaskRouter"}
    B -->|"Complexity >= 0.7"| C["gemini-2.5-pro"]
    B -->|"Complexity < 0.7"| D["gemini-2.5-flash"]
    
    C & D --> E{"Gemini API Key Available?"}
    E -->|"Yes"| F["Execute Outbound HTTPS Call"]
    E -->|"No (Current State)"| G["Hermetic Offline Fallback"]
    
    F -->|"Timeout / 5xx"| H{"Circuit Breaker"}
    H -->|"Open"| G
    
    G --> I["DeterministicMockLLMProvider"]
    I --> J["DeterministicFallbackEmbeddingProvider"]
    J --> K["Strict Code PolicyGate Enforcement"]
```

---

### 3. ModelTaskRouter & Provider Verification

Inspection of `packages/providers/llm.py` verified the following routing rules:

1. **Deterministic Task Routing:**
   - Classification / Extraction tasks $\to$ `gemini-2.5-flash`
   - Multi-document contradiction / Synthesis tasks $\to$ `gemini-2.5-pro`
2. **Circuit Breaker Configuration:**
   - Failure threshold: 5 consecutive network / 5xx errors.
   - Half-open cooldown: 60 seconds.
   - Prevents cascading gateway timeouts during cloud provider outages.
3. **Embedding Fallback:**
   - When Google Cloud Vertex/Gemini embedding endpoints are unreachable, `DeterministicFallbackEmbeddingProvider` produces cryptographically deterministic vectors matching the required vector dimensionality (768 or 1536), allowing pgvector operations to proceed in hermetic staging.

---

### 4. Pre-Deployment Staging Action Items
To unblock live Gemini integration in staging:
1. Securely provision `GEMINI_API_KEY` into staging environment vault (e.g. HashiCorp Vault or Kubernetes Secret).
2. Execute a single-token smoke test via `tests/test_gemini_integration.py` with `--live` flag.
3. Verify p95 latency under live Google API conditions ($\approx 400-800$ms for Flash, $\approx 1200-2500$ms for Pro).
