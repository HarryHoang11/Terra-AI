# TERRA AI — PHASE 19.10 VERIFICATION & TEST REPORT

**Execution Date:** 2026-12-01  
**Workspace:** `D:\Terra_ai\terra-trace` (Git root: `D:\Terra_ai`, branch `main`, HEAD `ba2e223058bf5be705ae2fc2acc6827aec9d32f5`)  
**Runtime Under Test:** Ollama `0.40.19` at `http://127.0.0.1:11434`, model `deepseek-r1:8b` (`5.2 GB`, `8.2B`, `Q4_K_M`, `qwen3` family, `num_ctx=4096`)  
**Hardware Host:** Windows | Intel Core i7-9850H | 32 GB RAM (`32,520.8 MB`) | NVIDIA Quadro P2000 (`4,096 MiB` VRAM, Driver `512.36`)

---

## 1. Test Summary Matrix (Executed After Final Code Edit)

| Verification Stream | Scope / Mode | Executed Command / Artifact | Result | Warnings / Notes |
|---|---|---|---|---|
| **Offline, Mocked, DB & Security Regression** | Offline + SQLite/contract/security/agent suites (`1,126` existing) + `13` new unit/adversarial DeepSeek tests (`tests/test_local_deepseek_unit.py`) | `python -m pytest --ignore=tests/test_local_deepseek_integration.py -v` -> [04_full_offline_and_db_regression.log](file:///D:/Terra_ai/terra-trace/reports/phase-19.10/evidence/04_full_offline_and_db_regression.log) | **`1139 passed, 0 failed, 0 skipped`** in `195.96s` (`0:03:15`, exit `0`) | `1` warning (`StarletteDeprecationWarning` on `httpx` in `test_staging_app_integration.py`) |
| **Live Local Ollama Integration Suite** | **Live LLM inference** against local Ollama `127.0.0.1:11434` (`deepseek-r1:8b`, `num_ctx=4096`) | `pytest tests/test_local_deepseek_integration.py -v` -> [05_live_ollama_integration_full.log](file:///D:/Terra_ai/terra-trace/reports/phase-19.10/evidence/05_live_ollama_integration_full.log) | **`9 passed, 0 failed, 0 skipped`** in `1304.89s` (`0:21:44`, exit `0`) | `1` warning (`StarletteDeprecationWarning` on `httpx` in `test_local_deepseek_integration.py`) |
| **Combined Pytest Total** | Offline/mocked + Live local integration | Both suites combined | **`1,148 passed, 0 failed, 0 skipped`** | Zero cloud API calls made (`$0.0` cost) |
| **Hardware & Latency Benchmark (`num_ctx=4096`)** | Live local inference, `nvidia-smi`, `/api/ps`, `psutil` RAM telemetry | [03_hardware_benchmark_4096.json](file:///D:/Terra_ai/terra-trace/reports/phase-19.10/evidence/03_hardware_benchmark_4096.json) | **Exit `0` (`BENCH_4096_OK`)** | `137.29s` wall, `1.58 tok/s`, `43%/57%` GPU/CPU, `$0.0` |
| **Bytecode & Packaging Integrity** | `python -m compileall`, `pip check`, Git working tree audit | [06_final_git_and_package_checks.txt](file:///D:/Terra_ai/terra-trace/reports/phase-19.10/evidence/06_final_git_and_package_checks.txt) | **`COMPILEALL_EXIT: 0`**, **`PIP_CHECK_EXIT: 0`** | `No broken requirements found.` |

---

## 2. Hermetic Unit & Adversarial Test Breakdown (`tests/test_local_deepseek_unit.py` — 13/13 PASSED, Mocked/Offline)

Recorded in [04_full_offline_and_db_regression.log](file:///D:/Terra_ai/terra-trace/reports/phase-19.10/evidence/04_full_offline_and_db_regression.log):

1. `test_ollama_connectivity_and_model_availability_mocked` — Verifies `OllamaHealthChecker` and `OllamaModelManager` local tag discovery using mocked loopback HTTP responses.
2. `test_localhost_security_enforcement_blocks_cloud_and_remote_urls` — Verifies `validate_loopback_url()`, `OllamaProvider(local_only=True)`, and model validation reject public/non-loopback hosts and `:cloud` / paid model identifiers (e.g., `glm-5.3-flash:cloud`).
3. `test_get_llm_provider_defaults_to_local_ollama_without_api_keys` — Verifies `get_llm_provider()` defaults cleanly to `"ollama"` (`http://127.0.0.1:11434`, `deepseek-r1:8b`, `num_ctx=4096`) with zero cloud API keys configured.
4. `test_language_controller_detection_switching_and_chinese_suppression` — Verifies `LanguageController` (`vi` default for ambiguous/typographical input, English detection and explicit language switch override, code/ID preservation, CJK detection/blocking when unrequested, and fail-closed fallback after bounded retries).
5. `test_ollama_non_streaming_and_think_token_isolation` — Verifies `OllamaProvider.generate()` parses `/api/chat` payloads, strips `<think>...</think>` / isolates `message.thinking`, and records `$0.0` cost.
6. `test_ollama_streaming_and_premature_eof_handling` — Verifies NDJSON streaming, chunk reconstruction, and error failure when stream terminates before `"done": true` (premature EOF).
7. `test_ollama_timeout_unavailable_oom_and_malformed_json` — Verifies distinct failure handling for read timeouts, HTTP 404 model missing, OOM errors, and malformed JSON bodies without silent fallback to cloud providers.
8. `test_safe_parser_strips_deepseek_think_tags_for_structured_json` — Verifies `SafeLLMParser.strip_thinking_blocks()` and schema validation cleanly extract JSON wrapped around `<think>...</think>` reasoning text.
9. `test_async_ollama_generation_and_cancellation` — Verifies `OllamaProvider.agenerate()` async execution and proper cleanup/propagation on `asyncio.CancelledError`.
10. `test_deepseek_tool_adapter_loop_prevention_and_security_blocks` — Verifies `DeepSeekToolAdapter` enforces `ALLOWLISTED_TOOLS`, blocks shell/exec/disallowed tools, and aborts repeated tool-call loops.
11. `test_policy_gate_remains_non_bypassable_with_local_llm` — Verifies `PolicyGateEngine` continues blocking unverified/unanchored/cross-tenant payloads downstream regardless of local LLM outputs.
12. `test_untrusted_web_content_injection_isolation` — Verifies `sanitize_untrusted_tool_output()` and `WebSearchFetcherTool` isolate external web text inside `<untrusted_tool_data>` boundaries and scrub prompt-injection patterns.
13. `test_central_model_manager_shares_single_provider_and_resource_limits` — Verifies `CentralModelManager` shares one `OllamaProvider` singleton across `AgentOrchestrator`, domain agents, and `OllamaResourceManager` concurrency/queue limits (`max_concurrency=1`, `max_queue_size=8`, `LLMResourceExhaustedError`).

---

## 3. Live Local Ollama Integration Breakdown (`tests/test_local_deepseek_integration.py` — 9/9 PASSED, Live Runtime)

Recorded verbatim in [05_live_ollama_integration_full.log](file:///D:/Terra_ai/terra-trace/reports/phase-19.10/evidence/05_live_ollama_integration_full.log) against live `http://127.0.0.1:11434`:

1. `test_live_ollama_health_and_model_availability` — Live HTTP probe confirming Ollama daemon reachability and local `deepseek-r1:8b` presence.
2. `test_live_ollama_model_load_4096_and_unload` — Live `/api/chat` warmup at `num_ctx=4096` + `/api/ps` verification + `unload_model()` (`keep_alive=0`).
3. `test_live_deepseek_vietnamese_default_and_cot_isolation` — Live Vietnamese/ID-style prompt confirming Vietnamese answer, zero CJK leakage, and clean isolation of `<think>` / `message.thinking` from returned answer.
4. `test_live_deepseek_english_switching` — Live English prompt + explicit switching confirming English response with zero CJK leakage.
5. `test_live_deepseek_streaming_and_non_streaming` — Live comparison of streaming NDJSON vs non-streaming `/api/chat` responses under `num_ctx=4096`.
6. `test_live_deepseek_async_inference` — Live async `agenerate()` execution against local Ollama.
7. `test_live_deepseek_structured_json_output` — Live JSON-constrained reasoning parsed cleanly through `SafeLLMParser` after `<think>` stripping.
8. `test_live_deepseek_tool_execution_and_policy_gate_preservation` — Live `DeepSeekReasoningEngine` + `DeepSeekToolAdapter` compact tool envelope executing allowlisted `rag_retrieval` while preserving `PolicyGateEngine` and recording `WORKING`-scope trace in `GroundedKnowledgeMemory`.
9. `test_live_staging_app_health_llm_local_mode` — Live `apps/staging_app.py` TestClient check confirming `/health/llm` reports `active_mode: "LOCAL_OLLAMA"`, `local_only: True`, `ollama_reachable: True`, `model_available: True`, `num_ctx: 4096`, `router: "ModelTaskRouter"`.

---

## 4. Measured Hardware Benchmark (`num_ctx=4096`)

From [03_hardware_benchmark_4096.json](file:///D:/Terra_ai/terra-trace/reports/phase-19.10/evidence/03_hardware_benchmark_4096.json) (`2026-12-01T14:18:21Z`):

- **Ollama Loaded Memory (`ollama ps` / `/api/ps`):** `5,986,551,069` bytes (`~6.0 GB` total footprint vs `10 GB` at default `32768`), `size_vram = 2,578,259,640` bytes (`~2.40 GiB`), resulting in **`57% CPU / 43% GPU`** execution split.
- **GPU Telemetry (`nvidia-smi`):** `Quadro P2000, 4096 MiB` total, `3973 MiB` used, `45 MiB` free during inference load, Driver `512.36`.
- **Host RAM Telemetry (`psutil`):** `32,520.8 MB` total, `7,042.3 MB` available (`78.3%` in use).
- **Generation Latency & Throughput:** `137.29s` wall time for `52` prompt tokens and `211` completion tokens (`1.58 tok/s` benchmark; `1.58–4.21 tok/s` observed across phase probes and live streaming checks).
- **CoT Isolation & Cost:** `has_internal_thinking: true`, `thinking_chars_isolated: 603`, `total_cost_usd: 0.0`.

---

## 5. Checks Not Executed / Out of Scope in Phase 19.10

- `ruff` (`not installed` on Windows host — verified in [01_repo_and_runtime_discovery.json](file:///D:/Terra_ai/terra-trace/reports/phase-19.10/evidence/01_repo_and_runtime_discovery.json)).
- Optional `terra-deepseek` custom Ollama model tag creation/execution (documented in [OLLAMA_SETUP_WINDOWS.md](file:///D:/Terra_ai/terra-trace/reports/phase-19.10/OLLAMA_SETUP_WINDOWS.md); live verification ran directly on base local `deepseek-r1:8b`).
- Docker build, Trivy scan, Terraform apply, and remote GitHub Actions CI workflows (not invoked during local Windows Ollama integration phase; no git commit/push/deploy performed).
