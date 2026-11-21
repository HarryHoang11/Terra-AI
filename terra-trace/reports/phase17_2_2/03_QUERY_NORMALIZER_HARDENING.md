# TERRA TRACE — PHASE 17.2.2: TASK 3 REPORT
## QUERY NORMALIZER HARDENING & ADVERSARIAL RESILIENCE

**Auditor / Verification Lead:** Principal AI Systems Architect & NLP Security Engineer  
**Date:** 2026-11-20  
**Target Module:** `packages/agents/query_normalizer.py`  
**Test Suites:**
- `tests/phase17_2_2/test_query_negation.py` (12 tests)
- `tests/phase17_2_2/test_query_ambiguity.py` (12 tests)
- `tests/phase17_2_2/test_query_false_positives.py` (11 tests)
- `tests/agents/test_query_normalizer.py` (12 tests)  
**Status:** **100% PASS**

---

### 1. Hardening Architecture & Defect Resolution

Phase 17.2.1 revealed several critical gaps in query normalization that allowed evasion through unaccented Vietnamese, silent resolution of ambiguous multi-lot queries, and false-positive extraction of common nouns:

#### 1.1 Unaccented Vietnamese Negation (`FINDING-QN-01`)
- **Fix:** `NEGATION_PREFIX_PATTERN` was updated with comprehensive unaccented phrases:
  ```python
  (?:khong\s+phai|chang\s+phai|dung\s+kiem\s+tra|loai\s+tru|bo\s+qua|tru|khong\s+kiem\s+tra|dung\s+truy\s+van|khong\s+truy\s+van|dung\s+hoi|khong\s+hoi)
  ```
- **Compound Prefix Handling:** Extended prefix boundary matching to include `lô hàng`, `lo hang`, `mã vạch`, `ma vach` so that intermediate noun tokens are not captured into lot codes.

#### 1.2 Dual-Lot Ambiguity Gate (`FINDING-QN-03`)
- **Fix:** Previously `if len(extracted_lots) > 2:` allowed exactly two lots to pass as unambiguous. This was updated to:
  ```python
  if len(extracted_lots) >= 2:
      is_ambiguous = True
      ambiguity_reason = f"Multiple distinct lots found ({extracted_lots}); clarification required. Do not silently resolve."
  ```
- **Supervisor Integration:** In `SupervisorAgent.execute_workflow`:
  ```python
  if norm_params.is_ambiguous and len(norm_params.all_lots) >= 2:
      return AgentWorkflowResult(
          workflow_id=workflow_id,
          status="clarification_required",
          topology=topology,
          user_query=query,
          final_output_text=f"Yêu cầu không rõ ràng: Phát hiện nhiều số lô khác nhau ({', '.join(norm_params.all_lots)})...",
          total_duration_ms=round(duration_ms, 2),
      )
  ```

#### 1.3 Natural Noun Collision Filtering (`FINDING-QN-02`)
- **Fix:** Expanded `COMMON_SKIP_WORDS` with unaccented variants (`sua`, `hang`, `san`, `pham`, `hop`, `chai`, `lo`, `thung`, `goi`, `bich`, `thuoc`, `ngay`, `thang`, `nam`, `gia`, `tien`, `dong`, `don`, `vi`, `so`, `ma`).
- **Short Token Filter:** Added strict rejection for pure alphabetic tokens $\le 4$ characters to prevent words like `sua` or `hang` from being prefixed into `LOT-SUA` or `LOT-HANG`.

#### 1.4 False-Positive Standards, Legal Decrees & Phone Number Filtering
- Added patterns to exclude:
  - ISO standards (`ISO 9001:2015`, `ISO 22000:2018`)
  - QCVN technical regulations (`QCVN 01-1:2018/BYT`)
  - Government decrees (`Nghị định 15/2018/NĐ-CP`)
  - Dates (`20/11/2026`, `2026-11-20`)
  - Phone numbers and hotlines (`0901234567`, `19001234`, `18001234`)
  - Currency values (`150.000 đ`, `500.000 VND`)

---

### 2. Adversarial Test Evidence Summary

| Module | Test File | Scenarios | Status | Pass Rate |
| :--- | :--- | :--- | :--- | :--- |
| **Negation Detection** | `test_query_negation.py` | 12 | **PASS** | 100% (12/12) |
| **Ambiguity Gating** | `test_query_ambiguity.py` | 12 | **PASS** | 100% (12/12) |
| **False-Positive Filtering** | `test_query_false_positives.py` | 11 | **PASS** | 100% (11/11) |
| **Existing Unit Tests** | `test_query_normalizer.py` | 12 | **PASS** | 100% (12/12) |
| **Supervisor Clarification** | `test_supervisor.py` | 11 | **PASS** | 100% (11/11) |

All adversarial and regression tests passed without errors.
