# Phase 17.14 — Dependency Lock Completeness Report

**Date:** 2026-11-24 16:34:34 UTC  
**Auditor:** Software Supply Chain Security Specialist  
**Target:** `requirements.in` and `requirements.lock`  
**Compliance Statement:** *Supports selected data-integrity controls relevant to US FDA 21 CFR Part 11 and EU GMP Annex 11.*

---

## 1. Deep Inspection of Codebase Imports vs Lockfile

An AST parse of all 277 `.py` source files in `D:\Terra_ai\terra-trace` was performed to discover all imported top-level modules.

### Findings:
1. **Modules declared in `requirements.in`:**
   - `pydantic`, `psycopg[pool]`, `starlette`, `uvicorn`, `httpx`, `anyio`.
   - Expanded to 17 packages in `requirements.lock`.
2. **Third-party modules imported in codebase but OMITTED from `requirements.lock`:**
   - `cryptography`: Imported in `packages/security/crypto_engine.py` (AES-256-GCM, HMAC, PBKDF2) and `packages/security/kms_provider.py`.
   - `pgvector`: Imported in `services/retrieval/repository_contract.py` and `scripts/release_gate.py`.
   - `requests`: Imported in `packages/providers/embedding.py` and `packages/providers/llm.py`.
   - `PIL` (`Pillow`): Imported in `services/vision/ingestion.py` and vision ingestion test suites.
   - `boto3` / `hvac`: Imported as optional KMS providers in `packages/security/kms_provider.py`.
3. **Runtime Driver Issue with `psycopg`:**
   - `requirements.in` declared `psycopg[pool]>=3.2.0`.
   - In a fresh virtual environment, this installed pure-python `psycopg` without `psycopg-binary` or `psycopg-c`.
   - Attempting to import `apps.staging_app` raised:
     ```
     ImportError: no pq wrapper available.
     Attempts made:
     - couldn't import psycopg 'c' implementation: No module named 'psycopg_c'
     - couldn't import psycopg 'binary' implementation: No module named 'psycopg_binary'
     - couldn't import psycopg 'python' implementation: libpq library not found
     ```

## 2. Dockerfile Inconsistency
`Dockerfile` line 18 contains:
```dockerfile
RUN pip install --no-cache-dir --prefix=/install     pydantic>=2.0.0     "psycopg[pool]>=3.2.0"     starlette>=0.37.0     uvicorn>=0.30.0     httpx>=0.27.0     anyio>=4.0.0
```
It does not install from `requirements.lock` using `--require-hashes`, and does not install `cryptography` or `pgvector`.
