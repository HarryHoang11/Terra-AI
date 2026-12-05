# Terra AI — Local-First AI Architecture (`deepseek-r1:8b` via Ollama)

## 1. Architectural Overview

Terra AI routes local reasoning, schema-constrained planning, tool-augmented lookups, and localized narrative synthesis through **one centralized local inference provider** ([OllamaProvider](file:///D:/Terra_ai/terra-trace/packages/providers/ollama.py)) managed as a singleton by `CentralModelManager`.

```text
  User Request (VI / EN)
        │
        ▼
  ┌──────────────────────────┐
  │  LanguageController      │  Detects VI/EN/CJK, enforces explicit switch,
  │  (packages/orchestrator/ │  injects Terra AI local-first system prompt,
  │   language_controller.py)│  validates & retries/blocks unrequested Chinese
  └───────────┬──────────────┘
              │
              ▼
  ┌──────────────────────────┐     Shared Singleton     ┌─────────────────────────┐
  │ DeepSeekReasoningEngine  │ ───────────────────────► │ CentralModelManager     │
  │ & Agents / Orchestrators │   (1 provider instance)  │ -> OllamaProvider       │
  │  - CompoundAISystem      │                          │   (http://127.0.0.1:    │
  │  - AgentOrchestrator     │                          │    11434/api/chat)      │
  │  - SupervisorAgent       │                          └───────────┬─────────────┘
  │  - 4 Domain Agents       │                                      │
  │  - AdaptiveReasoning     │                                      ▼
  └───────────┬──────────────┘                          ┌─────────────────────────┐
              │                                         │ OllamaResourceManager   │
              ▼                                         │ (num_ctx=4096, conc=1,  │
  ┌──────────────────────────┐                          │  bounded queue, RAM cap)│
  │ DeepSeekToolAdapter      │                          └───────────┬─────────────┘
  │  - ALLOWLISTED_TOOLS     │                                      │
  │  - PolicyGate pre-check  │                                      ▼
  │  - Untrusted data tagger │                          ┌─────────────────────────┐
  │  - Loop detector         │                          │ OllamaResponseParser    │
  └───────────┬──────────────┘                          │ Strips <think> / CoT    │
              │                                         │ Validates NDJSON / EOF  │
              ▼                                         └─────────────────────────┘
  ┌──────────────────────────┐
  │ PolicyGateEngine         │  Non-bypassable fail-closed verification gate
  │ GroundedKnowledgeMemory  │  WORKING (unverified CoT) ≠ VERIFIED_LONG_TERM
  └──────────────────────────┘
```

---

## 2. Core Design Guarantees

1. **Zero Cloud API Dependency:**
   - Default runtime configuration (`TERRA_LOCAL_ONLY_LLM=True`, `TERRA_LLM_PROVIDER=ollama`) binds strictly to loopback (`127.0.0.1`, `localhost`, `[::1]`) and rejects remote endpoints or `:cloud` model tags (`LLMModelUnavailableError`).
   - Legacy cloud adapters (`GeminiRESTProvider`, `OpenAICompatibleProvider`) remain dormant only for backward compatibility with explicit unit tests and are never silently invoked when local Ollama fails.
2. **Single Shared Provider Abstraction:**
   - `AgentOrchestrator.create_default()`, `ProductIntelligenceAgent`, `EnvironmentalIntelligenceAgent`, `SubstanceIntelligenceAgent`, `SyntheticClinicalIntelligenceAgent`, `SupervisorAgent`, `GroundedSynthesizer`, `CompoundAISystem`, `AdaptiveReasoningEngine`, and `apps/staging_app.py` obtain inference cleanly via `CentralModelManager.get_provider()`.
   - Eliminates redundant HTTP connection pools and model reload contention across the 4 GB VRAM Quadro P2000 GPU.
3. **Private Chain-of-Thought Isolation:**
   - `OllamaResponseParser` separates native Ollama `message.thinking` and inline `<think>...</think>` / `<｜begin_of_thought｜>` (including truncated unclosed tags) from user-facing `LLMResponse.content`.
   - DeepSeek reasoning telemetry (`has_internal_thinking`, char counts) may enter only `GroundedKnowledgeMemoryScope.WORKING`, never user responses or `VERIFIED_LONG_TERM` storage.
4. **Non-Bypassable Policy Gate & Tenant Isolation:**
   - `PolicyGateEngine` executes deterministically downstream of `DeepSeekReasoningEngine` and `GroundedSynthesizer`. No LLM confidence score or citation claim can bypass citation verification, lot/barcode binding, freshness TTLs, or tenant isolation (`X-Tenant-ID`, PostgreSQL RLS).
   - `DeepSeekToolAdapter` enforces `ALLOWLISTED_TOOLS` + `PolicyGateEngine.check_action_policy()`, blocking `shell`, `exec`, `eval`, and filesystem traversal, while wrapping external `web_fetcher` text inside `<untrusted_tool_data>` tags with directive scrubbing.
