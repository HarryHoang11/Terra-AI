# TERRA AI — PHASE 3: EVIDENCE TAXONOMY, FRESHNESS & RECALL POLICY REPORT

**Execution Timestamp:** 2026-10-20T22:06:00+07:00  
**Auditor Roles:** Senior Data Architect, Quality Assurance Engineer & Product Policy Lead  
**Components Evaluated:** `services/verifier/policy_gate.py`, `packages/schemas/evidence.py`, `packages/schemas/answer.py`  
**Test Suite:** `tests/test_recall_semantics.py` (10 tests)  

---

## 1. Executive Summary

Phase 3 established a comprehensive taxonomy across 10 evidence classes, resolving the tension between historical defect permanence and current product safety certification. Second-level temporal boundary precision and parameterized lot matching were verified.

---

## 2. Taxonomy of 10 Evidence Classes & Policy Rules

| Class | Description | Freshness Requirement | Policy Rule | Verified Test |
| :---: | :--- | :--- | :--- | :--- |
| **1** | **Historical Recall Notice** | No TTL expiration for past events | Permanent evidence of past manufacturing defects for affected lots. | `test_historical_recall_notice_remains_valid_defect_evidence` |
| **2** | **Current Recall Status** | Strict freshness (TTL $\le 30$ days) | Must be backed by active regulatory notice or recent index snapshot. | `test_pipeline_factual_absence_of_active_recalls_passes` |
| **3** | **Current Safety Certification** | Freshness strictly required | Cannot rely on stale catalogs or absence of recall records. | `test_stale_source_cannot_certify_safety_or_clearance` |
| **4** | **Product Catalog** | Type-specific TTL: 90 days | Stale catalogs (> 90 days) trigger `SOURCE_STALE` warning. | `test_source_specific_ttl_expiration_blocks` |
| **5** | **Unreviewed Source (`RAW`)** | Ingestion pipeline pending | Cannot back published claims; triggers `SOURCE_INVALID` (CRITICAL). | `test_pipeline_blocks_unreviewed_raw_evidence` |
| **6** | **Rejected / Revoked Source** | Flagged as discredited | Permanently blocked; triggers `SOURCE_INVALID` (CRITICAL). | `test_pipeline_blocks_rejected_evidence` |
| **7** | **Time-Bounded Notice (`valid_to`)** | Second-level exactness | Evaluated against `current_time`; past timestamp triggers `SOURCE_EXPIRED`. | `test_validity_boundary_precision` |
| **8** | **Sensor / Real-time Telemetry** | Strict TTL (24h - 48h) | Weather (24h), River sensors (48h); older data cannot back advisory. | `test_source_specific_ttl_expiration_blocks` |
| **9** | **Conflicting Evidence** | Multi-source disagreement | Triggers `CONTRADICTING_SOURCES` (MAJOR/REVISE). | `test_verifier_valid_schema_pass` |
| **10** | **Cross-Variant / Sub-Lot Data** | Exact identifier comparison | Case-insensitive match allowed; sub-lot / variant mismatch BLOCKED. | `test_parameterized_lot_verification` |

---

## 3. Parameterized Boundary & Lot Verification Results

Tested in [`tests/test_recall_semantics.py`](file:///D:/Terra_ai/terra-trace/tests/test_recall_semantics.py):
1. **Second-Level Temporal Boundary:**
   - 10 seconds before expiration: **PASS** (`temporal_integrity=True`).
   - At expiration boundary: **PASS** (`temporal_integrity=True`).
   - 10 seconds post-expiration: **FAIL** (`temporal_integrity=False`, `SOURCE_EXPIRED`).
2. **Lot Number Verification:**
   - Case-insensitive clean match (`LOT-100` vs `lot-100`): **PASS**.
   - Distinct lot (`LOT-999` vs `LOT-100`): **BLOCKED** (`LOT_MISMATCH`).
   - Sub-lot prefix confusion (`LOT-100-B` vs `LOT-100`): **BLOCKED** (`LOT_MISMATCH`).

**Policy & Freshness Status:** **VERIFIED & 100% PASSING.**

