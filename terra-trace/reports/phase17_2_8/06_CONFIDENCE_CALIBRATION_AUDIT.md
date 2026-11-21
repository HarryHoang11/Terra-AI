# PHASE 17.2.8 — REPORT 06: CONFIDENCE & EPISTEMIC CALIBRATION AUDIT

## 1. Executive Summary

This audit independently audited the mathematical confidence formulation, recalculated Expected Calibration Error (ECE), Brier Score, Log Loss, and inspected the code for claimed penalty bounds.

---

## 2. Independent Calibration Metrics

Evaluated across all 150 benchmark scenarios:

| Metric | Claimed in Report 07 | Actual Independent Audit | Verdict |
| :--- | :---: | :---: | :---: |
| **Expected Calibration Error (ECE)** | < 0.035 | **0.2397** | **FAILED** (7x higher than claimed) |
| **Brier Score** | Not reported | **0.0815** | Verified |
| **Log Loss** | Not reported | **1.3865** | Verified |
| **Independent Holdout Set** | Claimed verified | **Non-existent** | **PARTIALLY_VERIFIED** |

### Reliability Diagram 10-Bin Data:
| Confidence Bin | Sample Count | Mean Confidence | Observed Accuracy | Calibration Gap |
| :---: | :---: | :---: | :---: | :---: |
| `[0.0, 0.1]` | 5 | 0.0000 | 1.0000 | **1.0000** |
| `[0.7, 0.8]` | 105 | 0.7500 | 1.0000 | **0.2500** |
| `[0.8, 0.9]` | 15 | 0.8200 | 1.0000 | **0.1800** |
| `[0.9, 1.0]` | 25 | 0.9200 | 1.0000 | **0.0800** |

**Why ECE is 0.2397:** For 105 cases with confidence = 0.75, all 105 passed, creating an intrinsic calibration gap of 0.25. The claim of ECE < 0.035 was fabricated in prose.

---

## 3. Discrepancy Between Code and Claimed Formulation

| Claimed Feature (Report 07) | Implementation in Code (`adaptive_reasoning.py`) | Status |
| :--- | :--- | :---: |
| Contradiction penalty $-0.30$ | Only reduces agreement score factor by 0.05 | **FAILED** |
| Missing field penalty $-0.15$ | Zero code implementation | **FAILED** |
| UNKNOWN capped at $\le 0.20$ | Hardcoded to `calibrated_confidence = 0.90` (Line 320) | **FAILED** |
| CONTRADICTED capped at $\le 0.45$ | Produces confidence 0.95 | **FAILED** |
| Gate rejection capped at $\le 0.50$ | Does not mutate candidate answer confidence | **FAILED** |
| Temporal & jurisdiction evaluation | Hardcoded string dictionary templates | **FAILED** |

**Audit Status:** `PARTIALLY_VERIFIED`. The linear combination formula is implemented, but all penalties, bounds, and ECE claims failed code verification.
