# Phase 17.11 — Regression Results & Comparative Analysis

**Generated:** 2026-11-24T13:27:40.016749+00:00  
**Auditor:** Independent Verification QA Engineer  
**Execution Command:** `python -m pytest -q`  
**Status:** VERIFIED BY EXECUTION (100% PASS)

---

## 1. Execution Summary

```powershell
PS D:\Terra_ai\terra-trace> python -m pytest -q
================= 1106 passed, 1 warning in 132.25s (0:02:12) =================
```

- **Total Tests:** 1,106.
- **Passed:** 1,106 (100%).
- **Failed:** 0.
- **Skipped:** 0.
- **Warnings:** 1 (Third-party StarletteDeprecationWarning regarding httpx).
- **Execution Time:** 132.25 seconds.
- **Database Engine:** PostgreSQL 18.6 with pgvector 0.8.6 on Port 2402.

---

## 2. Comparison with Phase 17.10

| Metric | Phase 17.10 | Phase 17.11 | Delta | Evaluation |
|---|---|---|---|---|
| Total Tests | 1,106 | 1,106 | 0 | Perfect Parity |
| Passed | 1,106 | 1,106 | 0 | Zero Regressions |
| Failed | 0 | 0 | 0 | Zero Defects |
| Execution Time | 146.54s | 132.25s | -14.29s | 9.7% Faster |
| Compileall Errors | 0 | 0 | 0 | Clean |

---

## 3. Compliance Phrasing
*Supports selected data-integrity controls relevant to US FDA 21 CFR Part 11 and EU GMP Annex 11.*
