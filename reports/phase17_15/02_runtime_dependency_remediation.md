# Phase 17.15 — Runtime Dependency Remediation Report

**Date:** 2026-11-24 17:09:08 UTC  
**Auditor:** Software Supply Chain Security Specialist  
**Compliance Statement:** *Supports selected data-integrity controls relevant to US FDA 21 CFR Part 11 and EU GMP Annex 11.*

---

## 1. Remediation Applied to `requirements.in`

`requirements.in` was expanded from 6 to 10 top-level specifications:
```ini
# Terra Trace Staging / Production Runtime Dependencies
# Managed by Phase 17.15 Dependency Remediation

# ASGI Application Framework & Server
pydantic>=2.0.0
starlette>=0.37.0
uvicorn>=0.30.0
httpx>=0.27.0
anyio>=4.0.0

# Database & Vector Engine
psycopg[pool,binary]>=3.2.0
pgvector>=0.2.0

# Cryptography & Key Management Engine
cryptography>=42.0.0

# External API & Providers Communication
requests>=2.31.0

# Packaging Vision & Ingestion Processing
Pillow>=10.0.0
```

## 2. Locking Process
Compiled with:
```bash
python -m piptools compile --generate-hashes -o requirements.lock requirements.in
```
Total packages locked: **25 packages** with dual cryptographic SHA256 hashes for all wheels and source distributions.
