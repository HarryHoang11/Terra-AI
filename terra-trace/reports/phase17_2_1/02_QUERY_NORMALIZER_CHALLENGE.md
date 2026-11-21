# TERRA TRACE — PHASE 17.2.1: TASK 2 REPORT
## QUERY NORMALIZER ADVERSARIAL AUDIT & CHALLENGE MATRIX

**Auditor:** Principal AI Systems Auditor & NLP Security Engineer  
**Date:** 2026-11-20  
**Target Module:** `packages/agents/query_normalizer.py`  
**Test Suite:** `scripts/audit_task2_query_normalizer_adversarial.py` (16 adversarial scenarios)

---

### 1. Adversarial Test Matrix (16 Scenarios)

An independent adversarial harness tested `packages/agents/query_normalizer.py` across 16 rigorous edge cases without modifying the implementation:

| # | Test Scenario | Query Input & Context | Extracted Identifiers | Behavior & Audit Assessment | Status |
| :- | :--- | :--- | :--- | :--- | :--- |
| **1** | Valid lot code | `"Kiem tra lo LOT-TH-2026-088"` | `lot: LOT-TH-2026-088` | Standard canonical extraction. | **VERIFIED** |
| **2** | Lot in negation (unaccented) | `"Khong kiem tra lo LOT-OLD-999, hay kiem tra lo LOT-NEW-111"` | `lot: LOT-OLD-999`<br>`negated_lots: []` | **FAIL (FALSE NEGATIVE ON NEGATION):** `LOT-OLD-999` not negated because regex requires accented `không`. | **FAILED** |
| **2b**| Lot in negation (accented) | `"Không kiểm tra lô LOT-OLD-999, hãy kiểm tra lô LOT-NEW-111"` | `lot: LOT-NEW-111`<br>`negated_lots: ['LOT-OLD-999']` | Accented negation correctly filters `LOT-OLD-999`. | **VERIFIED** |
| **3** | Lot in quotes | `'Vui long xem xet lo "LOT-QUOTED-456"'` | `lot: LOT-QUOTED-456` | Quotes stripped cleanly. | **VERIFIED** |
| **4** | Conflicting / Dual lots | `"Kiem tra ca hai lo LOT-A-123 va lo LOT-B-999"` | `lot: LOT-A-123`<br>`is_ambiguous: False` | **FAIL (AMBIGUITY THRESHOLD BUG):** Arbitrarily picks first lot; does not flag ambiguity (`len > 2` check). | **FAILED** |
| **5** | Valid barcode (EAN-13) | `"Tra cuu ma vach 8934567890123"` | `barcode: 8934567890123` | Correct numeric extraction. | **VERIFIED** |
| **6** | Barcode wrong checksum | `"Tra cuu ma vach 8934567890128"` | `barcode: 8934567890128` | **LIMITATION:** Check digit Mod 10 not validated; regex length check only. | **NOTE** |
| **7** | Valid CAS number | `"Kiem tra chat formaldehyde CAS 50-00-0"` | `substance_id: cas 50-00-0` | Captured, but includes `"cas "` prefix. | **VERIFIED** |
| **8** | CAS wrong checksum | `"Kiem tra chat formaldehyde CAS 50-00-9"` | `substance_id: cas 50-00-9` | **LIMITATION:** CAS checksum formula not evaluated; regex only. | **NOTE** |
| **9** | Metadata differs from query | Query: `LOT-QUERY-2`, Meta: `LOT-META-1` | `lot: LOT-META-1`<br>`has_conflict: True` | Metadata takes priority; conflict logged. | **VERIFIED** |
| **10**| Metadata missing fields | Query: `LOT-TH-01`, Meta: `{}` | `lot: LOT-TH-01` | Falls back gracefully to query extraction. | **VERIFIED** |
| **11**| Multiple identifier types | Lot, Barcode, CAS, Station in one query | Extracted all 4 types simultaneously | Multi-entity resolution active. | **VERIFIED** |
| **12**| Random string resembling ID | `"ISO 9001:2015 ngay 20/11/2026 gia 150.000 d sdt 0912345678"` | `lot: None, barcode: None` | False-positive filters work (ISO, date, phone excluded). | **VERIFIED** |
| **13**| Vietnamese no accents | `"Kiem tra lo sua LOT-TH-2026-088 chat luong the nao"` | `all_lots: ['LOT-TH-2026-088', 'LOT-SUA']` | **FAIL (FALSE POSITIVE):** `"lo sua"` matched as `LOT-SUA`. | **FAILED** |
| **14**| Vietnamese with accents | `"Kiểm tra lô sữa LOT-TH-2026-088 chất lượng thế nào"` | `lot: LOT-TH-2026-088`<br>`all_lots: ['LOT-TH-2026-088']` | Accented `"lô sữa"` filtered by skip words. | **VERIFIED** |
| **15**| English query | `"Please verify batch LOT-TH-2026-088 for recall"` | `lot: LOT-TH-2026-088` | Clean English keyword extraction. | **VERIFIED** |
| **16**| Query without identifiers | `"Xin chao, thoi tiet hom nay the nao?"` | All `None`, `has_conflict: False` | Safe empty return without exceptions. | **VERIFIED** |

---

### 2. Discovered Defects & Vulnerabilities

#### FINDING-QN-01: Negation Prefix Detection Fails on Unaccented Vietnamese
- **Severity:** MEDIUM
- **File:** `packages/agents/query_normalizer.py` (Line 36)
- **Reproduction:**
  ```python
  from packages.agents.query_normalizer import normalize_query_parameters
  res = normalize_query_parameters("Khong kiem tra lo LOT-OLD-999, hay kiem tra lo LOT-NEW-111")
  assert "LOT-OLD-999" in res.negated_lots # FAILS: res.negated_lots is empty!
  assert res.lot == "LOT-NEW-111"          # FAILS: res.lot is "LOT-OLD-999"!
  ```
- **Root Cause:** `NEGATION_PREFIX_PATTERN` only contains accented Vietnamese words (`không phải`, `không kiểm tra`, `đừng kiểm tra`, `loại trừ`). Queries typed without accents bypass negation entirely, causing negated lots to become the primary query target.
- **Remediation:** Add unaccented equivalents (`khong phai`, `khong kiem tra`, `dung kiem tra`, `loai tru`, `bo qua`, `tru`) to `NEGATION_PREFIX_PATTERN`.

#### FINDING-QN-02: Noun Collision in Unaccented Vietnamese
- **Severity:** LOW
- **File:** `packages/agents/query_normalizer.py` (Line 63)
- **Reproduction:**
  ```python
  res = normalize_query_parameters("Kiem tra lo sua LOT-TH-2026-088 chat luong the nao")
  # res.all_lots contains ['LOT-TH-2026-088', 'LOT-SUA']
  ```
- **Root Cause:** `"lo sua"` matches `r"\b(?:lô|lo)\b ['\"]?([A-Za-z0-9_-]+)"`. Because `"sua"` is not in `COMMON_SKIP_WORDS` (which has `"sữa"`), it is incorrectly converted into `LOT-SUA`.
- **Remediation:** Add unaccented common nouns (`sua`, `hang`, `san pham`, `lo`) to `COMMON_SKIP_WORDS`.

#### FINDING-QN-03: Dual-Lot Ambiguity Blind Spot
- **Severity:** MEDIUM
- **File:** `packages/agents/query_normalizer.py` (Line 268)
- **Reproduction:**
  ```python
  res = normalize_query_parameters("Kiem tra ca hai lo LOT-A-123 va lo LOT-B-999")
  # res.lot is "LOT-A-123", res.is_ambiguous is FALSE!
  ```
- **Root Cause:** Ambiguity check uses `if len(extracted_lots) > 2:` instead of `> 1:`. When exactly 2 lots are provided, `is_ambiguous` is `False`, and `res.lot` arbitrarily defaults to the first lot, silently ignoring the second lot.
- **Remediation:** Change condition to `if len(extracted_lots) > 1:` or handle dual-lot queries explicitly.

#### FINDING-QN-04: Substance CAS Identifier Prefix Pollution
- **Severity:** MEDIUM
- **File:** `packages/agents/query_normalizer.py` (Line 197)
- **Reproduction:**
  ```python
  res = normalize_query_parameters("Đánh giá độc tính hóa chất sub_arsenic cas 7440-38-2")
  # res.substance_id is "cas 7440-38-2" (not "7440-38-2")
  ```
- **Root Cause:** The regex `r"\b(cas[\s:#-]*\d{2,7}-\d{2}-\d)\b"` captures the literal prefix `"cas "` into `substance_id`. When downstream tools (e.g. `rag_retrieval` in `SubstanceIntelligenceAgent`) search the database for `lot_or_barcode="cas 7440-38-2"`, they fail to match canonical records indexed as `"7440-38-2"`.
- **Remediation:** Strip `"cas"`, whitespace, and delimiters from the extracted `substance_id` value.
