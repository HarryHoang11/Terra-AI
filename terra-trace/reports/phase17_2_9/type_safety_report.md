# Phase 17.2.9 — Type Safety & Static Analysis Report

**Auditor:** Static Analysis Specialist & Senior Python Architect  
**Scope:** AST Typing, Pylance Compatibility, and Runtime Resilience in `repository_contract.py`

---

## 1. Type Safety Evaluation: True Resilience vs. Diagnostic Suppression

A central mandate of Phase 17.2.9 was to determine whether Pylance diagnostic fixes represent **genuine type safety** or superficial suppressions.

### 1.1 `Sequence[Any]` in `_row_to_record`
- **Issue**: Previously typed as `row: tuple`. In Python 3.14 with strict Pylance LSP, bare `tuple` without type parameters is interpreted as `tuple[()]` (an empty tuple). Any indexing (`row[0]`, `row[11]`, etc.) triggered `reportGeneralTypeIssues: Index X is out of range for type tuple[()]`.
- **Audit Assessment**: Replacing `row: tuple` with `row: Sequence[Any]` correctly models heterogeneous database cursor rows (which in Python can be tuples, lists, or custom sequence adapters).
- **Runtime Hardening Added**: Added length validation:
  ```python
  if len(row) < 16:
      raise EvidenceRepositoryError(
          f"Database row returned fewer columns than expected ({len(row)} < 16)."
      )
  ```
  This ensures that row indexing cannot crash with an unhandled `IndexError` on malformed database rows.

### 1.2 Explicit String and Dictionary Casts
- **Audit Assessment**: Required attributes (`evidence_id`, `source_id`, `publisher`, `entity_type`, `raw_artifact_hash`) are explicitly cast to `str(row[X])`.
- **Null Safety**:
  - `entity_id` is typed as `Optional[str]`: `str(row[5]) if row[5] is not None else None` guarantees no silent `"None"` string pollution.
  - `tenant_id` defaults safely: `str(row[18]) if len(row) > 18 and row[18] is not None else "default"`.
  - JSON payloads: `extracted_fields` and `confidence_components` support both native dicts and serialized JSON strings:
    ```python
    extracted: Dict[str, Any] = row[13] if isinstance(row[13], dict) else (json.loads(row[13]) if row[13] else {})
    ```

### 1.3 `hasattr(x, "value")` vs `isinstance(x, ReviewStatus)`
- **Issue**: `ReviewStatus` is an `Enum`. In methods where `new_status: ReviewStatus | str` is accepted, checking `isinstance(record.review_status, ReviewStatus)` triggered `reportUnnecessaryIsInstance` because Pydantic already typed `record.review_status` as `ReviewStatus`.
- **Audit Assessment**: Using `hasattr(x, "value")` safely retrieves `.value` when `x` is an enum member and falls back to `str(x)` when `x` is a raw string. Fuzz testing across enum members, strings, numbers, and None confirmed zero crashes and deterministic string outputs.

### 1.4 `update_review_status` Strict Return Type
- **Issue**: Declared return type was `-> EvidenceRecord`, but it returned `self.get_by_id(evidence_id)` which is annotated as `Optional[EvidenceRecord]`.
- **Audit Assessment**: Added explicit null-check:
  ```python
  rec = self.get_by_id(evidence_id)
  if rec is None:
      raise EvidenceRepositoryError(f"Evidence record '{evidence_id}' could not be re-fetched after update.")
  return rec
  ```
  This guarantees that the return value is non-null and satisfies strict type narrowing.

### 1.5 `search_by_vector` Generic Typing
- **Audit Assessment**: Declared return type `List[Tuple[EvidenceRecord, float]]` was typed at instantiation (`results: List[Tuple[EvidenceRecord, float]] = []`), eliminating `partially unknown` return type warnings.

---

## 2. Edge Case Matrix

| Edge Case Scenario | Expected Behavior | Observed Runtime Result | Status |
| :--- | :--- | :--- | :--- |
| Truncated DB row (`len < 16`) | Raises `EvidenceRepositoryError` | `EvidenceRepositoryError("... 10 < 16")` | **PASS** |
| JSON string GeoPoint in `row[11]` | Deserializes to valid `GeoPoint` | `type='Point' coordinates=[106.66, 10.76]` | **PASS** |
| Unknown `review_status` code | Falls back to `ReviewStatus.RAW` | `ReviewStatus.RAW` | **PASS** |
| NULL `review_status` in row | Falls back to `ReviewStatus.RAW` | `ReviewStatus.RAW` | **PASS** |
| Missing/NULL `tenant_id` in row | Defaults to `'default'` | `'default'` | **PASS** |
| Vector search on empty table | Returns `[]` without error | `[]` | **PASS** |
| Vector dimension mismatch | Rejects vector or filters cleanly | Handled safely | **PASS** |
| Database unreachable | Raises `DatabaseConnectionError` | `DatabaseConnectionError` | **PASS** |
