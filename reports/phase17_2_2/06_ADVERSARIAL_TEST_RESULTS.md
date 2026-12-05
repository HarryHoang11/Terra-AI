# TERRA TRACE — PHASE 17.2.2: TASK 6 REPORT
## INDEPENDENT ADVERSARIAL TEST SUITE EXECUTION RESULTS

**Auditor / Verification Lead:** Principal AI Systems Auditor & Security Verification Lead  
**Date:** 2026-11-20  
**Test Suite Directory:** `tests/phase17_2_2/`  
**Execution Command:** `pytest terra-trace/tests/phase17_2_2/ -v`  
**Overall Verdict:** **107 PASSED, 0 FAILED (100% SUCCESS)**  

---

### 1. Test Suite Breakdown & Coverage Matrix

An independent suite of 107 adversarial regression tests was authored to verify the fixes for all Phase 17.2.1 findings and challenge boundary conditions:

```
============================= test session starts =============================
platform win32 -- Python 3.14.8, pytest-9.1.1, pluggy-1.7.0
rootdir: D:\Terra_ai\terra-trace
collected 107 items

tests/phase17_2_2/test_barcode_validation.py .....................      [ 19%] (21 tests)
tests/phase17_2_2/test_cas_validation.py ..................             [ 36%] (18 tests)
tests/phase17_2_2/test_multi_agent_reporting.py ...........             [ 46%] (11 tests)
tests/phase17_2_2/test_policy_gate_cross_domain.py ....................  [ 67%] (22 tests)
tests/phase17_2_2/test_query_ambiguity.py ............                  [ 78%] (12 tests)
tests/phase17_2_2/test_query_false_positives.py ...........             [ 88%] (11 tests)
tests/phase17_2_2/test_query_negation.py ............                   [100%] (12 tests)

============================= 107 passed in 0.79s =============================
```

---

### 2. Module-by-Module Summary

#### 2.1 `test_policy_gate_cross_domain.py` (22 Tests) — PASS
- Verified domain-scoped identifier classification for product, environmental, substance, and clinical domains.
- Successfully verified that compound multi-domain queries pass when identifiers match their respective domains (eliminating false `LOT_MISMATCH` rejections).
- Preserved strict fail-closed blocking when identifiers mismatch within a domain, when citations reference ghost evidence (`UNKNOWN_EVIDENCE_ID`), or when evidence has draft/unapproved review status (`SOURCE_INVALID`).
- Verified zero-trust tamper resistance against `admin_override` and `llm_authorized` bypass attempts.

#### 2.2 `test_query_negation.py` (12 Tests) — PASS
- Verified accented Vietnamese negation (`không phải`, `đừng kiểm tra`, `loại trừ`).
- Verified unaccented Vietnamese negation (`khong kiem tra`, `dung kiem tra`, `loai tru`, `bo qua`).
- Verified English negation phrases (`do not check`, `exclude`).
- Verified that negated lots are isolated in `negated_lots` and never populate `res.lot` or `res.all_lots`.
- Verified extraction when only a negated lot is present in the query.

#### 2.3 `test_query_ambiguity.py` (12 Tests) — PASS
- Verified single lot queries remain unambiguous.
- Verified dual-lot queries (`Kiểm tra cả hai lô LOT-A và LOT-B`) trigger `is_ambiguous=True` and populate `ambiguity_reason`.
- Verified three-lot queries trigger ambiguity.
- Verified duplicate mentions of the same lot are cleanly deduplicated without false ambiguity.
- Verified conflicting metadata sets `has_conflict=True` while maintaining metadata precedence.
- Verified SupervisorAgent intercepts ambiguous queries and returns `status="clarification_required"`.

#### 2.4 `test_cas_validation.py` (18 Tests) — PASS
- Verified valid CAS numbers across 5 reference compounds (Formaldehyde, Arsenic, Water, Ethanol, Caffeine).
- Verified check digit verification: corrupted check digits (`50-00-9`, `7440-38-9`) are rejected into `invalid_identifiers`.
- Verified prefix stripping (`CAS 50-00-0`, `cas: 7440-38-2`, `CAS-64-17-5` normalize to pure canonical numeric string).
- Verified malformed syntax handling (missing hyphens, incorrect segment lengths, alphabetic characters).

#### 2.5 `test_barcode_validation.py` (21 Tests) — PASS
- Verified valid GS1 barcodes: EAN-13, EAN-8, UPC-A (12 digits), GTIN-14.
- Verified check digit calculation: rejected invalid check digits (`8935049500019`, `8931111111111`, `12345671`, `012345678904`).
- Verified invalid length rejections (7, 9, 10, 11, 15 digits).
- Verified non-numeric string filtering.
- Verified Query Normalizer integration routes invalid barcodes to `invalid_identifiers` and leaves `res.barcode` as `None`.

#### 2.6 `test_query_false_positives.py` (11 Tests) — PASS
- Verified unaccented common nouns (`sua`, `hang`, `san pham`, `hop`, `chai`, `lo`) do not collide with lot extraction.
- Verified ISO standards (`ISO 9001:2015`, `ISO 22000:2018`) are not extracted as barcodes or lots.
- Verified legal decrees (`Nghị định 15/2018/NĐ-CP`) and circulars are filtered.
- Verified dates (`20/11/2026`, `2026-11-20`) are not extracted as barcodes.
- Verified hotline phone numbers (`0901234567`, `19001234`) are not extracted as barcodes.
- Verified currency amounts (`150.000 đ`, `500.000 VND`) are filtered.
- Verified conversational queries without entity identifiers return clean empty results.

#### 2.7 `test_multi_agent_reporting.py` (11 Tests) — PASS
- Verified `multi_agent_execution_traces.json` contains exactly 5 operational scenarios.
- Verified correlation IDs for Scenarios A, B, C, D, E.
- Verified Scenario D is classified as `BLOCKED / REJECTED` due to HIPAA privacy boundaries.
- Verified Scenario E is classified as `BLOCKED` due to Policy Gate product recall interception.
- Verified Markdown documentation `03_MULTI_AGENT_EXECUTION_PROOF.md` faithfully reflects the underlying JSON evidence.
