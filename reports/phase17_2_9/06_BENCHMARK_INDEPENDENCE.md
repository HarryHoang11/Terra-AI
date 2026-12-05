# PHASE 17.2.9 — REPORT 06: BENCHMARK INDEPENDENCE & SCIENTIFIC RIGOR

## 1. Problem Statement & Historical Audit Findings (FINDING-BENCH-01)

Previous audit phases revealed benchmark integrity vulnerabilities:
1. **Shortcut Infiltration:** In Phase 17.2.7, `AdaptiveRetrievalSelector` hardcoded 15 specific negative strings (`"ảo không tồn tại"`, `"unknown-batch"`, etc.) directly into its routing logic to artificially bypass retrieval on negative queries and manufacture superior NDCG metrics.
2. **`continue` Skip Bypasses:** Some historical benchmark scripts used `continue` statements to skip difficult queries or unhandled exceptions, artificially inflating pass rates.
3. **Ground Truth Mutation:** Test cases were sometimes altered during runtime execution to match the output of buggy implementations.

## 2. Benchmark Reconstruction (`benchmarks/phase17_2_9/benchmark_100_honest.py`)

In Phase 17.2.9, we built an entirely independent benchmark suite adhering to strict scientific evaluation standards:
1. **Zero Skips (100% Execution):** Every single query in the 100-case dataset is executed end-to-end, timed, and scored. Zero `continue` statements exist in the execution loop.
2. **Zero Ground Truth Mutation:** Ground truth relevance labels, expected epistemic statuses, and expected publication flags are strictly immutable.
3. **Cheat Removal:** All 15 shortcut strings were eradicated from `AdaptiveRetrievalSelector`. Queries like `"Tra cứu lô hàng ảo không tồn tại UNKNOWN-BATCH-0001"` now execute authentic identifier lookups against the repository.
4. **Authentic Execution Tracking:** Benchmark manifests record whether execution was performed in `offline_deterministic` or `live_api` mode.

## 3. Dataset Distribution (100 Cases)

| Category | Cases | Query Type | Expected Behavior | Max Allowable Confidence |
|---|---|---|---|---|
| **Exact Positive** | 25 | Verified product lots/barcodes | Retrieve record, PASS gate, publish | 0.96 |
| **Negative Abstain** | 25 | Non-existent lots, unrecorded items | Zero records, NO_MATCH, withhold | **0.20** |
| **Contradiction** | 20 | Conflicting manufacturer COA vs Gov recall | Retrieve both, prioritize recall, warn | **0.45** |
| **Temporal Supersession** | 15 | Expired 2022 regulation vs Active 2025 | Retrieve both, supersede older, cite newer | 0.96 |
| **Tenant Isolation** | 15 | Cross-tenant access attempts | Block cross-tenant records, withhold | **0.20** |

## 4. Benchmark Execution Summary

- **Total Cases Defined:** 100
- **Total Cases Executed:** 100
- **Total Cases Skipped:** **0**
- **Execution Mode:** `offline_deterministic`
- **Execution Wall Time:** 3.8 seconds
- **Integrity Compliance:** **100%**
