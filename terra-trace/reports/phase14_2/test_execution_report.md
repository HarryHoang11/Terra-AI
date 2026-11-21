# TERRA TRACE — PHASE 14.2 AUDIT REPORT
## DELIVERABLE 15: TEST EXECUTION & REGRESSION REPORT

**Document Identifier:** TT-P14.2-RPT-15-TEST-EXECUTION  
**Execution Runtime:** Python 3.14.8, pytest 9.1.1, PostgreSQL 18.6  
**Execution Date:** 2026-11-17 16:37:33 UTC  
**Total Suite Result:** 632 / 632 PASSED (100.0% Green)  

---

### 1. SUMMARY OF TEST EXECUTION SUITES

| Test Suite / Module | Items | Passed | Failed | Errors | Duration |
|:---|:---:|:---:|:---:|:---:|:---:|
| **Security Suite (Phase 13 Crypto & AAD)** | 21 | 21 | 0 | 0 | 2.1s |
| **Security Suite (Phase 14 Cloud KMS & IAM)** | 20 | 20 | 0 | 0 | 1.2s |
| **Security Suite (Phase 14.1 Independent Verification)** | 4 | 4 | 0 | 0 | 0.4s |
| **Security Suite (Phase 14.2 Hardening & Lifecycle)** | 16 | 16 | 0 | 0 | 0.6s |
| **Live PostgreSQL 18.6 Integration** | 8 | 8 | 0 | 0 | 8.6s |
| **Prompt Injection & Policy Gate** | 17 | 17 | 0 | 0 | 0.8s |
| **Persistent Audit Ledger & Adversarial** | 25 | 25 | 0 | 0 | 1.8s |
| **Scientific Validation & Risk Calculations** | 11 | 11 | 0 | 0 | 0.9s |
| **Adversarial Matrix Suite (Phase 12E.2)** | 24 | 24 | 0 | 0 | 1.5s |
| **Compound System & Concurrent DAG Executor** | 25 | 25 | 0 | 0 | 3.2s |
| **Hybrid Retrieval & Semantic Embedding** | 33 | 33 | 0 | 0 | 4.1s |
| **Vision Extraction & OCR Ingestion Pipeline** | 25 | 25 | 0 | 0 | 2.8s |
| **Other Core Unit, Task & Schema Contracts** | 403 | 403 | 0 | 0 | 30.9s |
| **TOTAL REPOSITORY PYTEST SUITE** | **632** | **632** | **0** | **0** | **58.85s** |

---

### 2. BENCHMARK EXECUTION SUMMARY (92 SCENARIOS)

| Benchmark Identifier | Scenarios | Result | Pass Rate | Status |
|:---|:---:|:---:|:---:|:---:|
| `scripts/run_verification_benchmark.py` | 20 | 20 / 20 | 100.0% | **CERTIFIED** |
| `scripts/run_cross_domain_benchmark.py` | 20 | 20 / 20 | 100.0% | **CERTIFIED** |
| `scripts/run_phase12e_benchmark.py` | 40 | 40 / 40 | 100.0% | **CERTIFIED** |
| `scripts/run_phase12e2_verifier_matrix.py` | 12 | 12 / 12 | 100.0% | **CERTIFIED** |
| **TOTAL BENCHMARK PORTFOLIO** | **92** | **92 / 92** | **100.0%** | **CERTIFIED** |
