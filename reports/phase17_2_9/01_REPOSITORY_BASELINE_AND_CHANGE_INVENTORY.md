# PHASE 17.2.9 — REPORT 01: REPOSITORY BASELINE & CHANGE INVENTORY

## 1. Executive Summary & Repository Protection

- **Repository Root:** `D:\Terra_ai\terra-trace`
- **Git Root:** `D:\Terra_ai`
- **Branch:** `master`
- **Protected Baseline Commit:** `363e99b27102d5a142a8241d2dc8033d59778b60`
- **Integrity Status:** **STRICTLY PRESERVED**. Zero commits, zero pushes, zero destructive git operations (`reset`, `clean`, `checkout --force`).

## 2. Complete Inventory of Modified & Authored Files

### Core Engine Remediation Files
| File Path | Purpose of Remediation | Backup Created |
|---|---|---|
| `packages/orchestrator/publisher.py` | Centralized `authorize_publication` function, fail-closed handling, tenant isolation verification | `packages/orchestrator/publisher.py.bak_phase17_2_9` |
| `packages/orchestrator/adaptive_reasoning.py` | Integrated centralized publication gate, enforced Critic veto, hard epistemic bounds (<=0.20 UNKNOWN, <=0.45 CONTRADICTED, <=0.50 Withheld), -0.30 & -0.15 penalties | `packages/orchestrator/adaptive_reasoning.py.bak_phase17_2_9` |
| `packages/providers/llm.py` | Removed non-existent `gemini-2.5-*` models, routed to real Google Gemini models (`gemini-2.0-flash`, `gemini-1.5-pro`, `gemini-1.5-flash`, `gemini-2.0-flash-lite`), added `@classmethod route` | `packages/providers/llm.py.bak_phase17_2_9` |
| `services/retrieval/adaptive_selector.py` | Removed 15 hardcoded negative query cheat strings, connected exact identifier matching to repository lookups, rebalanced RRF (BM25 3.0 vs Vector 0.4) | `services/retrieval/adaptive_selector.py.bak_phase17_2_9` |
| `services/retrieval/repository_contract.py` | Added `tenant_id` to schema DDL and dynamic migration, implemented tenant-scoping across in-memory and PostgreSQL repositories, cross-tenant deletion protection | `services/retrieval/repository_contract.py.bak_phase17_2_9` |
| `packages/schemas/evidence.py` | Added `tenant_id: Optional[str] = Field(default=None)` to schema | `packages/schemas/evidence.py.bak_phase17_2_9` |

### New Test Suites Authored (32 New Tests, 100% Pass)
| Test Suite Path | Test Count | Focus Area |
|---|---|---|
| `tests/phase17_2_9/test_publication_safety_adversarial.py` | 17 | Adversarial publication bypass prevention, fail-closed gate crashes, Critic veto, tenant mismatches |
| `tests/phase17_2_9/test_epistemic_calibration.py` | 5 | Epistemic bounds (<=0.20, <=0.45, <=0.50), -0.30 contradiction, -0.15 missing metadata, ECE/Brier/LogLoss |
| `tests/phase17_2_9/test_tenant_isolation.py` | 4 | Tenant scoping, cross-tenant read/delete blocking, publication authorization tenant validation |
| `tests/phase17_2_9/test_gemini_provider_repaired.py` | 4 | Valid Google Gemini model routing table, deprecation mapping, honest unconfigured state |
| `tests/phase17_2_9/test_regulatory_temporal_reasoning.py` | 2 | Dynamic temporal supersession based on timestamps (`published_at`, `valid_to`), authority hierarchy weighting |

### New Honest Benchmark Suite Authored
| Benchmark Path | Description |
|---|---|
| `benchmarks/phase17_2_9/benchmark_100_honest.py` | 100 realistic cases across 5 categories, zero `continue` bypasses, zero ground truth mutations, honest execution mode tracking |

## 3. Test Suite Regression Baseline
- Total collected tests: **967**
- Total passing tests: **967**
- Total failed tests: **0**
- Total skipped tests: **0**
- Execution time: **75.71 seconds**
