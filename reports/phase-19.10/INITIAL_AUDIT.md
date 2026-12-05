# TERRA AI — PHASE 19.10 INITIAL REPOSITORY & RUNTIME AUDIT

**Audit Date:** 2026-12-01  
**Workspace:** `D:\Terra_ai\terra-trace` (Git root: `D:\Terra_ai`, `main`, HEAD `ba2e223058bf5be705ae2fc2acc6827aec9d32f5`)  
**Evidence:** [01_repo_and_runtime_discovery.json](file:///D:/Terra_ai/terra-trace/reports/phase-19.10/evidence/01_repo_and_runtime_discovery.json)

---

## 1. Local Hardware & Ollama Runtime Discovery

| Component | Observed Reality | Constraints / Notes |
|---|---|---|
| **Ollama CLI / Daemon** | `C:\Users\Admin\AppData\Local\Programs\Ollama\ollama.EXE` (`ollama version is 0.40.19`), HTTP `127.0.0.1:11434/api/tags` returning `HTTP 200` | Local daemon running cleanly on loopback. |
| **Local Models Available** | `deepseek-r1:8b` (`5.2 GB`, GGUF `qwen3` family, `8.2B`, `Q4_K_M`, native context `131072`, capabilities `["tools", "thinking", "completion"]`) | Also present: `glm-5.3-flash:cloud` (`remote_host: https://ollama.com`). Local policy MUST strictly block `:cloud` models and remote hosts. |
| **GPU & VRAM** | `Quadro P2000`, `4096 MiB` total VRAM, `442 MiB` free while loaded, driver `512.36` | `ollama ps` shows `deepseek-r1:8b` loaded at default `32768` ctx consumes `10 GB` (`75%/25% CPU/GPU` split). `num_ctx=4096` and `max_concurrency=1` are essential to prevent KV-cache memory exhaustion. |
| **Python Runtime Libraries** | `httpx 0.28.1`, `anyio`, `psutil 7.2.2`, `pydantic 2.14.1`, `starlette 1.10.0`, `pytest 9.1.1`; `aiohttp` / `langdetect` / `lingua` not installed | Async/sync Ollama HTTP transport will use hash-locked `httpx` (`requirements.lock`), plus deterministic Unicode/script language detection (zero unpinned deps). |

---

## 2. Repository Structure & Existing AI/Provider Abstractions

| Module | Current Responsibility | Gaps vs Phase 19.10 Local DeepSeek Goals | Reuse / Remediation Decision |
|---|---|---|---|
| [packages/providers/llm.py](file:///D:/Terra_ai/terra-trace/packages/providers/llm.py) (`1,127` lines) | Defines `BaseLLMProvider`, `MockLLMProvider`, `GeminiRESTProvider`, `OpenAICompatibleProvider`, `DeterministicFallbackProvider`, `ModelTaskRouter`, `CircuitBreaker`, `UsageAccountant`, `get_llm_provider()`. | `get_llm_provider("ollama")` delegates to `OpenAICompatibleProvider` (`/chat/completions`, default `gpt-4o-mini`), lacks native Ollama `/api/chat`, NDJSON streaming, `<think>` / `message.thinking` handling, health/model checks, `num_ctx`/`keep_alive` options, and localhost-only enforcement. `ModelTaskRouter` defaults target Gemini models (`gemini-*` tested by existing Phase 17 tests). | **REUSE & EXTEND:** Keep `BaseLLMProvider`, `CircuitBreaker`, `UsageAccountant`, and existing classes intact (zero test breakage); add dedicated `packages/providers/ollama.py` (`OllamaProvider`, `OllamaHealthChecker`, `OllamaModelManager`, `OllamaResponseParser`, `OllamaResourceManager`), add `CentralModelManager`, and wire `get_llm_provider("ollama")` cleanly. |
| [packages/providers/embedding.py](file:///D:/Terra_ai/terra-trace/packages/providers/embedding.py) (`776` lines) | `MockEmbeddingProvider`, `OpenAICompatibleEmbeddingProvider`, `GeminiEmbeddingProvider`, `DeterministicFallbackEmbeddingProvider`. | OpenAI-compatible embedding path exists; not yet enforced local-first when `local_only_llm=True`. | **PRESERVE:** Keep intact; ensure no silent cloud API calls occur in local mode. |
| [packages/config/settings.py](file:///D:/Terra_ai/terra-trace/packages/config/settings.py) (`154` lines) | Centralized `RuntimeSettings` (Pydantic `extra="forbid"`), `.env.local` loading, DSN/secret sanitization. | Lacks Ollama settings (`ollama_base_url`, `ollama_model`, `ollama_num_ctx=4096`, `ollama_max_concurrency=1`, `ollama_timeout_seconds`, `ollama_keep_alive`, `default_language`, `local_only_llm`). | **EXTEND:** Add typed Ollama & language config fields with safe defaults (`num_ctx=4096`, `127.0.0.1:11434`, `deepseek-r1:8b`, `vi`, `local_only_llm=True`). |

---

## 3. All LLM Invocation Points, Agents & Orchestrators

1. **[CompoundAISystem](file:///D:/Terra_ai/terra-trace/packages/orchestrator/compound_system.py) (`line 316`):** `llm_classify_route()` calls `self.llm_provider.generate(req)`. Relies on `SafeLLMParser.parse_and_validate()` without `<think>` stripping or `LanguageController`.
2. **[TaskPlanner](file:///D:/Terra_ai/terra-trace/packages/orchestrator/planner.py) (`line 104`):** `create_plan_with_llm()` calls `self.llm_provider.generate(req)` and `SafeLLMParser`.
3. **[TaskExecutionEngine](file:///D:/Terra_ai/terra-trace/packages/orchestrator/executor.py) (`line 835`):** `_llm_synthesis_handler()` calls `self.llm_provider.generate(req)` for `GroundedAnswer` synthesis.
4. **[SafeLLMParser](file:///D:/Terra_ai/terra-trace/packages/orchestrator/safe_parser.py) (`line 119`):** `execute_provider_with_schema()` strips Markdown fences, **does NOT strip DeepSeek `<think>...</think>` blocks**, so raw DeepSeek-R1 output breaks `json.loads()`.
5. **[BaseAgent](file:///D:/Terra_ai/terra-trace/packages/agents/base.py) & 4 Domain Agents (`product.py`, `environmental.py`, `substance.py`, `synthetic_clinical.py`):** Duplicate default `"model": "gemini-2.0-flash"` in `model_config`; accept `llm_provider`, wired only via [AgentOrchestrator.create_default()](file:///D:/Terra_ai/terra-trace/packages/agents/orchestrator.py) where `get_llm_provider()` defaulted to `"mock"`. None create raw `requests` clients inside agents, so wiring a shared singleton provider cleanly avoids per-agent duplicate instances.
6. **[SupervisorAgent](file:///D:/Terra_ai/terra-trace/packages/agents/supervisor.py) & [GroundedSynthesizer](file:///D:/Terra_ai/terra-trace/packages/agents/synthesizer.py):** Accept `llm_provider`, currently run deterministic logic with hardcoded Vietnamese strings (`language="vi"`), ignoring user English prompts or explicit language switching.
7. **[AdaptiveReasoningEngine](file:///D:/Terra_ai/terra-trace/packages/orchestrator/adaptive_reasoning.py) & [apps/staging_app.py](file:///D:/Terra_ai/terra-trace/apps/staging_app.py):** `AdaptiveReasoningEngine` does not accept `llm_provider` or `LanguageController`; `/health/llm` in `staging_app.py` checks only `GEMINI_API_KEY`, reporting `"CLOUD"` or `"HERMETIC_OFFLINE_FALLBACK"`.
8. **[ToolRegistry](file:///D:/Terra_ai/terra-trace/packages/orchestrator/tools.py) & [PolicyGateEngine](file:///D:/Terra_ai/terra-trace/services/verifier/policy_gate.py):** Zero shell/eval/arbitrary filesystem tools; `WebSearchFetcherTool` uses `SafeHTTPFetcher` (SSRF-guarded), but returns `text_preview[:2000]` without untrusted-content injection sanitization.
9. **[GroundedKnowledgeMemory](file:///D:/Terra_ai/terra-trace/packages/memory/grounded_memory.py):** Strictly gates `WORKING` -> `QUARANTINE` -> `VERIFIED_LONG_TERM` (`VERIFIED`/`PUBLISHED` required), ready to be connected to the reasoning engine for intermediate thoughts vs verified facts.

---

## 4. Existing Cloud Dependencies & Duplication Assessment

- **Cloud Dependencies Found (Must NEVER execute in Core Local Reasoning):**
  - `GeminiRESTProvider` (`generativelanguage.googleapis.com`) & `GeminiEmbeddingProvider`
  - `OpenAICompatibleProvider` (`DEFAULT_BASE_URL = "https://api.openai.com/v1"`)
  - Hardcoded `"gemini-2.0-flash"` / `"gemini-1.5-pro"` defaults in `ModelTaskRouter.DEFAULT_MAP`, 4 domain agent `__init__` defaults, and `health_llm()` check for `GEMINI_API_KEY`.
  - Installed `glm-5.3-flash:cloud` tag in local Ollama daemon (`remote_host: https://ollama.com`).
- **Tests Requiring Compatibility Preservation:**
  - `tests/test_llm_provider_adapter.py`, `tests/phase17_2_5/test_model_routing.py`, `tests/phase17_2_7/test_model_routing_and_fallback.py`, `tests/phase17_2_9/test_gemini_provider_repaired.py`, `tests/phase17_3/test_staging_app_integration.py` (`/health/llm` keys: `router == "ModelTaskRouter"`, `circuit_breaker`, `active_mode`).
- **Duplicate Clutter Observed (Untouched per safety rules):** Legacy `*.bak_phase17_*` backup files exist alongside active source files.

---

## 5. Incremental Implementation Plan (Phases 2–9)

1. **Config & Central Model Registry (`packages/config/settings.py`, `packages/providers/ollama.py`, `packages/providers/llm.py`, `packages/providers/__init__.py`):**
   - Implement `OllamaHealthChecker`, `OllamaModelManager`, `OllamaResponseParser`, `OllamaResourceManager`, `OllamaProvider` (sync + async `/api/chat`, streaming + non-streaming, timeout/cancel, EOF/malformed/OOM handling, `num_ctx=4096`, localhost-only, zero cloud fallback) and `CentralModelManager` shared singleton.
2. **Language Controller (`packages/orchestrator/language_controller.py`):**
   - Implement `LanguageController` (VI/EN/CJK detection, explicit switch override, system prompt identity + rules, post-generation language validation, Chinese suppression unless requested, bounded correction retry, preservation of code/lot/technical identifiers).
3. **Reasoning & Tool Orchestration Adapter (`packages/orchestrator/reasoning_engine.py`, `safe_parser.py`):**
   - Implement `DeepSeekReasoningAdapter` separating `thinking`/`<think>` from user-facing output, hardening `SafeLLMParser` against `<think>` tags, validated multi-step tool adapter with loop guard & PolicyGate check.
4. **System Integration & Security (`agents/`, `orchestrator/`, `memory/`, `apps/staging_app.py`, `tools.py`):**
   - Wire `CentralModelManager`, `LanguageController`, `DeepSeekReasoningAdapter`, `GroundedKnowledgeMemory` across Router, Planner, Supervisor, Research/Analysis/Verification/Domain Agents, `AdaptiveReasoningEngine`, `WebSearchFetcherTool` untrusted delimiter guard, and `/health/llm`.
5. **Testing, Real Local Benchmark & Docs (`tests/`, `reports/phase-19.10/`):**
   - Author comprehensive mocked/offline unit tests + live local Ollama integration suite + real `num_ctx=4096` latency/memory benchmark + complete Phases 19.10 docs (`LOCAL_AI_ARCHITECTURE.md`, `OLLAMA_SETUP_WINDOWS.md`, `MODEL_CONFIGURATION.md`, `LANGUAGE_CONTROLLER.md`, `PHASE_19_10_TEST_REPORT.md`, `PHASE_19_10_FINAL_REPORT.md`).
