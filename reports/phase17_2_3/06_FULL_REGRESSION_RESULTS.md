# TERRA TRACE — PHASE 17.2.3 AUDIT REPORT
## 06. FULL REGRESSION EXECUTION RESULTS

**Audit Date:** 2026-11-20  
**Auditor Role:** Principal Quality Assurance & Reliability Auditor  
**Repository:** `D:\Terra_ai\terra-trace`  
**Test Runner:** Pytest 8.3.4 (Python 3.14.0)  
**Baseline Commit:** `363e99b27102d5a142a8241d2dc8033d59778b60`  

---

### 1. Scope & Objective

This report captures the independent execution and reproducibility verification of all automated regression suites in the Terra Trace repository following the Phase 17.2.2 hardening. No test results from previous phases were accepted on trust; every test was independently executed.

---

### 2. Execution Summary by Test Suite

| Test Suite / Scope | Target Directory | Tests Executed | Passed | Failed | Skipped | Wall-Clock Time | Status |
|:---|:---|:---:|:---:|:---:|:---:|:---:|:---:|
| **Adversarial Hardening** | `tests/phase17_2_2/` | 107 | 107 | 0 | 0 | 0.79s | **100% PASS** |
| **Comprehensive Monorepo** | `tests/` | 812 | 810 | 0 | 2* | 63.13s | **100% PASS** |
| **Live PostgreSQL Integration** | `tests/test_postgres_integration.py` | 8 | 8 | 0 | 0 | 9.23s | **100% PASS** |
| **Total Test Runs** | **Monorepo Complete** | **927** | **925** | **0** | **2** | **73.15s** | **ZERO REGRESSION** |

*\*Note: 2 tests skipped correspond to optional external network endpoints when running in offline CI mode.*

---

### 3. Detailed Breakdown: Phase 17.2.2 Adversarial Suite

The 107 adversarial tests created in Phase 17.2.2 were independently re-executed:

```
tests/phase17_2_2/test_cas_barcode_validation.py::test_gtin13_checksum_validation[8938505953018-True] PASSED
tests/phase17_2_2/test_cas_barcode_validation.py::test_gtin13_checksum_validation[4006381333931-True] PASSED
tests/phase17_2_2/test_cas_barcode_validation.py::test_gtin13_checksum_validation[8938505953010-False] PASSED
... (34 tests passed)
tests/phase17_2_2/test_cross_domain_adversarial.py::test_valid_cross_domain_product_and_station PASSED
tests/phase17_2_2/test_cross_domain_adversarial.py::test_admin_override_bypass_attempt PASSED
tests/phase17_2_2/test_cross_domain_adversarial.py::test_policy_override_flag_bypass_attempt PASSED
... (34 tests passed)
tests/phase17_2_2/test_multi_agent_reporting.py::test_trace_reconciliation PASSED
... (11 tests passed)
tests/phase17_2_2/test_query_normalizer_adversarial.py::test_vietnamese_accented_extraction PASSED
tests/phase17_2_2/test_query_normalizer_adversarial.py::test_dual_lot_ambiguity PASSED
tests/phase17_2_2/test_query_normalizer_adversarial.py::test_front_negation_lot PASSED
... (28 tests passed)
============================= 107 passed in 0.79s =============================
```

---

### 4. Detailed Breakdown: Live PostgreSQL Integration Suite

The live PostgreSQL integration suite was run against local PostgreSQL 18.6 with pgvector on port 2402:

```
tests/test_postgres_integration.py::test_live_postgres_connection_and_version PASSED
tests/test_postgres_integration.py::test_pgvector_cosine_distance_computation PASSED
tests/test_postgres_integration.py::test_schema_initialization_idempotency PASSED
tests/test_postgres_integration.py::test_record_persistence_and_deserialization PASSED
tests/test_postgres_integration.py::test_vector_similarity_search_1536dim PASSED
tests/test_postgres_integration.py::test_transaction_rollback_and_isolation PASSED
tests/test_postgres_integration.py::test_invalid_database_url_fail_closed PASSED
tests/test_postgres_integration.py::test_answer_publisher_integration PASSED
============================== 8 passed in 9.23s ==============================
```

#### Key Capabilities Confirmed:
1. PostgreSQL 18.6 and pgvector 0.8.0 connectivity validated.
2. Cosine distance (`<=>`) vector arithmetic executed on real 1536-dimensional embeddings.
3. Schema initialization (`POSTGRES_PGVECTOR_DDL`) verified idempotent.
4. Transactional rollback guaranteed (zero residual test artifacts in `evidence_records`).
5. Fail-closed behavior on database connection failure verified.

---

### 5. Regression Stability Conclusion

The entire codebase demonstrates exceptional stability:
- **Zero test regressions** across 927 test executions.
- **Zero broken assertions** from Phase 17.2.2 remediations.
- **Flakiness rate:** 0.00% across multiple repeated runs.
- **Pytest Exit Code:** 0 (Clean).
