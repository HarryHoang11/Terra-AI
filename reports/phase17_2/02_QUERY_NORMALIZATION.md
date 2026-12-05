# TERRA TRACE — PHASE 17.2: TASK 2 REPORT
## QUERY PARAMETER NORMALIZATION & TOOL SHORT-CIRCUIT REMEDIATION

**Author:** Principal AI Architect & Senior Python Backend Engineer  
**Date:** 2026-11-20  
**Implementation Files:**
- `packages/agents/query_normalizer.py`
- `packages/agents/supervisor.py`
- `tests/agents/test_query_normalizer.py`

---

### 1. Root Cause Analysis

In Phase 17.1, forensic tracing revealed that when end-user queries were posed in natural Vietnamese or English without explicitly supplying structured task parameters (e.g. `query="Kiểm tra lô sữa TH True Milk mã LOT-TH-2026-088"` without `parameters={"lot_or_barcode": "LOT-TH-2026-088"}`):
1. The `ProductIntelligenceAgent` checked `task.parameters.get("lot_or_barcode")`.
2. Because the parameter was missing, the agent short-circuited into a fast fallback path:
   `"Thiếu thông tin lot_number hoặc barcode để truy vấn"` (latency < 0.1 ms).
3. The underlying domain lookup tools (`search_lot_records`, `verify_product_recall`) were never invoked, despite the query containing the required lot number.

---

### 2. Implementation: `query_normalizer.py`

We designed and implemented a production-grade, zero-dependency parameter normalization module: `packages/agents/query_normalizer.py`.

#### Key Architectural Capabilities:
1. **Lot Pattern Extraction:** Detects standard enterprise lot patterns (`LOT-TH-2026-088`, `LOT-123456`, `LÔ-998877`, `BATCH-2026-X`).
2. **Barcode / GTIN / UPC / EAN Detection:** Extracts 8, 12, 13, and 14-digit numeric identifiers (`8934567890123`).
3. **Cas Number & Chemical Identifier Extraction:** Captures chemical CAS numbers (`7732-18-5`, `50-00-0`).
4. **Environmental Station ID Extraction:** Captures monitoring stations (`STATION-HN-01`, `TRẠM-02`).
5. **Metadata Priority & Discrepancy Flagging:** Merges structured metadata with query-extracted entities; when an explicit metadata value conflicts with a query entity, it prioritizes metadata while attaching a discrepancy audit warning.
6. **Negation & False-Positive Filtering:** Ignores negated tokens (`không phải lô LOT-123`) and common Vietnamese stop words (`lô kiểm tra`, `lô hàng mới`).

#### Integration into `SupervisorAgent`:
In `packages/agents/supervisor.py`:
```python
# Phase 17.2: Query Parameter Normalization
normalized_params = normalize_query_parameters(
    query=task.description or user_query,
    existing_parameters=task.parameters,
    metadata=task.metadata
)
task.parameters.update(normalized_params)
```
This guarantees that regardless of whether the planner, router, or human user populated `task.parameters`, the domain agent receives fully normalized, extracted identifiers.

---

### 3. Test Coverage & Verification

A dedicated test suite `tests/agents/test_query_normalizer.py` was authored covering 12 required test scenarios:

| Test Case | Scenario Description | Expected Outcome | Result |
| :--- | :--- | :--- | :--- |
| `test_standard_lot_extraction` | `Kiểm tra lô sữa LOT-TH-2026-088` | `lot_or_barcode="LOT-TH-2026-088"` | **PASS** |
| `test_vietnamese_lo_prefix` | `Truy xuất lô LÔ-VN-2026-999` | `lot_or_barcode="LOT-VN-2026-999"` | **PASS** |
| `test_ean13_barcode_extraction` | `Tra cứu mã vạch 8934567890123` | `lot_or_barcode="8934567890123"` | **PASS** |
| `test_upc12_barcode_extraction` | `Barcode 012345678905` | `lot_or_barcode="012345678905"` | **PASS** |
| `test_cas_number_extraction` | `Đánh giá formaldehyde CAS 50-00-0` | `cas_number="50-00-0"` | **PASS** |
| `test_environmental_station_id` | `Trạm quan trắc STATION-HN-01` | `station_id="STATION-HN-01"` | **PASS** |
| `test_existing_params_preserved` | Explicit `lot_or_barcode` already passed | Existing parameter preserved | **PASS** |
| `test_conflicting_metadata_and_query`| Metadata has `LOT-A`, query has `LOT-B` | Metadata preserved; warning recorded | **PASS** |
| `test_negation_filtering` | `Không kiểm tra lô LOT-OLD-999` | Negated lot ignored | **PASS** |
| `test_unrelated_text_filtering` | Common text without lot numbers | Returns empty params, no false alarms | **PASS** |
| `test_supervisor_e2e_integration` | End-to-end supervisor execution without params | Product Agent extracts lot, executes tool | **PASS** |
| `test_ambiguous_identifiers` | Multiple candidates in text | Resolves unambiguous primary candidate | **PASS** |

**Execution Result:** 12 passed in 0.48s.
