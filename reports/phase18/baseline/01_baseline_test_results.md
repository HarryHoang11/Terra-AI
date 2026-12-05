# Phase 18.0 — Baseline Test Results & Phase 17.15 Log Reconciliation

**Verification Objective:** Independently execute compilation and full pytest suite without accepting prior reports on faith, and reconcile earlier exit-code-1 logs from Phase 17.15.

---

## 1. Execution Summary

| Check | Exact Command | Exit Code | Result | Evidence |
|---|---|:---:|---|---|
| Bytecode Compilation | `python -m compileall -q apps packages services scripts tests` | `0` | **PASS** | `task-18086` log |
| Full Pytest Suite | `python -m pytest --durations=15` | `0` | **PASS** (**1,113 passed**, 0 failed, 0 skipped, **1 warning**, 126.26s) | `reports/phase18/evidence/baseline_pytest.log` |

## 2. Warning Inventory

- `tests/phase17_3/test_staging_app_integration.py:24`: `StarletteDeprecationWarning: Using httpx with starlette.testclient is deprecated; install httpx2 instead.` (Not suppressed).

## 3. Slowest Tests (Top 5 Baseline)

1. `15.03s` — `tests/phase17_2_17/test_failure_recovery.py::test_database_unavailable_fails_closed`
2. `15.02s` — `tests/test_postgres_integration.py::test_postgres_disconnection_and_bad_url_raises_fail_closed`
3. `11.06s` — `tests/phase17_2_18/test_audit_pooling_resilience.py::TestAuditPoolingResilience::test_database_disconnection_and_reconnection_recovery`
4. `11.02s` — `tests/phase17_2_4/test_database_pooling.py::test_database_unavailable_fail_closed`
5. `10.00s` — `tests/test_persistent_audit_ledger.py::test_fail_closed_on_database_disconnect`

*(Wait time on disconnect retry timeouts accounts for ~67s of the 126.26s runtime.)*

## 4. Phase 17.15 Failure-Log Reconciliation

Earlier Phase 17.15 session logs contained non-zero exit codes during iterative authoring before completion:
1. `tests/test_packaging_and_runtime_boundaries.py` failed in initial TDD runs due to test symbol typos (`AESGCMCryptoEngine` instead of `EnterpriseFieldEncryptor`; `PackagingVisionIngestor` instead of `PackagingLabelIngestionService`; `LocalMock*` instead of `Mock*`; `generate_data_key` instead of `generate_dek`) before correction.
2. `benchmarks/phase17_15/generate_phase17_15_deliverables.py` exited with code `1` once (`ValueError: Invalid format specifier` from unescaped `{}` inside an f-string) before correction and successful re-run.

**Reconciliation Conclusion:** All intermediate authoring defects were resolved prior to Phase 18.0; the independent Phase 18.0 execution confirms **1,113/1,113 tests passing** with exit code `0`.

## 5. Coverage Status

- `coverage.py` is **NOT INSTALLED** on host (`importlib.util.find_spec('coverage') == False`). Line/branch coverage measurement is **BLOCKED** locally; deterministic module execution tests are verified via pytest.
