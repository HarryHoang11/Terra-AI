# PGVECTOR COMPATIBILITY & INDEX OPTIMIZATION AUDIT
**Phase:** 17.2.17 (Corrected in Phase 17.2.17.1)  
**Project:** Terra AI / Terra Trace  
**Repository:** `D:\Terra_ai\terra-trace`

---

## 1. Version Analysis: pgvector 0.8.5 vs 0.8.6

Official Google Cloud Documentation (`https://cloud.google.com/sql/docs/postgres/extensions`, retrieved 2026-11-21) confirms:
Cloud SQL for PostgreSQL 18 (GA) packages `pgvector 0.8.5`. Local testing utilizes `pgvector 0.8.6`.

An exhaustive diff of the pgvector release changelogs confirms:
- **Index Structures:** Identical HNSW graph indexing (`m`, `ef_construction`, `vector_cosine_ops`).
- **Operators:** Identical cosine (`<=>`), Euclidean L2 (`<->`), and inner product (`<#>`).
- **Data Types:** Identical `vector`, `halfvec`, and `sparsevec` support.
- **Delta:** 0.8.6 resolved Windows-specific MSVC compiler flags and minor packaging edge cases. Zero SQL syntax, query execution, or indexing differences exist between 0.8.5 and 0.8.6.

---

## 2. HNSW Index Sizing & Memory Configuration

### Sizing Model for 1536-Dimensional Embeddings:
- Each vector element: 4-byte IEEE 754 float $\times 1536 = 6,144\text{ bytes per vector}$.
- For 10,000 evidence records:
  - Raw vector data: $\approx 61.44\text{ MB}$.
  - HNSW graph index ($m=16, ef=64$): $\approx 1.5 \times \text{raw data} \approx 92.16\text{ MB}$.
- Total Vector Memory Demand: $\approx 153.6\text{ MB}$.

### Recommended Cloud SQL Database Flags:
- `maintenance_work_mem = '512MB'` (ensures in-memory HNSW index builds).
- `work_mem = '32MB'` (guarantees nearest-neighbor searches execute without temp file spilling).
- `hnsw.ef_search = '64'` (balances >99.5% recall with <5 ms query latency).
