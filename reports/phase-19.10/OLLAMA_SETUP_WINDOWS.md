# Ollama Setup & Local Operations on Windows

**Target Host Profile:**
- OS: Windows
- CPU: Intel Core i7-9850H
- RAM: 32 GB
- GPU: NVIDIA Quadro P2000 (4 GB VRAM, Driver `512.36`)
- Verified Ollama Runtime: `0.40.19` (`C:\Users\Admin\AppData\Local\Programs\Ollama\ollama.EXE`)

---

## 1. Localhost-Only Daemon Binding (Security Requirement)

Ollama binds by default to `127.0.0.1:11434`. Never expose port `11434` (`0.0.0.0`) to LAN or public interfaces.
- Verify `OLLAMA_HOST` is unset or explicitly `127.0.0.1:11434`.
- Terra Trace's [validate_loopback_url](file:///D:/Terra_ai/terra-trace/packages/config/settings.py) and `OllamaProvider(local_only=True)` fail closed if a non-loopback host (`!in {"127.0.0.1", "localhost", "::1"}`) is configured.

---

## 2. Installing / Verifying `deepseek-r1:8b`

```powershell
# Confirm daemon status & installed local weights
ollama --version
ollama list
ollama ps
```

Observed verified local tag:
- `deepseek-r1:8b` (`5.2 GB`, `Q4_K_M`, GGUF `qwen3` family, `8.2B` params, capabilities: `tools`, `thinking`, `completion`).
- Note: Do **not** select `glm-5.3-flash:cloud` (`remote_host: https://ollama.com`); Terra AI explicitly rejects `:cloud` tags under `local_only=True`.

---

## 3. Optional Custom Model (`terra-deepseek`)

To bake `num_ctx 4096` and Terra AI's local-first identity prompt into an optional local alias derived strictly from local `deepseek-r1:8b` (offline, zero extra download):

```dockerfile
# Save as Modelfile.terra-deepseek
FROM deepseek-r1:8b
PARAMETER num_ctx 4096
PARAMETER temperature 0.0
SYSTEM """You are Terra AI, a local-first autonomous AI assistant. Respond in the user's language. Default to Vietnamese. Never output Chinese unless explicitly requested. Provide accurate, structured and evidence-grounded answers."""
```

Create and verify locally:
```powershell
ollama create terra-deepseek -f Modelfile.terra-deepseek
# Optional override in .env.local (untracked):
# TERRA_OLLAMA_MODEL=terra-deepseek
```

---

## 4. Environment Configuration (`.env.local`, gitignored)

Copy `.env.example` to `.env.local` and optionally override local Ollama settings:

```dotenv
TERRA_LLM_PROVIDER=ollama
TERRA_LOCAL_ONLY_LLM=1
TERRA_OLLAMA_BASE_URL=http://127.0.0.1:11434
TERRA_OLLAMA_MODEL=deepseek-r1:8b
TERRA_OLLAMA_NUM_CTX=4096
TERRA_OLLAMA_MAX_CONCURRENCY=1
TERRA_OLLAMA_KEEP_ALIVE=5m
TERRA_DEFAULT_LANGUAGE=vi
```

---

## 5. Health Check Commands

```powershell
curl.exe http://127.0.0.1:11434/api/version
curl.exe http://127.0.0.1:11434/api/tags
ollama ps
nvidia-smi
```
