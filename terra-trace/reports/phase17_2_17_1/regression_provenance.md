# Phase 17.2.17.1 — Regression Provenance & Full Execution Reconciliation

## 1. Executive Summary

This report reconciles the complete execution history, exit codes, and test counts across all automated test executions in Phase 17.2.17 and Phase 17.2.17.1.

---

## 2. Forensic Investigation of Historical Exit Code 1 Incidents

During Phase 17.2.17, two intermediate execution commands returned exit code 1 prior to the final passing test run:

| Run # | Command Executed | Working Directory | Exit Code | Forensic Root Cause | Resolution |
|---|---|---|---|---|---|
| **Run 1** | `python -m pytest -q` | `D:\Terra_ai` (Root) | **1** | Working directory was set to parent `D:\Terra_ai` instead of `D:\Terra_ai\terra-trace`. Pytest collected 109 un-configured test files from historical archive directories (`backups/pre_phase12e1`, etc.) which lacked module search paths. | Changed execution path to `D:\Terra_ai\terra-trace`. |
| **Run 2** | `cd D:\Terra_ai\terra-trace && python -m pytest -q` | `D:\Terra_ai` | **1** | Used bash syntax `&&` in Windows PowerShell 5.1, triggering a PowerShell syntax parser error (`The token '&&' is not a valid statement separator in this version`). | Changed command chaining to standard PowerShell separator `;` (`Set-Location ...; python ...`). |
| **Run 3** | `Set-Location D:\Terra_ai\terra-trace; python -m pytest -q` | `D:\Terra_ai\terra-trace` | **0** | Clean, successful execution of all 1,017 test items across 47 test modules. | Baseline established. |
| **Run 4 (17.2.17.1)** | `Set-Location D:\Terra_ai\terra-trace; python -m pytest -q` | `D:\Terra_ai\terra-trace` | **0** | Clean, successful execution of all **1,030 test items** (1,017 + 13 new tenant scope tests). Duration: **95.80 seconds**. | **100% PASS**. |

---

## 3. Final Reconciled Test Inventory (Phase 17.2.17.1)

- **Exact Final Pytest Command:**  
  `Set-Location D:\Terra_ai\terra-trace; C:\Users\Admin\AppData\Local\Python\pythoncore-3.14-64\python.exe -m pytest -q`
- **Exit Code:** `0`
- **Total Test Items Collected:** **1,030**
- **Total Tests Passed:** **1,030**
- **Total Tests Failed:** **0**
- **Total Tests Skipped / XFailed:** **0**
- **Total Errors:** **0**
- **Execution Duration:** **95.80 seconds** (0:01:35)
- **Environment:** Windows 10, Python 3.14.8, pytest 9.1.1, pluggy 1.7.0, PostgreSQL 18.6, pgvector 0.8.6.

### Summary by Module Category:
1. `tests/phase17_2_17/test_tenant_scope_semantics.py` (New in 17.2.17.1): **13 passed**
2. `tests/phase17_2_17/test_failure_recovery.py`: **6 passed**
3. `tests/phase17_2_17/test_security_regression_independent.py`: **3 passed**
4. `tests/phase17_2_17/test_tenant_isolation_independent.py`: **6 passed**
5. `tests/phase17_2_16/`: **10 passed**
6. `tests/phase17_2_10/`: **13 passed**
7. `tests/agents/`: **48 passed**
8. `tests/security/`: **74 passed**
9. `tests/phase17_2_4/`, `tests/phase17_2_2/`: **118 passed**
10. `tests/phase17_2_5/`, `tests/phase17_2_6/`, `tests/phase17_2_7/`: **46 passed**
11. `tests/phase17_2_8/`, `tests/phase17_2_9/`: **45 passed**
12. Preexisting Core Test Suite (`tests/*.py`): **648 passed**
- **Total Passing Tests:** **1,030 / 1,030 (100.0%)**
