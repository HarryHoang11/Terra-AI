# Phase 17.2.14 — Repository Release Audit
## Codebase Integrity, Dependency Verification, and Test Execution

**Project:** Terra AI / Terra Trace  
**Repository Path:** `D:\Terra_ai\terra-trace`  
**Git Root:** `D:\Terra_ai`  
**Branch:** `main` (tracked to `origin/main`)  
**Protected Baseline:** `363e99b27102d5a142a8241d2dc8033d59778b60`  
**Current HEAD:** `d44472f198247c79a4fab59a1d1236770651ebe8`  
**Audit Timestamp:** 2026-11-21T20:10:00+07:00  

---

### 1. Git Baseline Verification & Cryptographic Ancestry

The protected baseline commit must be cryptographically verified as an unbroken ancestor of HEAD before any release action:

```powershell
git merge-base HEAD 363e99b27102d5a142a8241d2dc8033d59778b60
```
**Output:**
```
363e99b27102d5a142a8241d2dc8033d59778b60
```
**Determination:** **PASS**. The baseline commit is preserved. No rebasing, branch switching, or destructive Git commands were run.

---

### 2. Runtime Environment & Dependency Lockfiles

- **Python Runtime:** Python `3.14.8` (64-bit Windows AMD64)
- **Dependency Specification:** Defined in `pyproject.toml`
  - Core: `pydantic>=2.0.0`
  - Dev: `pytest>=7.0.0`
- **Installed Core Libraries:**
  - `pydantic 2.14.1`
  - `psycopg 3.3.6` & `psycopg-pool 3.3.3`
  - `starlette 1.10.0`
  - `uvicorn 0.54.0`
  - `httpx 0.28.1`
  - `pgvector 0.5.1`
  - `pytest 9.1.1`

---

### 3. Full Pytest Regression Suite Execution

The complete regression suite was executed across all 44 test modules:

```powershell
& "C:\Users\Admin\AppData\Local\Python\pythoncore-3.14-64\python.exe" -m pytest terra-trace/tests -v --durations=5
```

**Results:**
- **Collected Items:** 991 items
- **Passed:** **991 (100.0%)**
- **Failed:** **0**
- **Skipped:** **0**
- **Errors:** **0**
- **Execution Duration:** 74.67 seconds (0:01:14)

#### Slowest Durations (Top 5):
1. `tests/test_postgres_integration.py::test_postgres_disconnection_and_bad_url_raises_fail_closed` (15.03s — deliberate TCP timeout verification)
2. `tests/phase17_2_4/test_database_pooling.py::test_database_unavailable_fail_closed` (11.01s — connection pool retry backoff)
3. `tests/test_phase12e2_adversarial_suite.py::TestWorkstreamHReliabilityAndObservability::test_bad_database_url_fails_closed` (5.00s)
4. `tests/phase17_2_7/test_adaptive_rag_benchmark.py::test_rag_100_query_benchmark_ndcg_superiority` (4.50s)
5. `tests/test_persistent_audit_ledger.py::test_fail_closed_on_database_disconnect` (4.01s)

---

### 4. Working Tree & Release Remediation Audit

All code modifications are strictly scoped to verified architectural fixes:
- `packages/orchestrator/adaptive_reasoning.py`: Added `tenant_id` propagation from request context to `_formulate_initial_plan` and `get_evidence_for_domain`, eliminating cross-tenant query contamination while preserving multi-tenant isolation.
- `packages/orchestrator/publisher.py`: Centralized publication gate enforcing fail-closed evaluation.
- `services/verifier/policy_gate.py`: Strict domain-scoped identifier integrity and expiration checks.
- `services/retrieval/repository_contract.py`: Thread-safe connection pooling and typed parameter validation.
- `services/retrieval/semantic_retrieval.py`: Cosine similarity querying with 1536-dimensional pgvector index mapping.
