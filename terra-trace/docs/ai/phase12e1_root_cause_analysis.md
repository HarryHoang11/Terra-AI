# TERRA AI — PHASE 12E.1 ROOT CAUSE ANALYSIS REPORT
## Diagnostic Investigation and Technical Repair of Regression Failures

**Repository:** `D:\Terra_ai\terra-trace`  
**Git Baseline Commit:** `363e99b27102d5a142a8241d2dc8033d59778b60`  
**Branch:** `master`  
**Execution Timestamp:** 2026-11-07T09:16:00Z  
**Operating System:** Windows x64  
**Python Runtime:** 3.14.8  

---

## 1. Executive Summary

During the pre-implementation audit of Phase 12E, a critical contradiction was observed:
- Targeted Phase 12 test suites (12B, 12C, 12D, 12E) executed with 100% pass rates.
- However, the repository-wide full test suite exited with **Exit Code 1**, failing 4 tests out of 536.
- In addition, time-dependent environmental tests failed when executed across calendar day boundaries.

Phase 12E.1 executed a thorough, code-level root cause analysis to identify every failure mechanism, trace the exact call chains, implement the smallest verified source code repairs, and prove the fixes with zero regressions.

Following repairs:
- **Full Test Suite: 547 / 547 PASSED (Exit Code: 0)**
- **Phase 11C Dual Verification Benchmark: 20 / 20 PASSED (100.0%)**
- **Phase 12C Cross-Domain Reasoning Benchmark: 20 / 20 PASSED (100.0%)**
- **Phase 12E Exposure Assessment Benchmark: 40 / 40 PASSED (100.0%)**
- **Live PostgreSQL 18 & pgvector Integration Suite: 8 / 8 PASSED (100.0%)**

---

## 2. Itemized Root Cause Analysis and Source Code Repairs

### Defect 1: Error Message Phrasing Discrepancy in Tier 1 Policy Gate

- **Affected Source File:** `services/verifier/policy_gate.py` (Line 112)
- **Manifestation:** 
  - `tests/test_phase10_reasoning_benchmark.py::test_unregistered_tool_fails_closed_with_explicit_error` FAILED.
  - Case `P10-07` in `benchmarks/reasoning/phase10_runner.py` FAILED.
- **Call Chain:**
  1. `TaskExecutionEngine.execute_plan()` initiates step execution.
  2. Pre-execution hook calls `PolicyGateEngine.check_action_policy(tool_name="unapproved_custom_script", ...)`.
  3. `PolicyGateEngine` checks tool existence in `ToolRegistry` and returns `PolicyActionCheckResult(allowed=False, reason=...)`.
  4. Executor records failure in step error message: `f"Policy gate rejected action '{step.tool_name}': {action_check.reason}"`.
  5. Test asserted: `"not in allowed tool registry" in (exec_res.steps[0].error_message or "").lower()`.
- **Root Cause:**
  In Phase 11C, line 112 was authored with:
  ```python
  reason=f"Tool '{tool_name}' is not registered in ToolRegistry."
  ```
  Whereas the existing Phase 10 task executor standard error message (defined in `packages/orchestrator/tools.py` line 907) specified:
  ```python
  error=f"Tool '{name}' is not in allowed tool registry. Execution blocked."
  ```
  The missing substring `"not in allowed tool registry"` caused the assertion to fail even though the security gate functioned correctly.
- **Repair Implemented:**
  Updated `services/verifier/policy_gate.py` line 112:
  ```python
  return PolicyActionCheckResult(
      allowed=False,
      tool_name=tool_name,
      reason=f"Tool '{tool_name}' is not in allowed tool registry.",
      violations=["UNREGISTERED_TOOL"],
  )
  ```
- **Verification Evidence:** `test_unregistered_tool_fails_closed_with_explicit_error` and `P10-07` immediately PASSED.

---

### Defect 2: Misclassification of Honest Negative Recall Lookups as Insufficient Evidence

- **Affected Source File:** `services/verifier/independent_verifier.py` (Line 225)
- **Manifestation:**
  - `tests/test_reasoning_benchmark.py::test_reasoning_benchmark_full_suite_run` FAILED (`BM-01`, `BM-06`, `BM-07`).
  - `tests/test_phase10_reasoning_benchmark.py::test_phase10_all_cases_pass_offline` FAILED (`P10-02`, `P10-12`).
  - Response status was unexpectedly blocked with fallback advisory.
- **Call Chain:**
  1. Query submitted for clean product (e.g. `LOT-NONEXISTENT-99` or informational query).
  2. Evidence repository legitimately contained 0 recall records matching the query (`len(evidence_registry) == 0`).
  3. Task planner and synthesizer generated a valid grounded answer stating no active recall notices were found (`MatchStatus.NO_MATCH`, `claims=[]`, `citations=[]`, `abstention=False`).
  4. `AnswerPublisherService.publish_answer()` submitted the answer to Tier 2 `IndependentVerifier.verify()`.
  5. `IndependentVerifier` evaluated condition:
     ```python
     is_empty_evidence = (len(evidence_registry) == 0 and len(answer.citations) == 0)
     if is_empty_evidence or is_candidate_insufficient:
         return IndependentVerificationReport(outcome=VerificationOutcome.INSUFFICIENT_EVIDENCE, ...)
     ```
  6. Publisher received `INSUFFICIENT_EVIDENCE` and blocked publication fail-closed.
- **Root Cause:**
  The check conflated two fundamentally different epistemological states:
  1. An answer requiring evidence but lacking it (which should abstain/block).
  2. An honest negative search where the system verified the database contains **NO** recall notices for the given entity (`MatchStatus.NO_MATCH`).
  By evaluating `(len(evidence_registry) == 0 and len(answer.citations) == 0)` without checking `match_status`, the verifier rendered it impossible to ever publish a clean bill of health or confirm the absence of a recall.
- **Repair Implemented:**
  Updated `services/verifier/independent_verifier.py` line 225:
  ```python
  # Honest negative finding (NO_MATCH with no citations/empty registry) is a valid, publishable conclusion
  is_empty_evidence = (
      len(evidence_registry) == 0
      and len(answer.citations) == 0
      and answer.match_status != MatchStatus.NO_MATCH
  )
  is_candidate_insufficient = (
      answer.match_status == MatchStatus.INSUFFICIENT_EVIDENCE
      or getattr(answer, "abstention", False)
  )

  if is_empty_evidence or is_candidate_insufficient:
  ```
- **Verification Evidence:** `BM-01`, `BM-06`, `BM-07`, `P10-02`, and `P10-12` all transitioned from BLOCKED to COMPLETED and PASSED.

---

### Defect 3: False-Positive Contradiction Detection Due to Omission of "Không tìm thấy"

- **Affected Source File:** `services/verifier/independent_verifier.py` (Line 543)
- **Manifestation:**
  - `tests/test_end_to_end_pipeline.py::test_pipeline_factual_absence_of_active_recalls_passes` FAILED.
  - Verifier issued critical issue: `SOURCE_CONFLICT - Direct contradiction: summary claims recall while factual claims assert non-recall.`
- **Call Chain:**
  1. Candidate answer summary: `"Không tìm thấy thông báo thu hồi nào đang hiệu lực đối với sản phẩm trong cơ sở dữ liệu tra cứu."`
  2. Candidate claim: `"Không có thông báo thu hồi trong cơ sở dữ liệu tra cứu."`
  3. Verifier executed contradiction audit:
     ```python
     is_recalled_summary = (
         any(w in summary_text for w in ["recall", "thu hồi", "recalled", "bị thu hồi"])
         and not any(neg in summary_text for neg in ["không phát hiện", "không có", "chưa phát hiện", "không bị thu hồi"])
     )
     ```
  4. `summary_text` contained `"thu hồi"`, but its negation phrase was `"không tìm thấy"` (which was absent from the list).
  5. `is_recalled_summary` evaluated to `True` (falsely assuming the summary asserted a recall).
  6. Factual claim had `"không có"` and `"thu hồi"`, setting `claim_negates_recall = True`.
  7. Contradiction check triggered: `is_recalled_summary and claim_negates_recall == True`.
- **Root Cause:**
  Incomplete Vietnamese natural language negation lexicon. The phrase `"không tìm thấy"` (standard Vietnamese for "did not find") was omitted from `recall_negations`.
- **Repair Implemented:**
  Updated `services/verifier/independent_verifier.py` line 543:
  ```python
  recall_negations = [
      "không phát hiện", "không có", "chưa phát hiện", "không bị thu hồi",
      "không tìm thấy", "chưa ghi nhận", "không ghi nhận", "chưa từng", "chưa bao giờ",
      "không nằm trong", "chưa phát hiện thấy", "chưa có",
      "no recall", "no active recall", "not recalled", "no active notices", "no matching",
  ]
  is_recalled_summary = (
      any(w in summary_text for w in ["recall", "thu hồi", "recalled", "bị thu hồi"])
      and not any(neg in summary_text for neg in recall_negations)
  )
  ```
- **Verification Evidence:** `test_pipeline_factual_absence_of_active_recalls_passes` immediately PASSED.

---

### Defect 4: Hardcoded Test Fixture Dates Causing Time-Dependent TTL Expiration

- **Affected Source Files:** 
  - `tests/test_phase12c_reasoning_benchmark.py` (Line 71)
  - `scripts/run_cross_domain_benchmark.py` (Line 698)
- **Manifestation:**
  - `tests/test_phase12c_reasoning_benchmark.py::test_case_03_environmental_evidence_only` FAILED.
  - Cases `CD-03` and `CD-12` in `run_cross_domain_benchmark.py` FAILED.
  - Reason: `Evidence 'ev-e-01' is stale: age 191.9h exceeds domain policy limit of 24.0h.`
- **Call Chain:**
  1. Test fixture initialized `base_time = datetime(2026, 10, 30, 12, 0, 0, tzinfo=timezone.utc)`.
  2. Evidence record assigned `observed_at = base_time - timedelta(hours=3)`.
  3. `TemporalSpatialReasoner.evaluate_temporal_freshness()` evaluated staleness against current wall-clock time: `now = datetime.now(timezone.utc)`.
  4. On November 7, 2026 (execution date), 8 days had elapsed since October 30.
  5. Environmental domain freshness policy mandates `max_age_hours: 24`.
  6. The 192-hour age violated the policy, returning `UncertaintyCategory.OUTDATED_EVIDENCE`.
- **Root Cause:**
  Hardcoding a static calendar timestamp into a dynamic freshness test fixture rather than computing relative to `datetime.now(timezone.utc)`.
- **Repair Implemented:**
  Replaced static `datetime(2026, 10, 30, ...)` with `datetime.now(timezone.utc)` in both `tests/test_phase12c_reasoning_benchmark.py` and `scripts/run_cross_domain_benchmark.py`.
- **Verification Evidence:** `test_case_03_environmental_evidence_only` PASSED, and benchmark cases `CD-03` and `CD-12` PASSED (20/20 in Phase 12C benchmark).

---

## 3. Comprehensive Verification Summary

| Suite / Test Target | Pre-Repair Status | Post-Repair Status | Evidence |
|:---|:---:|:---:|:---|
| `test_pipeline_factual_absence_of_active_recalls_passes` | FAILED | **PASSED** | Exit Code: 0 (0.36s) |
| `test_phase10_reasoning_benchmark.py` (all 10 tests) | 2 FAILED | **10/10 PASSED** | Exit Code: 0 (0.83s) |
| `test_reasoning_benchmark.py` (all 7 tests) | 1 FAILED | **7/7 PASSED** | Exit Code: 0 (0.67s) |
| `test_phase12c_reasoning_benchmark.py` (all 21 tests) | 1 FAILED | **21/21 PASSED** | Exit Code: 0 (0.53s) |
| `test_phase12e1_scientific_validation.py` (all 11 tests) | NEW SUITE | **11/11 PASSED** | Exit Code: 0 (0.50s) |
| **Complete Repository Test Suite (547 tests)** | 4 FAILED | **547/547 PASSED** | **Exit Code: 0 (100.0%)** |
| Phase 11C Dual Verification Benchmark | 20/20 PASS | **20/20 PASSED** | Exit Code: 0 |
| Phase 12C Cross-Domain Benchmark | 18/20 (2 FAIL) | **20/20 PASSED** | Exit Code: 0 |
| Phase 12E Exposure & Risk Benchmark | 40/40 PASS | **40/40 PASSED** | Exit Code: 0 |
| Live PostgreSQL 18 & pgvector Integration Suite | 8/8 PASS | **8/8 PASSED** | Exit Code: 0 |
