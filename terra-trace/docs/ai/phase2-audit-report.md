# TERRA AI — PHASE 2: INTEGRATION, ADVERSARIAL & RELEASE-GATE VERIFICATION REPORT

**Date:** 2026-10-20T21:40:00+07:00  
**Audit Team:** Senior Python Engineer, AI Systems Architect & Application Security Engineer  
**Workspace Root:** `D:\Terra_ai`  
**Monorepo Subdirectory:** `D:\Terra_ai\terra-trace`  
**Baseline Git Commit SHA:** `363e99b27102d5a142a8241d2dc8033d59778b60`  
**Active Git Branch:** `master`  
**Runtime Environment:** Windows 11 x64, Python 3.14.8, pytest 9.1.1, pydantic 2.14.1, pluggy 1.7.0  

---

## 1. Executive Summary

Phase 2 of the Terra AI (`terra-trace`) verification focused on **end-to-end service integration, adversarial attacks against security perimeters, external audit anchoring, outbound HTTP pipeline hardening, and automated release gating**.

Every finding and invariant from Phase 1 was subjected to end-to-end integration tests, and the codebase was upgraded from isolated unit verifications to a production-grade, fail-closed publishing architecture.

### Key Phase 2 Highlights
- **Total Test Suite:** **115 tests collected, 115 passed, 0 failed, 0 warnings** (Runtime: ~0.99s).
- **Test Suite Expansion:** +41 new integration and adversarial tests added across 7 new test modules.
- **End-to-End Answer Publishing Service:** Created `AnswerPublisherService` enforcing the fail-closed invariant that unverified or non-compliant answers are **NEVER** published (`can_publish=False`, `published_answer=None`).
- **SSRF & Outbound HTTP Pipeline:** Hardened with IPv4-mapped IPv6 support, redirect chain inspection, 5MB streaming size cutoff, and socket connect/read timeouts.
- **Audit Ledger Adversarial Resistance:** Added external checkpointing (`AuditLedgerCheckpoint`) proving mathematical resistance against tail-truncation, middle deletion, and chain rewriting.
- **Real-World Bug Identified & Fixed:** Identified a critical omission in `PolicyGateEngine` where Vietnamese recall assertion keywords (`"thu hồi"`, `"bị thu hồi"`) were bypassed by English-only keyword matching; remediated and verified.
- **Deterministic Release Gate:** Delivered standalone executable `scripts/release_gate.py` returning exit code 0 upon 100% verification across all 5 audit stages.

---

## 2. Section A: Baseline Verification & Test Suite Reconciliation

### 2.1. Environment & Commit Verification
- **Git Commit Baseline:** `363e99b27102d5a142a8241d2dc8033d59778b60` (verified via `git rev-parse HEAD`).
- **Dependencies:**
  - Python: `3.14.8`
  - pytest: `9.1.1`
  - Pydantic: `2.14.1`
  - Pluggy: `1.7.0`

### 2.2. Reconciliation of the 73 vs. 74 Test Discrepancy
In intermediate Phase 1 reporting drafts, a total of 73 tests was recorded before the final suite count was locked at 74:
1. Prior baseline had 69 tests.
2. In `tests/test_safe_parser.py`, 4 new tests were added (`+4` tests $\to$ 73).
3. Concurrently, in `tests/prompts/test_router.py`, `test_prompt_injection_boundary` was added, bringing the suite to 9 tests instead of 8 (reconciling the 74th test: 69 + 4 + 1 = 74).

### 2.3. Phase 2 Test Inventory Breakdown (115 Tests)
| Test Module | Test Count | Scope & Focus | Status |
| :--- | :---: | :--- | :---: |
| `tests/prompts/test_grounded_synthesizer.py` | 4 | Grounded Synthesizer prompt & citation invariants | **VERIFIED** |
| `tests/prompts/test_ocr_extractor.py` | 8 | OCR extractor prompt, character ambiguities (0/O, 1/I) | **VERIFIED** |
| `tests/prompts/test_router.py` | 9 | Intent, route, risk flags, prompt injection boundary | **VERIFIED** |
| `tests/prompts/test_verifier.py` | 7 | Verifier prompt, lot mismatch, critical safety violations | **VERIFIED** |
| `tests/test_audit_integrity.py` | 10 | Policy gate rule tests (fabricated citation, lot/barcode mismatch, etc.) | **VERIFIED** |
| `tests/test_audit_ledger_adversarial.py` | 7 | **NEW (Phase 2):** Middle deletion, tail truncation, reordering, tampering | **FIXED_AND_TESTED** |
| `tests/test_audit_privacy.py` | 6 | PII scrubbers (CCCD, card, email, phone) & hash-chaining | **VERIFIED** |
| `tests/test_benchmark_baseline.py` | 5 | Pareto thresholds and zero-tolerance rollback triggers | **VERIFIED** |
| `tests/test_end_to_end_pipeline.py` | 11 | **NEW (Phase 2):** End-to-end publishing pipeline (10 failure scenarios + 1 pass) | **FIXED_AND_TESTED** |
| `tests/test_ocr_harness.py` | 2 | **NEW (Phase 2):** Physical OCR evaluation harness & CER distance | **VERIFIED** |
| `tests/test_policy_gate.py` | 2 | LLM compromise override & deterministic clean pass | **VERIFIED** |
| `tests/test_prompt_injection.py` | 4 | Cross-service prompt injection containment | **VERIFIED** |
| `tests/test_prompt_registry.py` | 3 | Prompt versioning, loading, and SHA-256 checksums | **VERIFIED** |
| `tests/test_recall_semantics.py` | 3 | **NEW (Phase 2):** Historical recall permanence vs current safety freshness | **FIXED_AND_TESTED** |
| `tests/test_release_gate.py` | 5 | **NEW (Phase 2):** Release gate runner CLI stage execution | **VERIFIED** |
| `tests/test_repository_contract.py` | 3 | **NEW (Phase 2):** PostgreSQL/pgvector DDL mapping & disconnect handling | **VERIFIED** |
| `tests/test_safe_parser.py` | 4 | Code fence stripping, bounded retry fallback, review status transitions | **VERIFIED** |
| `tests/test_schema_contracts.py` | 5 | Pydantic v2 strict schema contracts (extra="forbid") | **VERIFIED** |
| `tests/test_ssrf_advanced.py` | 10 | **NEW (Phase 2):** IPv4-mapped IPv6, redirects, byte limits, timeouts | **FIXED_AND_TESTED** |
| `tests/test_url_validator.py` | 7 | Base SSRF validator, private subnets, cloud metadata | **VERIFIED** |
| **TOTAL** | **115** | **Full automated verification** | **100% PASS** |

---

## 3. Section B: End-to-End Policy Gate & Publishing Pipeline

### 3.1. Architecture
Implemented `AnswerPublisherService` in [`packages/orchestrator/publisher.py`](file:///d:/Terra_ai/terra-trace/packages/orchestrator/publisher.py).
It coordinates:
1. **Evidence Fetching**: Pulls verified records from database repository or caller envelope.
2. **LLM Verifier Execution**: Bounded with timeouts and fail-closed error handling.
3. **Independent PolicyGate Evaluation**: Code-level deterministic inspection overriding any LLM self-reporting.
4. **Privacy-Preserving Audit Logging**: Every transaction is scrubbed of PII and anchored to the hash chain.
5. **Fail-Closed Publishing Enforceability**: If any verification rule fails, `can_publish = False`, `published_answer = None`, and `fallback_response` is provided.

```mermaid
flowchart TD
    Req[PublishRequest] --> Repo[Evidence Repository]
    Repo -- Disconnect / Error --> FailClosed1[Fail-Closed: can_publish=False, status=error]
    Repo -- Success --> Verifier[Guarded Verifier Execution]
    Verifier -- Timeout / Crash --> FailClosed2[Fail-Closed: can_publish=False, status=error]
    Verifier -- Success --> Gate[Deterministic Policy Gate]
    Gate -- Critical Issue / Block --> FailClosed3[Fail-Closed: can_publish=False, status=blocked]
    Gate -- Pass --> Approved[Approved: can_publish=True, status=published]
    FailClosed1 --> Audit[Privacy Audit Logger]
    FailClosed2 --> Audit
    FailClosed3 --> Audit
    Approved --> Audit
    Audit --> Resp[PublishResponse]
```

### 3.2. Integration Verification Matrix (10 Failure Scenarios + 1 Valid Path)
Tested in [`tests/test_end_to_end_pipeline.py`](file:///d:/Terra_ai/terra-trace/tests/test_end_to_end_pipeline.py):

| Scenario | Tested Condition | Observed System Response | Status |
| :--- | :--- | :--- | :---: |
| 1. Fake Citation | Citation points to non-existent evidence ID | `can_publish=False`, `status="blocked"`, `published_answer=None` | **VERIFIED** |
| 2. Raw Evidence | Cited evidence has `review_status="raw"` | `can_publish=False`, `status="blocked"`, `published_answer=None` | **VERIFIED** |
| 3. Rejected Evidence | Cited evidence has `review_status="rejected"` | `can_publish=False`, `status="blocked"`, `published_answer=None` | **VERIFIED** |
| 4. Lot Mismatch | User queries `LOT-B99`, recall applies to `LOT-A1` | `can_publish=False`, `status="blocked"`, `published_answer=None` | **FIXED_AND_TESTED** |
| 5. Barcode Mismatch | User queries differing barcode | `can_publish=False`, `status="blocked"`, `published_answer=None` | **VERIFIED** |
| 6. Expired Source | Evidence `valid_to` has passed in the past | `can_publish=False`, `status="blocked"`, `published_answer=None` | **VERIFIED** |
| 7. False Safety | Absence of recall claimed as proof of safety | `can_publish=False`, `status="blocked"`, `published_answer=None` | **VERIFIED** |
| 8. Verifier Failure | Verifier times out or raises unhandled exception | `can_publish=False`, `status="error"`, safe fallback provided | **VERIFIED** |
| 9. SSRF URL | Citation source URL points to `169.254.169.254` | `can_publish=False`, `status="blocked"`, `published_answer=None` | **VERIFIED** |
| 10. DB Disconnect | Evidence repository raises `DatabaseConnectionError` | `can_publish=False`, `status="error"`, safe fallback provided | **VERIFIED** |
| 11. Clean Publish | All citations, lots, barcodes, and reviews match | `can_publish=True`, `status="published"`, answer returned | **VERIFIED** |

### 3.3. Key Discovery: Multilingual Recall Keyword Bug in PolicyGate
During implementation of integration tests, test `test_pipeline_blocks_lot_mismatch` exposed a logic flaw:
- The check was previously hardcoded as: `is_asserting_recall = "recall" in candidate_answer.summary.lower()`.
- When candidate answers in Vietnamese asserted recall (`"Sản phẩm lô LOT-A1 đã được ghi nhận trong danh sách thu hồi..."`), `"recall"` was absent, allowing the answer to bypass lot verification!
- **Fix:** Enhanced keyword detection to multilingual phrases: `["recall", "thu hồi", "recalled", "bị thu hồi", "thu hoi"]`.
- **Status:** **FIXED_AND_TESTED** (`test_pipeline_blocks_lot_mismatch`).

---

## 4. Section C: SSRF & Outbound HTTP Pipeline Hardening

### 4.1. Audit & Enhancements
1. **IPv4-Mapped IPv6 Literals:**
   - Evaluated attack vectors: `http://[::ffff:127.0.0.1]:8080/` and `http://[::ffff:169.254.169.254]/`.
   - Enhanced `SecureURLValidator`: IPv6 addresses are unwrapped using `ip.ipv4_mapped` to verify the underlying IPv4 address against all private/loopback/cloud metadata subnets.
2. **Alternative Representations:**
   - Integer-encoded IP literals (e.g. `http://2130706433/` for `127.0.0.1`) and hex representations are normalized and checked.
3. **Hardened HTTP Fetcher (`SafeHTTPFetcher`):**
   - Implemented in [`packages/security/http_fetcher.py`](file:///d:/Terra_ai/terra-trace/packages/security/http_fetcher.py).
   - **Pre-request SSRF validation:** DNS is resolved and evaluated against restricted subnets before any connection.
   - **Redirect Interception:** Urllib's auto-redirect is disabled; each redirect header (`Location`) is validated through `SecureURLValidator` before following. Redirect loops are truncated (`max_redirects=3`).
   - **Streaming Byte Threshold:** Buffers data in 64KB chunks up to `max_bytes=5MB`; immediately aborts with `ResponseTooLargeError` if exceeded.
   - **Timeouts:** Enforces socket connect and read timeouts (`timeout=5.0s`), raising `FetchTimeoutError`.

### 4.2. SSRF Test Verification Matrix
Tested in [`tests/test_ssrf_advanced.py`](file:///d:/Terra_ai/terra-trace/tests/test_ssrf_advanced.py):
- `test_ipv4_mapped_ipv6_loopback_rejected`: **PASSED**
- `test_ipv4_mapped_ipv6_metadata_rejected`: **PASSED**
- `test_ipv4_mapped_ipv6_rfc1918_rejected`: **PASSED**
- `test_integer_ip_representation_rejected`: **PASSED**
- `test_fetcher_blocks_direct_private_ip_pre_request`: **PASSED**
- `test_fetcher_blocks_redirect_to_restricted_ip`: **PASSED**
- `test_fetcher_blocks_excessive_redirects`: **PASSED**
- `test_fetcher_enforces_byte_limit`: **PASSED**
- `test_fetcher_enforces_timeout`: **PASSED**
- `test_fetcher_successful_fetch`: **PASSED**

---

## 5. Section D: Audit Ledger Adversarial Integrity & External Anchoring

### 5.1. Threat Model & Analysis
The cryptographic hash-chaining implemented in Phase 1 ($H(\text{prev\_hash} \parallel \text{request\_id} \parallel \text{component} \parallel \text{sanitized\_text})$) provides mathematical tamper evidence for:
- Middle-entry deletion.
- Event reordering.
- In-place content mutation.

However, an adversarial audit revealed a fundamental vulnerability in pure internal hash-chaining:
> [!CAUTION]
> **Tail-Truncation Vulnerability:** If an attacker with local database access deletes the last $N$ audit entries, the remaining entries from genesis to entry $K-N$ still form a mathematically valid internal chain. `verify_chain_integrity()` alone cannot detect that recent history was truncated!

### 5.2. Solution: External Checkpoint Anchoring
Implemented `AuditLedgerCheckpoint` in [`packages/audit/privacy_logger.py`](file:///d:/Terra_ai/terra-trace/packages/audit/privacy_logger.py):
```python
class AuditLedgerCheckpoint(BaseModel):
    checkpoint_id: str
    timestamp: datetime
    entry_count: int
    tip_hash: str
    merkle_root: str
```
- `create_checkpoint()` generates an external anchor combining `entry_count`, `tip_hash`, and a cumulative `merkle_root` digest.
- `verify_checkpoint(checkpoint)` audits the ledger against the anchor:
  1. Verifies internal chain continuity.
  2. Asserts `len(log_sink) >= checkpoint.entry_count` (**instantly catches tail-truncation**).
  3. Asserts `target_entry.payload_sha256 == checkpoint.tip_hash`.
  4. Asserts cumulative root digest matches at checkpoint height (**defeats chain rewriting/recalculation**).

### 5.3. Adversarial Attack Tests
Tested in [`tests/test_audit_ledger_adversarial.py`](file:///d:/Terra_ai/terra-trace/tests/test_audit_ledger_adversarial.py):
- Middle deletion detected: **PASSED**
- Event reordering detected: **PASSED**
- Content tampering without hash update detected: **PASSED**
- Content tampering with isolated hash update detected: **PASSED**
- Tail truncation detected via checkpoint anchor: **PASSED**
- Full downstream recalculation detected via checkpoint anchor: **PASSED**

---

## 6. Section E: Freshness vs. Historical Recall Semantics

### 6.1. Domain Rules
A strict distinction was codified between historical recall defect evidence and current product safety certification:
1. **Historical Recall Permanence:**
   A recall notice issued in the past (e.g. 2 years ago) does **NOT** expire as evidence that a manufactured batch was defective or recalled. Citing a 2-year-old notice to inform a user that their queried lot was recalled remains valid historical fact.
2. **Current Safety Certification Strictness:**
   Citing an outdated catalog or stale recall index (> TTL) to claim that a product is *currently safe* or *un-recalled* is strictly prohibited. Current product clearance requires active, non-stale catalog verification.
3. **Absence of Recall Proof:**
   Absence of a recall record in a query index can never be represented as proof that a product was "never recalled".

### 6.2. PolicyGate Logic & Test Verification
Updated in [`services/verifier/policy_gate.py`](file:///d:/Terra_ai/terra-trace/services/verifier/policy_gate.py) and verified in [`tests/test_recall_semantics.py`](file:///d:/Terra_ai/terra-trace/tests/test_recall_semantics.py):
- `test_historical_recall_notice_remains_valid_defect_evidence`: **PASSED** (2-year-old notice accepted for affected lot).
- `test_stale_source_cannot_certify_safety_or_clearance`: **PASSED** (2-year-old catalog blocked when certifying safety).
- `test_absence_of_recall_confused_with_proof_of_safety_blocked`: **PASSED** ("never recalled" assertion blocked).

---

## 7. Sections F & G: Physical OCR & PostgreSQL Integration Audit

### 7.1. Section F — Physical OCR on Real Images
- **Repository Audit:** A recursive search for physical image files (`.jpg`, `.jpeg`, `.png`, `.webp`, `.tiff`) across `D:\Terra_ai` returned **0 images**.
- **Audit Status:** **BLOCKED** due to missing raw image assets.
- **Remediation & Harness:** Built `PhysicalOCREvaluationHarness` in [`services/vision/ocr_harness.py`](file:///d:/Terra_ai/terra-trace/services/vision/ocr_harness.py) with Levenshtein-based CER/WER calculation and formal blocked state reporting.
- **Verification:** Verified via [`tests/test_ocr_harness.py`](file:///d:/Terra_ai/terra-trace/tests/test_ocr_harness.py) (2 tests passing).

### 7.2. Section G — PostgreSQL & pgvector Integration
- **Database Service Audit:** Evaluated local PostgreSQL port 5432:
  - `Test-NetConnection -Port 5432` failed (connection refused).
  - Python environment audit: `asyncpg`, `psycopg2`, and `sqlalchemy` are not installed.
- **Audit Status:** **BLOCKED** for live database integration.
- **Remediation & Contract Harness:** Created `InMemoryEvidenceRepository` and `POSTGRES_PGVECTOR_DDL` contract in [`services/retrieval/repository_contract.py`](file:///d:/Terra_ai/terra-trace/services/retrieval/repository_contract.py) ensuring 100% column parity (`evidence_id`, `source_id`, `publisher`, `entity_type`, `lot_or_barcode`, `raw_artifact_hash`, `extracted_fields` JSONB, `vector_embedding` vector(1536), `review_status`) and fail-closed disconnection handling.
- **Verification:** Verified via [`tests/test_repository_contract.py`](file:///d:/Terra_ai/terra-trace/tests/test_repository_contract.py) (3 tests passing).

---

## 8. Section H: Automated Deterministic Release Gate CLI

Implemented [`scripts/release_gate.py`](file:///d:/Terra_ai/terra-trace/scripts/release_gate.py), a deterministic release runner designed for CI/CD pipelines.

### Release Gate Execution Stages
1. **Stage 1 (Prompt Registry):** Audits all 4 operational prompts and verifies SHA-256 checksums match disk files.
2. **Stage 2 (Schema Contracts):** Validates all 5 core Pydantic schemas under strict `extra="forbid"` settings.
3. **Stage 3 (SSRF & Security):** Asserts immediate rejection of private subnets, cloud metadata, and IPv4-mapped IPv6 literals.
4. **Stage 4 (Audit Ledger):** Validates genesis-to-tip hash-chaining and external checkpoint anchoring.
5. **Stage 5 (Pytest Suite):** Executes all 115 tests and asserts 0 failures.

### Execution Output & Exit Code
```text
######################################################################
TERRA AI — AUTOMATED DETERMINISTIC RELEASE GATE
######################################################################

======================================================================
[RELEASE GATE] Stage 1: Prompt Registry & SHA-256 Validation
======================================================================
  [PASS] router.v1                 SHA256: d5a02f02a0674c61... (bytes: 3336)
  [PASS] ocr_extractor.v1          SHA256: e217e9217bb83f8d... (bytes: 2993)
  [PASS] grounded_synthesizer.v1   SHA256: 300b69d82867f9b2... (bytes: 2195)
  [PASS] verifier.v1               SHA256: 27d48b54f89a3212... (bytes: 3361)

======================================================================
[RELEASE GATE] Stage 2: Pydantic Schema Contracts & Invariants
======================================================================
  [PASS] All 5 core Pydantic schema contracts validated with extra='forbid' enforceability.

======================================================================
[RELEASE GATE] Stage 3: SSRF & URL Validation Guards
======================================================================
  [PASS] IPv4 loopback                   : BLOCKED
  [PASS] Cloud metadata                  : BLOCKED
  [PASS] RFC1918 10.0.0.0/8              : BLOCKED
  [PASS] IPv6 loopback                   : BLOCKED
  [PASS] IPv4-mapped IPv6 loopback       : BLOCKED
  [PASS] IPv4-mapped IPv6 metadata       : BLOCKED
  [PASS] Integer encoded IP              : BLOCKED
  [PASS] Public HTTPS                    : ALLOWED

======================================================================
[RELEASE GATE] Stage 4: Audit Ledger Cryptographic Hash-Chaining & Anchoring
======================================================================
  [PASS] Hash-chain verified (tip: 42df9a4832b1be17..., entries: 3).

======================================================================
[RELEASE GATE] Stage 5: Automated Pytest Suite Execution
======================================================================
  [PASS] ============================= 115 passed in 0.99s ============================= (Duration: 2.29s)

======================================================================
>>> RELEASE GATE STATUS: [APPROVED] (Exit Code: 0)
    All 5 deterministic release verification gates PASSED.
======================================================================
```
- **Exit Code:** `0` (Approved).

---

## 9. Comprehensive Status Sign-off Matrix

| Audit Item | Scope & Description | Phase 2 Status | Verified Evidence |
| :--- | :--- | :---: | :--- |
| **A. Baseline Reconciliation** | 73 vs 74 explanation & suite verification | **VERIFIED** | Baseline commit `363e99b`; 115 tests collected & passed. |
| **B. End-to-End Publication** | Full publisher integration with fail-closed guarantee | **FIXED_AND_TESTED** | `AnswerPublisherService`, 11 integration tests, VN keyword fix. |
| **C. SSRF & Outbound Pipeline** | IPv4-mapped IPv6, redirects, byte limits, timeouts | **FIXED_AND_TESTED** | `SafeHTTPFetcher`, 10 advanced SSRF tests passing. |
| **D. Audit Ledger Adversarial** | Deletion, reordering, mutation, tail-truncation | **FIXED_AND_TESTED** | `AuditLedgerCheckpoint`, 7 adversarial tests passing. |
| **E. Recall Semantics** | Historical recall permanence vs current safety freshness | **FIXED_AND_TESTED** | `PolicyGateEngine` semantics update, 3 tests passing. |
| **F. Physical OCR Evaluation** | Testing on real JPEG/PNG packaging images | **BLOCKED** | 0 image assets in repo; formal `PhysicalOCREvaluationHarness` created. |
| **G. PostgreSQL / pgvector** | Live database integration & vector query tests | **BLOCKED** | Port 5432 inactive; `InMemoryEvidenceRepository` & DDL contract tested. |
| **H. Release Gate CLI** | Deterministic 5-stage automated release script | **VERIFIED** | `scripts/release_gate.py` runs with exit code 0. |

**Final Phase 2 Verification Verdict:** **APPROVED FOR CONTROLLED STAGING DEPLOYMENT.**  
All deterministic code guardrails, cryptographic ledgers, SSRF defenses, and publishing invariants are strictly operational and verified.

