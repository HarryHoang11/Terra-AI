# TERRA TRACE — PHASE 17.2.3 AUDIT REPORT
## 08. FINDINGS AND RISK REGISTER

**Audit Date:** 2026-11-20  
**Auditor Role:** Chief Information Security Officer & Principal Risk Auditor  
**Scope:** Monorepo Full-Stack Audit Findings  
**Baseline Commit:** `363e99b27102d5a142a8241d2dc8033d59778b60`  

---

### 1. Risk Matrix Overview

| Finding ID | Severity | Category | Status | Target Module | Production Blocker? |
|:---|:---:|:---:|:---:|:---|:---:|
| **FINDING-PG-02** | **HIGH** | Security / Integrity | **OPEN (NEW)** | `services/verifier/policy_gate.py` | **YES (for GA)** |
| **FINDING-PG-03** | **MEDIUM** | Data Validation | **OPEN (NEW)** | `services/verifier/policy_gate.py` | **YES (for GA)** |
| **DEFECT-GEM-01** | **MEDIUM** | Availability / LLM | **OPEN** | `packages/providers/llm.py` | No (Staging) / Yes (GA) |
| **FINDING-DBC-01** | **MEDIUM** | Performance / Scalability | **OPEN** | `services/retrieval/repository_contract.py` | No (Staging) / Yes (GA) |
| **FINDING-ART-02** | **LOW** | Documentation / Audit | **CLOSED** | `reports/phase17_2/03_MULTI_AGENT_EXECUTION_PROOF.md` | No |

---

### 2. Comprehensive Finding Details

---

#### 2.1. FINDING-PG-02: Policy Gate False Acceptance on Domain Mismatch
- **Severity:** **HIGH**
- **Affected File:** `terra-trace/services/verifier/policy_gate.py` (Lines 425–493, Lines 625–640)
- **Description:**
  `PolicyGateEngine` does not verify that a candidate answer claiming `MatchStatus.EXACT_MATCH` on a product lot is supported by evidence records classified in the `product` domain.
- **Vulnerability Mechanism:**
  If a user queries `user_lot="LOT-PROD-01"`, and the candidate answer makes a product claim while citing exclusively environmental (`station_id="STN-01"`) or substance (`substance_cas="71-43-2"`) records:
  1. The citation is evaluated under `rec_domain == "environmental"`.
  2. The environmental check verifies `user_station`, which is absent from context, so no violation is triggered.
  3. In rule 2b, `has_any_verified_id` evaluates to `True` because `user_lot` is present in the query context.
  4. The Policy Gate issues `VerifierDecision.PASS`.
- **Impact:** An untrusted or hallucinating model could pass false product clearance claims through the gate by citing irrelevant environmental sensors.
- **Remediation Proposal (Phase 17.2.4):**
  Add a cross-check in `PolicyGateEngine`: if `user_lot` or `user_barcode` is present and an `EXACT_MATCH` product claim is made, verify that at least one citation belongs to `rec_domain == "product"` and matches the target lot/barcode.

---

#### 2.2. FINDING-PG-03: Empty Lot Metadata in Product Record Bypasses Validation
- **Severity:** **MEDIUM**
- **Affected File:** `terra-trace/services/verifier/policy_gate.py` (Line 478)
- **Description:**
  ```python
  if prod_ids and user_lot_clean not in prod_ids:
      return VerifierDecision.REJECT
  ```
  If an evidence record is classified as `product` but lacks both `lot_or_barcode` and `extracted_fields`, `prod_ids` is empty (`set()`).
  The conditional `if prod_ids:` evaluates to `False`, skipping the rejection logic and allowing the citation to pass.
- **Impact:** An answer citing a product record with empty identifiers can be accepted as validating an exact lot claim.
- **Remediation Proposal (Phase 17.2.4):**
  Change condition to fail-closed: if verifying an exact lot match against a product record, the record must explicitly contain matching lot metadata.

---

#### 2.3. DEFECT-GEM-01: Provider Missing Model Fallback Chain
- **Severity:** **MEDIUM**
- **Affected File:** `terra-trace/packages/providers/llm.py`
- **Description:**
  `GeminiRESTProvider` targets a single static model (`gemini-1.5-pro`). In the event of API rate limits (HTTP 429) or upstream model capacity issues (HTTP 503), it immediately raises an unhandled `LLMExecutionError` rather than falling back to `gemini-1.5-flash`.
- **Impact:** Higher latency or transient service outages during peak API load.
- **Remediation Proposal (Phase 17.2.4):**
  Implement an automated fallback handler that attempts `gemini-1.5-flash` upon receiving 429/503 from `gemini-1.5-pro`.

---

#### 2.4. FINDING-DBC-01: Per-Call Connection Overhead in Repository
- **Severity:** **MEDIUM**
- **Affected File:** `terra-trace/services/retrieval/repository_contract.py`
- **Description:**
  `PostgresEvidenceRepository` establishes a new TCP connection on every query call. This introduces $75\text{--}187\text{ ms}$ overhead per call on Windows localhost, while the underlying SQL/vector query takes only $0.1\text{--}0.5\text{ ms}$.
- **Impact:** Severe throughput bottleneck under concurrent multi-agent retrieval.
- **Remediation Proposal (Phase 17.2.4):**
  Integrate `psycopg_pool.ConnectionPool` or configure PgBouncer connection multiplexing for staging and production deployments.

---

#### 2.5. FINDING-ART-02: Multi-Agent Documentation Discrepancy (Historical)
- **Severity:** **LOW**
- **Affected File:** `terra-trace/reports/phase17_2/03_MULTI_AGENT_EXECUTION_PROOF.md`
- **Status:** **CLOSED / VERIFIED REMEDIATED**
- **Description:** Phase 17.2.1 noted an agent count mismatch between markdown and raw JSON traces. Phase 17.2.2 reconciled the files, and Phase 17.2.3 verified 11/11 automated reconciliation tests.
