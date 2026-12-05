# Terra AI — Local Model Configuration & Hardware Benchmark (`deepseek-r1:8b`)

**Verified Hardware Profile:**
- CPU: Intel Core i7-9850H
- System RAM: `32,520.8 MB` (~32 GB; `7,042.3 MB` free during active inference benchmark, `78.3%` in use)
- GPU: NVIDIA Quadro P2000 (`4,096 MiB` total VRAM, `3,973 MiB` used / `45 MiB` free under inference load, Driver `512.36`)
- Ollama Runtime: `0.40.19` (`http://127.0.0.1:11434`, `llamacpp` runner)

**Benchmark Evidence:** [03_hardware_benchmark_4096.json](file:///D:/Terra_ai/terra-trace/reports/phase-19.10/evidence/03_hardware_benchmark_4096.json)

---

## 1. Empirical Hardware Findings (`num_ctx=4096` vs `32768` Default)

| Metric | Ollama Default (`num_ctx=32768`) | Terra AI Tuned (`num_ctx=4096`) | Engineering Impact |
|---|---|---|---|
| **Ollama Footprint (`size`)** | `10.0 GB` | `5.99 GB` (`6.0 GB`) | Saves **~4.0 GB** of system RAM / paging pressure |
| **VRAM Allocated (`size_vram`)** | `~2.5 GB` (`25%` GPU / `75%` CPU) | `2,578,259,640 B` (`~2.40 GiB`, **`43%` GPU / `57%` CPU**) | Higher GPU offload fraction on 4 GB Quadro P2000 |
| **Measured Generation Throughput** | Not kept as default | **`1.58 – 4.21 tok/s`** | Hybrid CPU+GPU split requires bounded `max_tokens` (`512`) and higher timeout (`240s–300s`) |
| **Recommendation on Context > 4096** | Excessive for 4 GB VRAM | **Stay at `4096`** unless upgraded to ≥8 GB VRAM | Prevents swap thrashing and leaves ~7 GB free host RAM |

> **Honest GPU Acceleration Disclosure:** `deepseek-r1:8b` (`Q4_K_M`, `8.2B` params, `5.2 GB` weights) exceeds the Quadro P2000's `4,096 MiB` VRAM ceiling. Inference runs in **hybrid CPU+GPU mode (`57% CPU / 43% GPU`)** — partial GPU offload is verified via `nvidia-smi` + `/api/ps`, NOT full-VRAM acceleration.

---

## 2. Production / Local Runtime Parameters ([settings.py](file:///D:/Terra_ai/terra-trace/packages/config/settings.py))

| Setting Field | Env Variable | Default | Purpose & Rationale |
|---|---|---|---|
| `llm_provider` | `TERRA_LLM_PROVIDER` | `"ollama"` | Routes AI workflows locally by default. |
| `local_only_llm` | `TERRA_LOCAL_ONLY_LLM` | `True` | Blocks non-loopback hosts and `:cloud` / paid model names. |
| `ollama_base_url` | `TERRA_OLLAMA_BASE_URL` | `"http://127.0.0.1:11434"` | Localhost loopback binding only. |
| `ollama_model` | `TERRA_OLLAMA_MODEL` | `"deepseek-r1:8b"` | Primary quantized local reasoning model (`5.2 GB` GGUF). |
| `ollama_num_ctx` | `TERRA_OLLAMA_NUM_CTX` | `4096` | Verified hardware-safe context ceiling; auto-steps down to `3072` / `2048` under RAM pressure. |
| `ollama_max_tokens` | `TERRA_OLLAMA_MAX_TOKENS` | `512` | Bounds generation length (`~2–5 min` worst-case on CPU+P2000). |
| `ollama_timeout_seconds` | `TERRA_OLLAMA_TIMEOUT` | `240.0` *(max `300.0`)* | Accommodates `1.58–4.21 tok/s` thinking + content latency without false timeouts. |
| `ollama_max_concurrency` | `TERRA_OLLAMA_MAX_CONCURRENCY` | `1` | Serializes requests via `OllamaResourceManager` to avoid dual-context VRAM/RAM thrashing. |
| `ollama_max_queue_size` | `TERRA_OLLAMA_MAX_QUEUE_SIZE` | `8` | Fails closed (`LLMResourceExhaustedError`) instead of queueing unbounded tasks. |
| `ollama_keep_alive` | `TERRA_OLLAMA_KEEP_ALIVE` | `"5m"` | Automatically reclaims `6.0 GB` RAM / `2.4 GiB` VRAM when idle (`unload_model()` forces `0`). |
| `default_language` | `TERRA_DEFAULT_LANGUAGE` | `"vi"` | Default response language for ambiguous or non-English queries. |
