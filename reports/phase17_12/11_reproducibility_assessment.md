# Phase 17.12 — Clean-Room Reproducibility Assessment

**Generated:** 2026-11-24T14:23:27.636970+00:00  
**Auditor:** Independent QA Auditor & DevSecOps Lead  
**Objective:** Reproducibility Verification for External Auditors

---

## 1. Clean-Room Reproduction Procedure

An independent engineer can cleanly reproduce this entire verification using the following protocol:

### Step 1: VCS Checkout & Ancestry Validation
```bash
git clone <repo_url> terra-trace && cd terra-trace
git checkout ba2e223058bf5be705ae2fc2acc6827aec9d32f5
git merge-base 363e99b27102d5a142a8241d2dc8033d59778b60 HEAD
# Must output: 363e99b27102d5a142a8241d2dc8033d59778b60
```

### Step 2: Environment Initialization
```bash
python -m venv .venv
# On Windows:
.venv\Scripts\activate
# On Linux/macOS:
source .venv/bin/activate

pip install -e ".[dev]" psycopg[pool] uvicorn starlette httpx anyio
```

### Step 3: Local Database Setup
Ensure PostgreSQL 18.6 is running on Port 2402 with `pgvector 0.8.6`:
```sql
CREATE DATABASE terra_ai_test;
\c terra_ai_test
CREATE EXTENSION IF NOT EXISTS vector;
```

### Step 4: Full Test Suite Execution
```bash
python -m compileall packages services apps tests benchmarks
python -m pytest -q
# Asserts: 1106 passed in ~132-146s
```

### Step 5: Independent Secret Scanner Execution
```bash
python benchmarks/phase17_12/run_secret_scanner_comparison.py
# Asserts: 0 confirmed real secrets across working tree and history
```

---

## 2. Compliance Phrasing
*Supports selected data-integrity controls relevant to US FDA 21 CFR Part 11 and EU GMP Annex 11.*
