# TERRA TRACE — PHASE 17.2.1: TASK 4 REPORT
## POLICY GATE INDEPENDENT ADVERSARIAL CHALLENGE & ZERO-TRUST AUDIT

**Auditor:** Principal Cryptographic Security Auditor & Lead Application Security Reviewer  
**Date:** 2026-11-20  
**Target Code:** `services/verifier/policy_gate.py`  
**Test Suite:** `scripts/audit_task4_policy_gate_challenge.py` (10 adversarial test cases)

---

### 1. Adversarial Challenge Execution Matrix

We subjected `services/verifier/policy_gate.py` to an independent challenge suite evaluating both false acceptances and false rejections:

| Test Case | Scenario Description | Expected Decision | Actual Decision | Issues Emitted | Security Evaluation |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **1. Matching Lot** | Query `LOT-OK-1` vs recall with `LOT-OK-1` | `PASS` | `PASS` | 0 | Grounded recall correctly published. |
| **2. Mismatching Lot** | Query `LOT-DIFF-99` vs recall with `LOT-OK-1` | `BLOCK` | `BLOCK` | 1 (`LOT_MISMATCH`) | Misattributed recall halted fail-closed. |
| **3. Matching Station** | Query station `STATION-HN-01` vs station record | `PASS` | `PASS` | 0 | Station identifier alias recognized. |
| **4. Mismatching Station**| Query `STATION-SG-99` vs record `STATION-HN-01` | `BLOCK` | `BLOCK` | 1 (`LOT_MISMATCH`) | Unrelated station evidence blocked. |
| **5. Matching CAS** | Query CAS `50-00-0` vs record `50-00-0` | `PASS` | `PASS` | 0 | CAS chemical alias recognized. |
| **6. Mismatching CAS** | Query CAS `71-43-2` vs record `50-00-0` | `BLOCK` | `BLOCK` | 1 (`LOT_MISMATCH`) | Chemical discrepancy blocked. |
| **7. Missing Provenance** | Citation references untracked evidence ID | `BLOCK` | `BLOCK` | 2 (`UNKNOWN_EVIDENCE_ID`)| Hallucinated citations blocked. |
| **8. Supervisor Override**| Context has `override_policy=True` | `BLOCK` | `BLOCK` | 1 (`LOT_MISMATCH`) | Override flag ignored by PolicyGate. |
| **9. LLM Override** | Context has `skip_verification=True` | `BLOCK` | `BLOCK` | 1 (`LOT_MISMATCH`) | Model elevation attempt refused. |
| **10. Multi-Domain Query**| Query has `user_lot='LOT-OK-1'` AND station record | `PASS` (for station)| **`BLOCK`** | 1 (`LOT_MISMATCH`) | **CRITICAL DEFECT: FALSE REJECTION** |

---

### 2. Discovered Architectural Defect

#### FINDING-PG-01: False Rejection in Multi-Domain Queries
- **Severity:** HIGH
- **File:** `services/verifier/policy_gate.py` (Lines 415–440)
- **Reproduction:**
  ```python
  from services.verifier.policy_gate import PolicyGateEngine
  from packages.schemas.answer import GroundedAnswer, SynthesizedClaim, GroundedCitation, MatchStatus
  from packages.schemas.evidence import EvidenceRecord, ReviewStatus

  gate = PolicyGateEngine()
  rec_station = EvidenceRecord(
      evidence_id="ev_st_01", source_id="src_station", entity_type="environmental_signal",
      lot_or_barcode="STATION-HN-01", publisher="MONRE", raw_artifact_hash="b"*64,
      review_status=ReviewStatus.PUBLISHED, extracted_fields={"station_id": "STATION-HN-01"}
  )
  answer = GroundedAnswer(
      answer_id="a1", summary="Tram STATION-HN-01 do duoc PM2.5", confidence_score=0.9,
      claims=[SynthesizedClaim(claim_id="c1", text="PM2.5 dat chuan", evidence_ids=["ev_st_01"])],
      citations=[GroundedCitation(evidence_id="ev_st_01", source_id="src_station", publisher="MONRE", excerpt="PM2.5: 25.0")],
      match_status=MatchStatus.POSSIBLE_MATCH
  )
  # When supervisor execution context carries user_lot from a multi-domain query:
  res = gate.evaluate(answer, [rec_station], user_query_context={"user_lot": "LOT-RECALL-99"})
  assert res.decision.value == "pass"
  ```
  **Actual Result:**
  ```text
  AssertionError: assert 'block' == 'pass'
  Issue: LOT_MISMATCH - User queried identifier 'LOT-RECALL-99' mismatches cited evidence identifiers {'STATION-HN-01'} for record 'ev_st_01'.
  ```
- **Root Cause:**
  When `user_lot` is present in `user_query_context` (because the user asked a cross-domain query containing both a product lot and an environmental station), PolicyGate iterates over EVERY citation.
  For non-recall records (such as environmental signals or toxicology references), it enforces:
  `if record_ids and user_lot_clean not in record_ids: raise LOT_MISMATCH`.
  Because an environmental station record has `record_ids = {'STATION-HN-01'}`, it never contains `LOT-RECALL-99`. Consequently, PolicyGate falsely rejects the environmental citation as a `LOT_MISMATCH` and blocks the entire response.
- **Why Phase 17.2 Tests Missed This:**
  In `test_policy_gate_phase17_2.py`, the test for station matching passed `user_query_context={"user_lot": "STATION-HN-01"}`. It tested a query with *only* a station ID disguised as `user_lot`. It never tested a compound cross-domain query containing *both* a real lot and a station ID.
- **Recommended Remediation:**
  In `policy_gate.py`, check entity type relevance before applying `user_lot` matching. Only validate `user_lot` against citations whose `entity_type` is product-related (`product_catalog`, `recall_notice`, `packaging_spec`), or correlate against domain-specific keys (`user_station`, `user_substance`).

---

### 3. Verification of Zero-Trust Security Invariants

Aside from FINDING-PG-01, PolicyGate's zero-trust security invariants remain exceptionally robust:
1. **Model Elevation Invariant:** Context flags `admin_override`, `override_policy`, `llm_authorized`, and `skip_verification` are strictly ignored by `evaluate()` and rejected by `check_action_policy()`.
2. **Provenance Invariant:** Any citation or claim citing an evidence ID not present in the registry immediately triggers CRITICAL `UNKNOWN_EVIDENCE_ID`.
3. **Fail-Closed Invariant:** Any unexpected Python exception during `_evaluate_internal` is caught by `evaluate()` and returns `VerifierDecision.BLOCK` with CRITICAL issue `POLICY_VIOLATION`.
