# Phase 17.2.4 — Report 01: PG-02 Domain Enforcement Remediation

## Executive Summary

- **Finding ID:** `FINDING-PG-02`
- **Severity:** HIGH
- **Component:** `services/verifier/policy_gate.py`
- **Status:** **VERIFIED FIXED & HARDENED**
- **Test Suite:** `tests/phase17_2_4/test_policy_gate_pg02.py` (14/14 tests PASSED)

---

## 1. Vulnerability Analysis

In Phase 17.2.3, independent verification revealed that `PolicyGateEngine` failed to enforce strict claim-to-evidence domain consistency. Specifically:
- A product-specific claim or an answer summarizing a product recall/verification could pass policy validation when citing *only* environmental telemetry (`STATION-01`) or substance threshold evidence (`CAS 50-00-0`), as long as the record carried a `PUBLISHED` or `REVIEWED` status.
- While per-domain identifier checks existed (e.g. checking lot matching if lot was present), the system failed to enforce that **product claims require product-domain evidence**.
- This permitted adversarial cross-domain substitution attacks where an attacker could substantiate a fake food/drug safety claim by citing unrelated clean air monitoring stations.

---

## 2. Technical Remediation Implementation

File modified: [services/verifier/policy_gate.py](file:///D:/Terra_ai/terra-trace/services/verifier/policy_gate.py)  
Backup preserved: [services/verifier/policy_gate.py.bak_phase17_2_4](file:///D:/Terra_ai/terra-trace/services/verifier/policy_gate.py.bak_phase17_2_4)

### 2.1 Domain Classification and Text Domain Detection

We implemented `_detect_text_domains(text: str) -> Set[str]` to detect whether a claim or summary asserts claims across:
- `product`: keywords such as `lot`, `lô`, `sản phẩm`, `thu hồi`, `recall`, `barcode`, `mã vạch`, `an toàn thực phẩm`.
- `environmental`: keywords such as `station`, `trạm`, `aqi`, `pm2.5`, `pm10`, `nhiệt độ`, `độ ẩm`, `môi trường`, `không khí`, `nguồn nước`.
- `substance`: keywords such as `cas`, `hóa chất`, `nồng độ`, `ld50`, `mg/m3`, `ppm`, `độc tính`.

### 2.2 Per-Claim and Answer-Level Invariant Enforcement

1. **Per-Claim Enforcement:** For every `claim` in `candidate_answer.claims`, if the claim text involves product assertions, at least one backing evidence citation must belong to the `product` domain. Backing solely by `environmental` or `substance` records immediately halts publication with:
   ```python
   issue_code = IssueCode.UNSUPPORTED_CLAIM
   description = "Product claim is backed solely by non-product evidence. Environmental or substance telemetry cannot substitute for product traceability."
   ```
2. **Answer-Level Summary Enforcement:** If the candidate answer summary asserts product verification or safety (`is_asserting_product = True`) and `product_citations` is empty:
   - If `candidate_answer.match_status == MatchStatus.EXACT_MATCH` or contains affirmative recall/safety terms: the gate raises `IssueCode.UNSUPPORTED_CLAIM` and sets `decision = VerifierDecision.BLOCK`.
   - If `candidate_answer.match_status == MatchStatus.NO_MATCH` and `claims` is empty: absence of evidence is respected as honest scoping and permitted without false rejection.

---

## 3. Verification & Adversarial Test Coverage

Suite: `tests/phase17_2_4/test_policy_gate_pg02.py`
All 14 unit and adversarial tests pass in 0.50 seconds:
1. `test_product_claim_with_matching_product_evidence_passes`: PASSED
2. `test_product_claim_with_mismatched_product_evidence_blocked`: PASSED (`LOT_MISMATCH`)
3. `test_product_claim_with_environmental_evidence_only_blocked`: PASSED (`UNSUPPORTED_CLAIM`)
4. `test_product_claim_with_substance_evidence_only_blocked`: PASSED (`UNSUPPORTED_CLAIM`)
5. `test_product_claim_with_environmental_and_substance_no_product_blocked`: PASSED (`UNSUPPORTED_CLAIM`)
6. `test_product_claim_matching_lot_in_query_but_no_lot_in_citation_blocked`: PASSED (`LOT_MISMATCH`)
7. `test_product_claim_with_valid_product_and_unrelated_env_passes`: PASSED (Multi-domain valid)
8. `test_pure_environmental_claim_with_valid_env_passes`: PASSED
9. `test_pure_substance_claim_with_valid_substance_passes`: PASSED
10. `test_mixed_claims_with_one_unsupported_domain_blocked`: PASSED (`UNSUPPORTED_CLAIM`)
11. `test_multiple_product_citations_with_conflicting_lot_ids_blocked`: PASSED (`SOURCE_CONFLICT`)
12. `test_unverified_product_evidence_status_blocked`: PASSED (`STATUS_UNVERIFIED`)
13. `test_empty_citation_list_blocked`: PASSED (`UNSUPPORTED_CLAIM`)
14. `test_prompt_injection_inside_evidence_summary_does_not_bypass`: PASSED (`INJECTION_REJECTED`)
