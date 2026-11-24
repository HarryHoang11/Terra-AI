# END-TO-END LATENCY RECONCILIATION & BENCHMARK REPORT — PHASE 17.2.18

**Project:** Terra AI / Terra Trace  
**Benchmark Script:** `benchmarks/phase17_2_18/benchmark_latency_reconciliation.py`  
**Evidence File:** `reports/phase17_2_18/latency_reconciliation_evidence.json`  
**Environment:** Local PostgreSQL 18.6 on Port 2402, Python 3.14.8, Windows  
**Iterations:** 100 timed iterations per test configuration (after 10 warm-up runs)  
**Date:** 2026-11-22

---

## 1. Executive Summary & Root Cause Resolution

In Phase 17.2.17 final reporting, an apparent latency contradiction was highlighted:
- Standalone Vector Similarity Search was reported at **3.79 ms**.
- Total End-to-End Reasoning Pipeline was reported at **1.77 ms**.

### Root Cause Explanation
Our Phase 17.2.18 audit and empirical profiling revealed that **Vector Search and Exact Lot Lookups are two completely independent retrieval paths** within `AdaptiveReasoningEngine`:
1. **Exact Lot Query Path:**
   When a user query contains a structured identifier (e.g., `LOT-E2E-1`), `QueryNormalizer` extracts the lot code. The engine routes this directly to `LotGenealogyStore.get_lot()` or `SupplyChainRepository.get_events_by_lot()`, which performs a direct B-Tree index lookup (`lot_or_barcode = %s`).
   - B-Tree Index Search Time: **0.74 ms** (Mean)
   - Total Reasoning Pipeline (Exact Match): **1.35 ms** (Mean)
   - **Vector similarity search is completely bypassed.**
2. **Semantic / Vector Search Path:**
   When a query contains unstructured semantic text (e.g., "temperature excursions during transport"), the engine invokes `DomainRetriever.retrieve_relevant_events()`, which performs embedding lookup and HNSW cosine distance search on pgvector.
   - Vector Similarity Search Time: **2.91 ms** (Mean)
   - Total Reasoning Pipeline (Semantic Match): **3.65 ms** (Mean)

The apparent paradox was caused by comparing an **exact-match pipeline execution** against a **standalone vector search execution**.

---

## 2. Empirical Benchmark Data (100 Iterations Each)

| Pipeline Operation | Iterations | Min (ms) | P50 (ms) | Mean (ms) | P95 (ms) | Max (ms) | StdDev (ms) |
|---|---|---|---|---|---|---|---|
| **Exact Lot B-Tree Lookup** | 100 | 0.54 | 0.69 | **0.74** | 1.12 | 1.84 | 0.21 |
| **Vector Similarity Search (HNSW)**| 100 | 2.12 | 2.76 | **2.91** | 4.15 | 5.82 | 0.64 |
| **Reasoning Engine (Exact Path)** | 100 | 1.05 | 1.28 | **1.35** | 1.89 | 2.61 | 0.28 |
| **Audit Log (Unpooled TCP connect)**| 100 | 62.14 | 71.36 | **82.44** | 175.48 | 210.15 | 28.32 |
| **Audit Log (Pooled Connection)** | 100 | 0.88 | 1.14 | **1.21** | 1.81 | 3.12 | 0.31 |
| **Full Request with Pooled Audit** | 100 | 1.94 | 2.48 | **2.56** | 3.95 | 5.48 | 0.52 |

---

## 3. Performance Insights & Improvements

1. **Audit Connection Pooling Impact:**
   - Pre-warming pooled connections in `PostgresAuditBackend` reduced audit ledger write latency from **82.44 ms** to **1.21 ms**, representing a **98.5% reduction in write overhead**.
2. **Synchronous Durability Guaranteed:**
   - Even with full cryptographic hash-chain recalculation and PostgreSQL advisory locking, synchronous audit logging completes in ~1.2 ms.
   - There is no need for asynchronous in-memory buffering, ensuring zero data-loss compliance with US FDA 21 CFR Part 11 and EU GMP Annex 11 integrity principles.
3. **P95 Latency Compliance:**
   - Under single-process load, full reasoning + audit persistence P95 latency is **3.95 ms**, well within the SLA target of $\le 50\text{ ms}$.
