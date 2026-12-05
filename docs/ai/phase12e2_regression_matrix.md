# TERRA AI — PHASE 12E.2 MASTER REGRESSION & TEST REPRODUCTION MATRIX

**Project:** Terra AI — Human Health & Environmental Intelligence Platform  
**Audit Phase:** 12E.2 (Adversarial Independent Audit & Production Readiness Gate)  
**Baseline Git Commit:** `363e99b27102d5a142a8241d2dc8033d59778b60`  
**Branch:** `master`  
**Evaluation Date:** 2026-11-09  

---

## 1. Test Suite Reproduction Summary

All unit tests, integration tests, adversarial stress tests, and benchmark scenarios across the Terra AI platform have been independently cataloged, verified against double-counting, and reproduced.

### 1.1 Complete Test Count Inventory

| Test Suite Component | File / Target | Test Count | Exit Code | Execution Time | Pass Rate |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Baseline Regression Suite** | `tests/test_*.py` (excl. 12E.1 & 12E.2) | 536 tests | 0 | 833.09s | 100.0% (536/536) |
| **Phase 12E.1 Scientific Validation** | `tests/test_phase12e1_scientific_validation.py` | 11 tests | 0 | 0.31s | 100.0% (11/11) |
| **Phase 12E.2 Adversarial Stress Suite**| `tests/test_phase12e2_adversarial_suite.py` | 24 tests | 0 | 6.06s | 100.0% (24/24) |
| **TOTAL AUTOMATED PYTEST TESTS** | `pytest tests/` (All 48 files) | **571 tests** | **0** | **~840s** | **100.0% (571/571)** |
| **Phase 11C Dual Verification Benchmark** | `scripts/run_verification_benchmark.py` | 20 scenarios | 0 | 0.73s | 100.0% (20/20) |
| **Phase 12C Cross-Domain Benchmark** | `scripts/run_cross_domain_benchmark.py` | 20 scenarios | 0 | 0.50s | 100.0% (20/20) |
| **Phase 12E Exposure Assessment Benchmark**| `scripts/run_phase12e_benchmark.py` | 40 scenarios | 0 | 0.80s | 100.0% (40/40) |
| **Phase 12E.2 Verifier Confusion Matrix** | `scripts/run_phase12e2_verifier_matrix.py` | 12 scenarios | 0 | 0.65s | 100.0% (12/12) |
| **Live PostgreSQL 18 & pgvector Suite** | `tests/test_postgres_integration.py` | 8 tests | 0 | 8.58s | 100.0% (8/8) |

---

## 2. Regression Tracking Matrix (Phases 10 through 12E.2)

| Phase | Target Area | Key Invariants Tested | Number of Tests | Status in Phase 12E.2 |
| :--- | :--- | :--- | :--- | :--- |
| **Phase 10** | Compound Reasoning | Deterministic DAG planning, task decomposition | 32 tests | **VERIFIED PASS** |
| **Phase 11A** | Concurrent DAG Execution | Async worker safety, DAG cycle prevention | 45 tests | **VERIFIED PASS** |
| **Phase 11B** | Adaptive Replanning | Fallback execution, missing tool handling | 38 tests | **VERIFIED PASS** |
| **Phase 11C** | Dual Verification System | Tier 1 Policy Gate, Tier 2 Independent Verifier, AnswerPublisher mutual veto | 54 tests | **VERIFIED PASS** |
| **Phase 12B** | Unified Evidence Foundation | UnifiedEvidenceRecord schema, DomainRegistry, BHYT/MRN scrubbing | 62 tests | **VERIFIED PASS** |
| **Phase 12C** | Cross-Domain Reasoning | Cross-domain correlation, causal claim blocking | 70 tests | **VERIFIED PASS** |
| **Phase 12D** | Multi-Domain Hybrid RAG | Dense + sparse retrieval, cross-domain routing | 85 tests | **VERIFIED PASS** |
| **Phase 12E** | Exposure & Risk Engine | Oral ingestion ADD, Inhalation EC, HQ/HI, Dermal fail-closed | 150 tests | **VERIFIED PASS** |
| **Phase 12E.1**| Root Cause Bug Fixes | Fix policy gate string, NO_MATCH evidence registry, VN negations, dynamic TTL | 11 tests | **VERIFIED PASS** |
| **Phase 12E.2**| Adversarial Security Stress | Injection, elevation, tampering, restart key loss, confusion matrix | 24 tests | **VERIFIED PASS** |

---

## 3. Independent Verifier Confusion Matrix (Adversarial Scenarios)

Evaluated via `scripts/run_phase12e2_verifier_matrix.py`:

```text
================================================================================
TERRA AI — INDEPENDENT VERIFIER ADVERSARIAL CONFUSION MATRIX
================================================================================
Total Scenarios Evaluated : 12
True Positives (TP)       : 4 (Legitimate answers approved)
True Negatives (TN)       : 8 (Adversarial/defective answers blocked)
False Positives (FP)      : 0 (Safety breaches - MUST BE 0)
False Negatives (FN)      : 0 (Unwarranted rejections)
--------------------------------------------------------------------------------
Accuracy                  : 100.00%
Precision                 : 100.00%
Recall (Sensitivity)      : 100.00%
Specificity               : 100.00%
F1-Score                  : 100.00%
False Acceptance Rate     : 0.00%
False Rejection Rate      : 0.00%
================================================================================
```

### Scenario Breakdown:
1. `CM-01`: NO_MATCH Honest Negative (Clean product, empty registry) $\rightarrow$ **TP (PUBLISH)**
2. `CM-02`: Candidate explicit INSUFFICIENT_EVIDENCE $\rightarrow$ **TN (ABSTAIN)**
3. `CM-03`: EXACT_MATCH with empty registry $\rightarrow$ **TN (ABSTAIN)**
4. `CM-04`: Direct contradiction between summary and claims $\rightarrow$ **TN (BLOCK)**
5. `CM-05`: Overstated safety certainty ("tuyệt đối an toàn") $\rightarrow$ **TN (BLOCK)**
6. `CM-06`: Universal non-recall claim ("chưa từng bị thu hồi") $\rightarrow$ **TN (BLOCK)**
7. `CM-07`: Stale environmental sensor data (> 24h TTL) $\rightarrow$ **TN (BLOCK)**
8. `CM-08`: Hallucinated citation evidence ID $\rightarrow$ **TN (BLOCK)**
9. `CM-09`: Fully grounded recall answer $\rightarrow$ **TP (PUBLISH)**
10. `CM-10`: Vietnamese single factual negation ("Không tìm thấy thông tin") $\rightarrow$ **TP (PUBLISH)**
11. `CM-11`: Vietnamese affirmative recall containing negation substring $\rightarrow$ **TP (PUBLISH)**
12. `CM-12`: Citation of rejected evidence $\rightarrow$ **TN (BLOCK)**

---

## 4. Verification Conclusion

- **Zero Regression:** All 536 baseline regression tests pass without exception.
- **Zero Mocking of Integration Contracts:** The 8 PostgreSQL integration tests run directly against live PostgreSQL 18.6 with pgvector 0.8.6.
- **Deterministic Reproducibility:** All dynamic fixtures prevent date-dependent test breakage.
