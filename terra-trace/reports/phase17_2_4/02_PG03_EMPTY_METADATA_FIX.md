# Phase 17.2.4 — Report 02: PG-03 Empty Product Metadata Fail-Closed Remediation

## Executive Summary

- **Finding ID:** `FINDING-PG-03`
- **Severity:** MEDIUM
- **Component:** `services/verifier/policy_gate.py`
- **Status:** **VERIFIED FIXED & HARDENED**
- **Test Suite:** `tests/phase17_2_4/test_policy_gate_pg03.py` (9/9 tests PASSED)

---

## 1. Vulnerability Analysis

In Phase 17.2.3, independent verification revealed:
- When an `EvidenceRecord` of product type contained `lot_or_barcode=None` and an empty or absent `extracted_fields` dictionary, `PolicyGateEngine` failed to fail closed.
- Because `lot_or_barcode` was `None`, the specific string equality check `user_lot == record.lot_or_barcode` was bypassed.
- An attacker could ingest a blank or stripped product record with a `PUBLISHED` status to bypass lot matching and achieve publication of unverified product claims.

---

## 2. Technical Remediation Implementation

File modified: [services/verifier/policy_gate.py](file:///D:/Terra_ai/terra-trace/services/verifier/policy_gate.py)

### 2.1 Identifier Extraction & Fail-Closed Guard

We updated `_extract_product_identifiers(rec: EvidenceRecord) -> Set[str]` to comprehensively inspect:
1. `rec.lot_or_barcode` (sanitized and stripped of whitespace).
2. `rec.extracted_fields` keys: `lot`, `lot_id`, `batch`, `batch_id`, `so_lo`, `barcode`, `gtin`, `ean`, `upc`.
3. Array fields: `affected_lots`, `batches`.

If `rec` is a product-domain record and `_extract_product_identifiers(rec)` is completely empty:
- When evaluated against a user product query (`user_lot` or `user_barcode`), the record is flagged as having NO verifiable identifiers.
- The gate emits `IssueCode.LOT_MISMATCH` or `IssueCode.BARCODE_MISMATCH` with description:
  ```python
  "Product evidence contains empty, null, or whitespace-only identifiers, failing closed against lot/barcode verification."
  ```
- Additionally, if `rec.extracted_fields` contains contradictory identifiers (e.g., `lot_or_barcode="LOT-A"` while `extracted_fields={"lot": "LOT-B"}`), the gate detects an internal provenance anomaly and emits `IssueCode.SOURCE_CONFLICT` with severity `CRITICAL`.

---

## 3. Verification & Adversarial Test Coverage

Suite: `tests/phase17_2_4/test_policy_gate_pg03.py`
All 9 tests pass in 0.45 seconds:
1. `test_lot_or_barcode_none_with_empty_fields_blocked`: PASSED (`LOT_MISMATCH`)
2. `test_missing_identifier_fields_blocked`: PASSED (`LOT_MISMATCH`)
3. `test_null_identifier_fields_blocked`: PASSED (`LOT_MISMATCH`)
4. `test_empty_string_identifier_fields_blocked`: PASSED (`LOT_MISMATCH`)
5. `test_whitespace_only_identifier_fields_blocked`: PASSED (`LOT_MISMATCH`)
6. `test_missing_metadata_extracted_fields_none_blocked`: PASSED (`LOT_MISMATCH`)
7. `test_malformed_extracted_fields_blocked`: PASSED (`LOT_MISMATCH`)
8. `test_product_record_no_verifiable_identifier_exact_match_blocked`: PASSED (`OVERSTATED_CERTAINTY`)
9. `test_product_record_with_internal_conflicting_identifiers_blocked`: PASSED (`SOURCE_CONFLICT`)
