# Phase 17.15 — Dependency Inventory Report

**Date:** 2026-11-24 17:09:08 UTC  
**Auditor:** Principal Python Packaging Engineer  
**Compliance Statement:** *Supports selected data-integrity controls relevant to US FDA 21 CFR Part 11 and EU GMP Annex 11.*

---

## 1. Complete Codebase Dependency Classification

Every third-party package imported in `D:\Terra_ai\terra-trace` was categorized based on its actual usage and runtime requirement:

| Package (Import / PyPI) | Importing Files | Usage Category | Required by Staging App |
|---|---|---|:---:|
| `pydantic` / `pydantic` | All schemas, contracts, settings | **Production Runtime** | **YES** |
| `starlette` / `starlette` | `apps/staging_app.py`, middleware | **Production Runtime** | **YES** |
| `uvicorn` / `uvicorn` | ASGI server entrypoint | **Production Runtime** | **YES** |
| `httpx` / `httpx` | HTTP client probes | **Production Runtime** | **YES** |
| `anyio` / `anyio` | Async event loop & threading | **Production Runtime** | **YES** |
| `psycopg` / `psycopg` | Postgres database client | **Production Runtime** | **YES** |
| `psycopg_pool` / `psycopg-pool` | Connection pooling | **Production Runtime** | **YES** |
| `psycopg_binary` / `psycopg-binary`| Precompiled C extension with embedded libpq | **Production Runtime** | **YES** |
| `pgvector` / `pgvector` | `services/retrieval/repository_contract.py` | **Production Runtime** | **YES** |
| `cryptography` / `cryptography` | `packages/security/crypto_engine.py` | **Production Runtime** | **YES** |
| `requests` / `requests` | `packages/providers/embedding.py`, `llm.py` | **Production Runtime** | **YES** |
| `PIL` / `Pillow` | `services/vision/ingestion.py` | **Production Runtime (Vision)** | **NO (Optional Service)** |
| `boto3` / `boto3` | `packages/security/kms_provider.py` | **Optional KMS Provider** | **NO (Dynamic Import)** |
| `hvac` / `hvac` | `packages/security/kms_provider.py` | **Optional KMS Provider** | **NO (Dynamic Import)** |
| `numpy` / `numpy` | `benchmarks/` runner scripts | **Benchmarking / Evaluation** | **NO** |
| `psutil` / `psutil` | `benchmarks/` resource scripts | **Benchmarking / Diagnostics** | **NO** |
| `pytest` / `pytest` | `tests/` directory | **Development / Testing** | **NO** |
