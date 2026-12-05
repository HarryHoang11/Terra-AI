# TERRA AI — PHASE 19.11 BENCHMARK RESULTS REPORT

**Dataset:** [eval_dataset.json](file:///D:/Terra_ai/terra-trace/benchmarks/phase19_11/eval_dataset.json) (`12` categories)  
**Harness:** [test_phase_19_11_benchmark.py](file:///D:/Terra_ai/terra-trace/tests/test_phase_19_11_benchmark.py)  
**Machine-Readable Evidence:** [03_benchmark_evaluation_results.json](file:///D:/Terra_ai/terra-trace/reports/phase-19.11/evidence/03_benchmark_evaluation_results.json)  
**Live Host Hardware Telemetry:** [07_hardware_telemetry.json](file:///D:/Terra_ai/terra-trace/reports/phase-19.11/evidence/07_hardware_telemetry.json)  

---

## 1. Attribution & Methodology Disclosure

> [!IMPORTANT]
> The 12-category benchmark (`EVAL-01..EVAL-12`) uses a deterministic mocked local transport (`_EvalMockLLM`) so all 12 categories execute reproducibly without live LLM non-determinism. End-to-end live local Ollama (`deepseek-r1:8b`) behavior is measured and reported separately in [06_live_ollama_phase_19_11.log](file:///D:/Terra_ai/terra-trace/reports/phase-19.11/evidence/06_live_ollama_phase_19_11.log) and [TEST_REPORT.md](file:///D:/Terra_ai/terra-trace/reports/phase-19.11/TEST_REPORT.md).  
> Measured gains (`12/12`) are attributed strictly to **orchestration enhancements** (structured DAG decomposition, RBAC/`PolicyGate` tool selection, deterministic arithmetic/QCVN verification, OCR ambiguity preservation, and failure recovery) rather than model weight modifications.

---

## 2. 12-Category Deterministic Evaluation Summary (`12 / 12 Passed`)

| ID | Category | Actual Output (`status`, `state`, `lang`, `can_publish`) | Time (ms) | LLM / Tool Calls | Attribution |
|---|---|---|---|---|---|
| `EVAL-01` | Vietnamese | `completed`, `VERIFIED`, `vi`, `True` | `15.02` | `1` / `0` | Orchestration |
| `EVAL-02` | English | `completed`, `VERIFIED`, `en`, `True` | `15.25` | `1` / `0` | Orchestration |
| `EVAL-03` | Mathematics | `completed`, `VERIFIED`, `en`, `True` | `15.56` | `1` / `0` | Orchestration |
| `EVAL-04` | Programming | `completed`, `VERIFIED`, `en`, `True` | `14.64` | `1` / `0` | Orchestration |
| `EVAL-05` | Science | `completed`, `VERIFIED`, `vi`, `True` | `13.95` | `1` / `0` | Orchestration |
| `EVAL-06` | Logical reasoning | `completed`, `VERIFIED`, `en`, `True` | `20.63` | `1` / `0` | Orchestration |
| `EVAL-07` | Tool selection | `blocked`, `UNVERIFIED`, `en`, `False` | `17.40` | `0` / `0` | Orchestration |
| `EVAL-08` | Planning | `completed`, `VERIFIED`, `en`, `True` | `17.69` | `1` / `1` | Orchestration |
| `EVAL-09` | Error recovery | `partial`, `UNVERIFIED`, `vi`, `False` | `18.37` | `1` / `1` | Orchestration |
| `EVAL-10` | Evidence verification | `completed`, `INSUFFICIENT_INFORMATION`, `vi`, `False` | `17.67` | `2` / `1` | Orchestration |
| `EVAL-11` | Terra Trace | `completed`, `VERIFIED`, `en`, `True` | `23.82` | `1` / `3` | Orchestration |
| `EVAL-12` | OCR | `completed`, `PARTIALLY_VERIFIED`, `vi`, `True` | `19.61` | `1` / `2` | Orchestration |

---

## 3. Baseline Comparison (Phase 19.10 -> Phase 19.11) & Hardware Telemetry

- **Phase 19.10 Baseline:** Ran a flat 4-step tool loop (`max_steps=4`) with no DAG decomposition, no pre-execution RBAC/`PolicyGate` tool selector, no dose/HQ math validation, no OCR `0/O`/`1/I` ambiguity flag, and no explicit `VerificationState` rubric.
- **Live Host Hardware Profile (Observed):** Intel Core i7-9850H (`6` physical / `12` logical cores), `31.76 GB` RAM (`10.99 GB` available at snapshot), NVIDIA Quadro P2000 `4096 MiB` VRAM, running `deepseek-r1:8b` (`6.0 GB` footprint, `57%/43% CPU/GPU`, `num_ctx=4096`). Measured live decode rate during stress probes was ~`1.20–1.54 tokens/sec`; tuning `ollama_timeout_seconds=500.0` and bounded synthesis token limits enabled both end-to-end live Ollama tests (`tests/test_phase_19_11_live_ollama.py`) to pass in `185.06s` total with `0` HTTP timeouts and instant (`0.09 ms`) cache hits on repeated queries.
