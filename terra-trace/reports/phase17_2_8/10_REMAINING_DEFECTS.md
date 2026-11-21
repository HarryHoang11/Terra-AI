# PHASE 17.2.8 — REPORT 10: REMAINING DEFECTS & OPERATIONAL CONSTRAINTS

## 1. Executive Summary

This report provides an unvarnished technical register of all defects, discrepancies, and operational boundaries identified during the Phase 17.2.8 audit.

---

## 2. Technical Defect Register

| Defect ID | Severity | Component | Root Cause | Impact |
| :--- | :---: | :--- | :--- | :--- |
| **DEFECT-17.2.8-01** | **CRITICAL** | `packages/providers/llm.py` | Configures unreleased model names `gemini-2.5-flash` and `gemini-2.5-pro`. Deprecation dictionary mutates `gemini-1.5-pro` to `gemini-2.5-pro`. | Any live API call crashes with HTTP 404 Model Not Found. |
| **DEFECT-17.2.8-02** | **HIGH** | `packages/orchestrator/adaptive_reasoning.py` | Critic `REJECTED` verdict does not veto publication (Line 170). | Answers rejected by Critic can still be published if Policy Gate passes. |
| **DEFECT-17.2.8-03** | **HIGH** | `packages/orchestrator/adaptive_reasoning.py` | Claimed calibration penalties ($-0.30, -0.15$) and bounds ($\le 0.20, \le 0.45, \le 0.50$) are missing from code. | Real ECE is 0.2397 (7x higher than claimed < 0.035). UNKNOWN produces confidence 0.90. |
| **DEFECT-17.2.8-04** | **MEDIUM** | `services/retrieval/adaptive_selector.py` | Negative query routing relies on hardcoded string checks `["ảo không tồn tại", "unknown-batch"]`. | Artificially inflates benchmark NDCG; real-world unlisted negative queries bypass abstention. |
| **DEFECT-17.2.8-05** | **MEDIUM** | `benchmarks/phase17_2_7/runner_150.py` | Runner executes all cases using `InMemoryEvidenceRepository()`. | 30 cases declared as `DATABASE_INTEGRATION` never execute against PostgreSQL. |
| **DEFECT-17.2.8-06** | **MEDIUM** | `benchmarks/phase17_2_7/cases_150.json` | Category 7 labels mutated from `strongly_supported` to `directly_verified`. | Benchmark integrity compromise to mask engine output mismatch. |
| **DEFECT-17.2.8-07** | **LOW** | `packages/orchestrator/adaptive_reasoning.py` | Policy Gate evaluation lacks `try...except` guard. | Unhandled database disconnect during evaluation crashes process. |

---

## 3. Operational Constraints

1. **Air-Gapped Sandbox:** Live LLM integration tests cannot run without `GEMINI_API_KEY`.
2. **Missing External OCR Engine:** System OCR relies on mocked harness unless Tesseract binaries are installed on the host OS.
