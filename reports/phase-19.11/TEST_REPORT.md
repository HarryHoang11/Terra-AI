# TERRA AI — PHASE 19.11 TEST REPORT

**Execution Host:** Windows 11 (`Intel64 Family 6 Model 158 Stepping 13`, `31.76 GB` RAM, NVIDIA Quadro P2000 `4096 MiB` VRAM, Python `3.14.8`)  
**Local Ollama Daemon:** `http://127.0.0.1:11434`, `deepseek-r1:8b` (`6.0 GB` footprint, `57%/43% CPU/GPU`, `num_ctx=4096`)  

---

## 1. Post-Final-Edit Test Runs Summary (`1,165 Passed, 0 Failed, 0 Skipped`)

Every suite listed below was executed **after the final production/test code edit** with zero skipped assertions:

| Suite Scope | Command Executed | Passed | Failed | Skipped | Duration | Evidence Log |
|---|---|---|---|---|---|---|
| Full Offline, DB & Security Regression (includes `14` Phase 19.11 unit + `12`-case benchmark + `13` Phase 19.10 unit + all Phase 3–18 suites) | `python -m pytest --ignore=tests/test_local_deepseek_integration.py --ignore=tests/test_phase_19_11_live_ollama.py -v --tb=short` | `1154` | `0` | `0` | `136.50s` | [05_full_offline_and_security_regression.log](file:///D:/Terra_ai/terra-trace/reports/phase-19.11/evidence/05_full_offline_and_security_regression.log) |
| Live Local Ollama — Phase 19.11 End-to-End (`test_phase_19_11_live_ollama.py`) | `python -m pytest tests/test_phase_19_11_live_ollama.py -v -s` | `2` | `0` | `0` | `185.06s` | [06_live_ollama_phase_19_11.log](file:///D:/Terra_ai/terra-trace/reports/phase-19.11/evidence/06_live_ollama_phase_19_11.log) |
| Live Local Ollama — Phase 19.10 Integration Regression (`test_local_deepseek_integration.py`) | `python -m pytest tests/test_local_deepseek_integration.py -v -s` | `9` | `0` | `0` | `476.93s` | [06b_live_ollama_phase_19_10.log](file:///D:/Terra_ai/terra-trace/reports/phase-19.11/evidence/06b_live_ollama_phase_19_10.log) |
| **Combined Post-Final-Edit Total** | **All Offline/DB/Security + Live Ollama Suites** | **`1165`** | **`0`** | **`0`** | **`798.49s` summed** | Verified `Exit code 0` across all 3 runs |

> [!NOTE]
> Non-blocking warnings observed during runs: `StarletteDeprecationWarning` (`httpx` / `starlette.testclient`) in FastAPI staging tests.

---

## 2. Static, Dependency & Repository Integrity Checks

- **Bytecode Compilation (`compileall -q apps packages services tests`):** `rc=0` (clean).
- **Dependency Consistency (`pip check`):** `rc=0` (`No broken requirements found.`).
- **Git State Integrity ([08_final_git_and_integrity_check.txt](file:///D:/Terra_ai/terra-trace/reports/phase-19.11/evidence/08_final_git_and_integrity_check.txt)):**
  - `HEAD` unchanged at `ba2e223058bf5be705ae2fc2acc6827aec9d32f5` on branch `main`.
  - Pre-existing staged index entries (`9` items) preserved byte-for-byte against pre-edit baseline ([01_baseline_git_audit.txt](file:///D:/Terra_ai/terra-trace/reports/phase-19.11/evidence/01_baseline_git_audit.txt)). Zero `git add`, `commit`, `push`, `reset`, or history mutation performed.

---

## 3. Live Ollama Tests Breakdown (`11 / 11 Passed`)

### Phase 19.11 Live Suite (`tests/test_phase_19_11_live_ollama.py` — `185.06s`)
1. `test_live_phase_19_11_complex_recall_decomposition_and_verification`: End-to-end Vietnamese recall analysis for `LOT-LIVE-1911` with `EV-LIVE-1911-A`, DAG `COMPLEX` planning, live `deepseek-r1:8b` synthesis, `VerificationState.VERIFIED`, `PolicyGate` approval (`can_publish=True`), zero `<think>` exposure, and `cost_usd=0.0`.
2. `test_live_phase_19_11_english_grounded_cache_and_anti_fabrication`: Verified missing-evidence lot `LOT-NONEXISTENT-9999` returns `VerificationState.INSUFFICIENT_INFORMATION` with `can_publish=False`, verified live English bug analysis (`q_math`) succeeds (`status="completed"`), and verified repeated invocation returns via `IntermediateResultCache` (`cache_hits >= 1`, `llm_calls=0`, `inference_ms=0.0`).

### Phase 19.10 Live Suite (`tests/test_local_deepseek_integration.py` — `476.93s`)
All 9 live checks passed (`health_and_model_availability`, `model_load_4096_and_unload`, `vietnamese_default_and_cot_isolation`, `english_switching`, `streaming_and_non_streaming`, `async_inference`, `structured_json_output`, `tool_execution_and_policy_gate_preservation`, `staging_app_health_llm_local_mode`).
