# TERRA TRACE — PHASE 17.2.1: TASK 9 REPORT
## INDEPENDENT DEFECT REGISTER & AUDIT FINDINGS

**Auditor:** Principal AI Systems Auditor & Security Verification Lead  
**Date:** 2026-11-20  
**Phase:** 17.2.1 Independent Challenge  

---

### 1. Master Defect & Finding Register

```
+-----------------------------------------------------------------------------------------------+
| Finding ID     | Severity | Subsystem          | Title / Defect Summary       | Status        |
+----------------+----------+--------------------+------------------------------+---------------+
| FINDING-PG-01  | HIGH     | Policy Gate Engine | Multi-Domain False Rejection | OPEN (NEW)    |
| FINDING-ART-01 | HIGH     | Documentation QA   | Narrative vs Trace Mismatch  | OPEN (NEW)    |
| FINDING-QN-01  | MEDIUM   | Query Normalizer   | Unaccented Negation Bypass   | OPEN (NEW)    |
| FINDING-QN-03  | MEDIUM   | Query Normalizer   | Dual-Lot Ambiguity Blind Spot| OPEN (NEW)    |
| FINDING-QN-04  | MEDIUM   | Query Normalizer   | CAS Prefix Pollution         | OPEN (NEW)    |
| FINDING-ART-02 | MEDIUM   | Benchmarking QA    | Unverified PgBouncer Claims  | OPEN (NEW)    |
| FINDING-QN-02  | LOW      | Query Normalizer   | Unaccented Noun Collision    | OPEN (NEW)    |
| FINDING-QN-05  | LOW      | Query Normalizer   | Missing Checksum Arithmetic  | OPEN (NEW)    |
| FINDING-DBC-01 | LOW      | Database Client    | Unpooled TCP Connection Lat  | DIAGNOSED     |
| DEFECT-GEM-01  | MEDIUM   | LLM Provider       | Gemini Live Key Unset        | BLOCKED (ENV) |
+-----------------------------------------------------------------------------------------------+
```

---

### 2. Comprehensive Finding Details

#### FINDING-PG-01: Policy Gate Multi-Domain False Rejection
- **Severity:** HIGH
- **File:** `services/verifier/policy_gate.py`
- **Class / Function:** `PolicyGateEngine._evaluate_internal` (lines 415–440)
- **Evidence:** When `user_lot` is set from a compound query (e.g. `user_lot="LOT-123"`), PolicyGate tests `user_lot` against EVERY citation in the answer, including environmental telemetry (`STATION-HN-01`) or chemical substance records.
- **Reproduction Command:**
  ```powershell
  python scripts/audit_task4_policy_gate_challenge.py
  ```
- **Actual Result:** `decision: block`, Issue: `[critical] LOT_MISMATCH: User queried identifier 'LOT-123' mismatches cited evidence identifiers {'STATION-HN-01'}`.
- **Status:** **OPEN**
- **Recommended Remediation:** Scope `user_lot` validation exclusively to product-related citations (`recall_notice`, `product_catalog`), or match environmental station IDs against `user_station` and CAS numbers against `user_substance`.

#### FINDING-ART-01: Discrepancy Between Text Report and Raw JSON Trace
- **Severity:** HIGH
- **File:** `reports/phase17_2/03_MULTI_AGENT_EXECUTION_PROOF.md` vs `reports/phase17_2/multi_agent_execution_traces.json`
- **Evidence:** The text report claimed Scenario D was an authorized clinical query (`PT-HN-2026-001`, `APPROVED`) and Scenario E was `APPROVED`. The raw trace proves Scenario D was an unauthorized patient query that was **`BLOCKED`** for HIPAA privacy, and Scenario E was **`BLOCKED`** due to an active product recall.
- **Reproduction Command:** Inspect lines 236–312 and 315–420 of `reports/phase17_2/multi_agent_execution_traces.json`.
- **Actual Result:** Text documentation directly conflicts with underlying JSON evidence.
- **Status:** **OPEN**
- **Recommended Remediation:** Update `03_MULTI_AGENT_EXECUTION_PROOF.md` to reflect the actual queries, correlation IDs, and fail-closed blocked results recorded in `multi_agent_execution_traces.json`.

#### FINDING-QN-01: Unaccented Vietnamese Negation Prefix Bypass
- **Severity:** MEDIUM
- **File:** `packages/agents/query_normalizer.py`
- **Function:** `extract_negated_identifiers` (line 34)
- **Evidence:** `NEGATION_PREFIX_PATTERN` only matches accented tokens (`không phải`, `đừng kiểm tra`, `loại trừ`). Unaccented tokens (`khong kiem tra lo LOT-OLD-999`) bypass negation entirely.
- **Reproduction Command:**
  ```python
  from packages.agents.query_normalizer import normalize_query_parameters
  res = normalize_query_parameters("Khong kiem tra lo LOT-OLD-999, hay kiem tra lo LOT-NEW-111")
  # res.negated_lots is []
  # res.lot is "LOT-OLD-999"
  ```
- **Actual Result:** Negated lot is extracted as the active primary target.
- **Status:** **OPEN**
- **Recommended Remediation:** Add unaccented negation keywords to regex pattern.

#### FINDING-QN-03: Dual-Lot Ambiguity Blind Spot
- **Severity:** MEDIUM
- **File:** `packages/agents/query_normalizer.py`
- **Function:** `normalize_query_parameters` (line 268)
- **Evidence:** Ambiguity condition is `len(extracted_lots) > 2`. When exactly 2 lots are provided (`LOT-A` and `LOT-B`), `is_ambiguous` remains `False`, and `res.lot` arbitrarily picks `LOT-A`.
- **Reproduction Command:**
  ```python
  res = normalize_query_parameters("Kiem tra ca hai lo LOT-A-123 va lo LOT-B-999")
  # res.is_ambiguous is False
  ```
- **Actual Result:** Dual-lot queries are not flagged as ambiguous.
- **Status:** **OPEN**
- **Recommended Remediation:** Update condition to `len(extracted_lots) > 1`.

#### FINDING-QN-04: Substance CAS Identifier Prefix Pollution
- **Severity:** MEDIUM
- **File:** `packages/agents/query_normalizer.py`
- **Function:** `normalize_query_parameters` (line 197)
- **Evidence:** Regex `r"\b(cas[\s:#-]*\d{2,7}-\d{2}-\d)\b"` extracts `"cas 50-00-0"` with prefix. Downstream tools searching for `"50-00-0"` fail exact match.
- **Reproduction Command:**
  ```python
  res = normalize_query_parameters("Kiem tra hoa chat formaldehyde cas 50-00-0")
  # res.substance_id == "cas 50-00-0"
  ```
- **Actual Result:** Prefix `"cas "` is retained in `substance_id`.
- **Status:** **OPEN**
- **Recommended Remediation:** Strip `"cas"` and punctuation from normalized CAS value.

#### FINDING-ART-02: Speculative PgBouncer Performance Claims
- **Severity:** MEDIUM
- **File:** `reports/phase17_2/05_DATABASE_PERFORMANCE.md`
- **Evidence:** The report asserted PgBouncer would achieve `< 5ms` E2E retrieval, but PgBouncer was never installed or tested.
- **Actual Result:** Claim is theoretical, not empirical.
- **Status:** **DOCUMENTED (NOT VERIFIED)**
- **Recommended Remediation:** Formally mark PgBouncer performance improvement as unverified until measured in staging.
