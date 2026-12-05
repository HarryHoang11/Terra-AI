# TASK D — MODEL ROUTING & LLM INFRASTRUCTURE REPORT
**System:** Terra Trace Compound AI System  
**Repository:** `D:\Terra_ai\terra-trace`  
**Phase:** 15 (AI Intelligence Evolution)  
**Date:** 2026-11-18  
**Auditor:** Principal LLM Infrastructure Engineer & AI Architect  

---

## 1. AUDIT OF CURRENT LLM INFRASTRUCTURE

### 1.1. Current Provider Abstraction: `packages/providers/llm.py`
The repository currently implements a lightweight HTTP-based LLM provider abstraction:
- **Classes:** `LLMProvider` (abstract protocol), `RequestsLLMProvider` (concrete HTTP REST client), `MockLLMProvider` (deterministic mock client).
- **Vendor SDKs:** The codebase contains **zero** vendor SDK dependencies (no `openai`, no `anthropic`, no `google-generativeai`). All external calls in `RequestsLLMProvider` use raw `requests.post()` with manual header formatting.
- **Payload Schemas:** Uses Pydantic models `LLMRequest` and `LLMResponse`.
- **Parsing & Safety:** `SafeLLMParser` in `packages/security/safe_parser.py` attempts `json.loads()` on model responses and validates them against Pydantic schemas. If parsing fails, it returns `None`, forcing the system to fall back immediately to deterministic rules.

### 1.2. Failure & Timeout Handling
- **Timeouts:** A default timeout of 10.0 seconds is set on HTTP requests.
- **Circuit Breaker:** Absent. If the external provider experiences repeated 500 errors or rate limits (HTTP 429), every request blocks for the full timeout before falling back.
- **Retry Logic:** There is no exponential backoff or retry mechanism. A single network hiccup permanently aborts the LLM path for that query turn.
- **Cost & Token Tracking:** Completely absent. Neither token usage (`prompt_tokens`, `completion_tokens`) nor cost per request is tracked or budgeted.

---

## 2. TARGET MODEL ROUTING TAXONOMY

In production, no single model is optimal for all tasks. Terra Trace requires a multi-tier model routing taxonomy:

```
+---------------------------------------------------------------------------------------------------+
|                                  TARGET MODEL ROUTING TAXONOMY                                    |
|                                                                                                   |
|  Tier 1: Fast / Edge Tier (Latencies < 250ms, Cost < $0.15 / 1M tokens)                           |
|  - Candidate Models: Gemini 2.0 Flash, Claude 3.5 Haiku, Llama 3.3 8B                             |
|  - Tasks: Query routing, entity extraction, CAS/Lot number regex validation, PII redaction        |
|                                                                                                   |
|  Tier 2: Deep Reasoning Tier (Latencies 1.5s - 4.0s, Cost $2.50 - $15.00 / 1M tokens)             |
|  - Candidate Models: Claude 3.7 Sonnet / Thinking, Gemini 2.0 Pro / Flash Thinking, OpenAI o3-mini|
|  - Tasks: Cross-domain conflict arbitration, exposure pathway synthesis, clinical safety checks  |
|                                                                                                   |
|  Tier 3: Vision-Language Tier (Latencies 800ms - 2.0s, Cost $1.00 - $3.00 / 1M tokens)            |
|  - Candidate Models: Gemini 2.0 Flash Vision, Claude 3.5 Sonnet Vision, GPT-4o                    |
|  - Tasks: Packaging label visual inspection, OCR error correction, seal tampering detection       |
|                                                                                                   |
|  Tier 4: Local / Offline Fallback Tier (Latencies < 50ms, Zero Cost, Zero Network Dependency)      |
|  - Candidate Models: Quantized Local ONNX (SmallLM) or Deterministic Safety Rules                 |
|  - Tasks: Fail-closed policy gates, mathematical exposure formulas, offline emergency operations  |
+---------------------------------------------------------------------------------------------------+
```

---

## 3. ADVANCED INFRASTRUCTURE DESIGN SPECIFICATION

### 3.1. Unified Provider Interface with Structured Outputs
The enhanced provider interface must enforce strict schema conformance using native model constrained decoding / JSON Schema mode (e.g., OpenAI Structured Outputs, Gemini `response_schema`, Anthropic Tool Use):

```python
class UnifiedLLMClient(ABC):
    @abstractmethod
    async def generate_structured(
        self,
        prompt: str,
        response_schema: Type[BaseModel],
        tier: ModelTier = ModelTier.FAST,
        temperature: float = 0.0,
        max_retries: int = 3,
        tenant_context: Optional[TenantContext] = None,
    ) -> BaseModel:
        """Enforces schema-constrained decoding with automatic validation and retry."""
        pass
```

### 3.2. Resilient Fallback Cascade & Circuit Breaker

```mermaid
flowchart LR
    Req([Inference Request]) --> TierRouter{Route to Tier}
    TierRouter -->|Fast/Reasoning| Primary[Primary Cloud Provider\ne.g., Gemini 2.0]
    Primary -->|HTTP 429/500/Timeout| Secondary[Secondary Cloud Provider\ne.g., Claude 3.5]
    Secondary -->|All Cloud Down| LocalEngine[Local Small Model / Rule Fallback]
    Primary -->|Success| Out([Validated Output])
    Secondary -->|Success| Out
    LocalEngine -->|Deterministic Guarantee| Out
```

The system implements a stateful **Circuit Breaker** (States: `CLOSED`, `HALF_OPEN`, `OPEN`):
- If a provider fails 5 times consecutively within 60 seconds, the breaker opens, diverting traffic instantly to the secondary provider for 30 seconds without waiting for timeouts.

### 3.3. Multi-Tenant Token Budgeting & Cost Control
Every request must execute within a strict tenant quota ledger:
1. **Per-Query Cap:** Hard token limit (e.g., maximum 4,000 output tokens per query).
2. **Tenant Tiering:**
   - Free Tier: Max 50,000 tokens/day (Tier 1 Fast models only; Tier 2 disabled).
   - Enterprise Tier: Max 2,000,000 tokens/day (Tier 1, Tier 2, and Vision allowed).
3. **Audit Ledger Logging:** Record `prompt_tokens`, `completion_tokens`, `estimated_usd_cost`, and `model_name` into the persistent append-only audit ledger (`PrivacyAuditLogger`).

### 3.4. Prompt Management & Version Control
Prompts must be decoupled from Python source code:
- **Storage:** Managed in `packages/prompts/` as Jinja2 templates with YAML metadata headers declaring author, schema version, and expected input variables.
- **Immutability:** Every prompt version receives a SHA-256 fingerprint that is logged in the `CrossDomainAssessment` provenance metadata to ensure scientific reproducibility.
