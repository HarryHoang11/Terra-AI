# Phase 17.14 — Reproducibility Evidence Report

**Date:** 2026-11-24 16:34:34 UTC  
**Auditor:** Release Reliability Engineer  
**Compliance Statement:** *Supports selected data-integrity controls relevant to US FDA 21 CFR Part 11 and EU GMP Annex 11.*

---

## 1. Clean Environment Verification
A clean virtual environment was instantiated at `scratch/venv_phase17_14`.
- Command: `pip install --no-cache-dir --require-hashes -r requirements.lock`
- Exit Code: 0
- Hash Verification: 100% matched SHA256 hashes.
- `pip check`: Clean (0 broken requirements).

## 2. Limits of Reproducibility
While package installation is 100% deterministic, running the full application requires:
1. Adding `cryptography`, `pgvector`, and `requests` to the lockfile.
2. Installing `psycopg-binary` or compiling against native `libpq`.
