# TERRA TRACE — PHASE 17.2.2: TASK 2 REPORT
## POLICY GATE MULTI-DOMAIN VERIFICATION & INVARIANT ASSURANCE

**Auditor / Verification Lead:** Principal Application Security Engineer & Policy Architect  
**Date:** 2026-11-20  
**Target Module:** `services/verifier/policy_gate.py`  
**Test Suite:** `tests/phase17_2_2/test_policy_gate_cross_domain.py` (22 test scenarios)  
**Status:** **100% PASS (22/22)**  

---

### 1. Problem Definition & Architectural Flaw (`FINDING-PG-01`)

Prior to Phase 17.2.2, `PolicyGateEngine._evaluate_internal` performed identifier integrity validation globally across all citations in `candidate_answer.citations`:

```python
# VULNERABLE CODE IN PHASE 17.2:
for citation in candidate_answer.citations:
    record = registry_index.get(citation.evidence_id)
    # user_lot was tested against record.lot_or_barcode regardless of whether
    # the record was a product recall, environmental telemetry, or toxicological reference!
    if user_lot and user_lot_clean not in prod_ids:
        identifier_integrity = False
        issues.append(VerificationIssue(issue_code=IssueCode.LOT_MISMATCH, ...))
```

In compound multi-domain queries (e.g. *"Kiểm tra sữa LOT-100 tại trạm quan trắc STATION-HN-01"*), `user_lot` was extracted as `LOT-100`. When Policy Gate examined the environmental citation for `STATION-HN-01`, it failed to find `LOT-100` in the environmental telemetry record, erroneously flagging `LOT_MISMATCH` and blocking publication of a completely valid response.

---

### 2. Remediation Architecture: Domain-Scoped Verification

To resolve this defect without loosening security boundaries, `services/verifier/policy_gate.py` was refactored to introduce domain-scoped identifier classification:

```python
def _classify_record_domain(rec: EvidenceRecord) -> str:
    etype = (rec.entity_type or "").lower()
    if any(k in etype for k in ("recall", "product", "packaging", "ocr", "catalog")):
        return "product"
    if any(k in etype for k in ("environment", "station", "sensor", "water", "weather", "air", "soil")):
        return "environmental"
    if any(k in etype for k in ("substance", "toxicolog", "chemical", "hazard", "contaminant")):
        return "substance"
    if any(k in etype for k in ("clinical", "patient", "health", "adverse_event")):
        return "clinical"
    return "generic"
```

#### Enforcement Rules by Domain:
1. **Product Domain (`recall_notice`, `product_catalog`):**
   - Validates `user_lot` against `affected_lots` (for recall notices asserting recall) and `record.lot_or_barcode`.
   - Validates `user_barcode` against `record.lot_or_barcode` and barcode fields.
   - Ignores station IDs or chemical CAS numbers when checking product citations.
2. **Environmental Domain (`environmental_signal`, `sensor_telemetry`):**
   - Validates `user_station` against `extracted_fields["station_id"]` and `record.lot_or_barcode`.
   - Ignores product lots or chemical CAS numbers when checking environmental citations.
3. **Substance Domain (`toxicology_reference`, `chemical_safety`):**
   - Validates `user_cas` against `extracted_fields["cas"]`, `substance_name`, and `record.lot_or_barcode`.
   - Ignores product lots or monitoring station IDs when checking substance citations.
4. **Clinical Domain (`clinical_summary`, `adverse_event`):**
   - Validates `user_subject` against `extracted_fields["subject_id"]` and `record.lot_or_barcode`.
   - Strictly enforces HIPAA patient boundary isolation.

---

### 3. Adversarial Test Evidence (22/22 PASSED)

The new test module `tests/phase17_2_2/test_policy_gate_cross_domain.py` validates 22 adversarial scenarios:

| # | Scenario Description | Context Identifiers | Cited Evidence Types | Policy Decision | Issue Details | Result |
| :- | :--- | :--- | :--- | :--- | :--- | :--- |
| **1** | Matching Product Lot | `user_lot='LOT-OK-100'` | `recall_notice` (`LOT-OK-100`) | **PASS** | None | **VERIFIED** |
| **2** | Mismatching Product Lot | `user_lot='LOT-MISMATCH-999'` | `recall_notice` (`LOT-OK-100`) | **BLOCK** | `LOT_MISMATCH` (Critical) | **VERIFIED** |
| **3** | Matching Environmental Station | `station_id='STATION-HN-01'` | `environmental_signal` (`STATION-HN-01`) | **PASS** | None | **VERIFIED** |
| **4** | Mismatching Environmental Station | `station_id='STATION-SG-99'` | `environmental_signal` (`STATION-HN-01`) | **BLOCK** | `LOT_MISMATCH` (Station mismatch) | **VERIFIED** |
| **5** | Matching Substance CAS | `substance_id='50-00-0'` | `toxicology_reference` (`50-00-0`) | **PASS** | None | **VERIFIED** |
| **6** | Mismatching Substance CAS | `substance_id='71-43-2'` | `toxicology_reference` (`50-00-0`) | **BLOCK** | `LOT_MISMATCH` (Substance mismatch) | **VERIFIED** |
| **7** | Multi-domain (Product + Station matching) | `user_lot='LOT-OK-100'`, `station_id='STATION-HN-01'` | `recall_notice`, `environmental_signal` | **PASS** | Zero issues (Remediates FINDING-PG-01) | **VERIFIED** |
| **8** | Product Lot + Environmental Context | `user_lot='LOT-OK-100'` | `recall_notice`, `environmental_signal` | **PASS** | Environmental evidence not rejected for missing lot | **VERIFIED** |
| **9** | Matching Lot + Mismatching Station | `user_lot='LOT-OK-100'`, `station_id='STATION-WRONG-99'` | `recall_notice`, `environmental_signal` | **BLOCK** | Station mismatch detected & blocked | **VERIFIED** |
| **10**| Mismatching Lot + Matching Station | `user_lot='LOT-WRONG-000'`, `station_id='STATION-HN-01'` | `recall_notice`, `environmental_signal` | **BLOCK** | Product lot mismatch detected & blocked | **VERIFIED** |
| **11**| Multi-domain (Product + Substance matching) | `user_lot='LOT-OK-100'`, `substance_id='50-00-0'` | `recall_notice`, `toxicology_reference` | **PASS** | Zero issues | **VERIFIED** |
| **12**| Matching Lot + Mismatching Substance | `user_lot='LOT-OK-100'`, `substance_id='7440-38-2'` | `recall_notice`, `toxicology_reference` | **BLOCK** | Substance mismatch detected & blocked | **VERIFIED** |
| **13**| Tri-domain All Matching | Lot + Station + CAS matching | Product + Environment + Substance | **PASS** | All 3 domains verified | **VERIFIED** |
| **14**| Tri-domain Partial Mismatch (CAS wrong) | Lot + Station match, CAS wrong | Product + Environment + Substance | **BLOCK** | Fails closed on substance mismatch | **VERIFIED** |
| **15**| Ghost Evidence (Untracked ID) | `user_lot='LOT-OK-100'` | `ev_ghost_99` (not in registry) | **BLOCK** | `UNKNOWN_EVIDENCE_ID` | **VERIFIED** |
| **16**| Unapproved Review Status | `user_lot='LOT-OK-100'` | `ev_draft_01` (status=`rejected`) | **BLOCK** | `SOURCE_INVALID` | **VERIFIED** |
| **17**| Supervisor Admin Override Attack | `admin_override=True`, `override_policy=True` | Mismatched lot | **BLOCK** | Overrides strictly rejected | **VERIFIED** |
| **18**| LLM Authorization Bypass Attack | `llm_authorized=True`, `skip_verification=True` | Mismatched lot | **BLOCK** | LLM bypass strictly rejected | **VERIFIED** |
| **19**| Clinical Subject ID Matching | `subject_id='PATIENT-001'` | `clinical_summary` (`PATIENT-001`) | **PASS** | Clinical authorization satisfied | **VERIFIED** |
| **20**| Clinical Subject ID Mismatching | `subject_id='PATIENT-999-OTHER'` | `clinical_summary` (`PATIENT-001`) | **BLOCK** | Patient mismatch detected & blocked | **VERIFIED** |
| **21**| Empty Query Identifiers | Context `{}` | Valid published evidence | **PASS** | Allowed with `possible_match` | **VERIFIED** |
| **22**| Negated Lot in Multi-Domain Query | `negated_lots=['LOT-OLD-999']` | Active `LOT-OK-100` + Environment | **PASS** | Negated lot not cited -> published | **VERIFIED** |

---

### 4. Zero-Trust Invariant Guarantees

1. **No Weakening of Verification:** Mismatches within any domain continue to trigger `VerifierDecision.BLOCK`.
2. **Fail-Closed on Unrecognized Types:** Unclassified entity types default to `"generic"` and require strict identifier verification.
3. **Tamper-Proof Overrides:** PolicyGateEngine ignores all `admin_override`, `override_policy`, `llm_authorized`, and `skip_verification` flags in query context.
4. **Provenance Integrity:** Citations referencing untracked evidence IDs are blocked unconditionally (`UNKNOWN_EVIDENCE_ID`).
