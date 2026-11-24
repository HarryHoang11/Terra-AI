# POSTGRESQL 18 COMPATIBILITY AUDIT
**Phase:** 17.2.17 (Corrected in Phase 17.2.17.1)  
**Project:** Terra AI / Terra Trace  
**Repository:** `D:\Terra_ai\terra-trace`

---

## 1. Local Database Environment vs Target Cloud SQL

| Dimension | Local Staging Environment | Target Google Cloud SQL Instance |
| :--- | :--- | :--- |
| **Engine Version** | PostgreSQL 18.6 (x86_64 MSVC) | PostgreSQL 18 (**Generally Available / GA**) |
| **Vector Extension** | `pgvector 0.8.6` | `pgvector 0.8.5` |
| **Default max_connections** | 100 (Empirically verified) | 100 (Default for custom instances like `db-custom-2-7680`) |
| **Vector Index Types** | HNSW (`vector_cosine_ops`), IVFFlat | HNSW, IVFFlat |
| **Supported Dimensions** | 768, 1536 (Up to 2,000 for vector) | 768, 1536 (Up to 2,000 for vector) |
| **Asynchronous I/O** | Native Windows AIO subsystem | Native Linux AIO subsystem (`io_method=worker`) |
| **Immutability Triggers** | PL/pgSQL `trg_protect_verified_evidence` | PL/pgSQL `trg_protect_verified_evidence` |

*Official Verification Citation:*  
Google Cloud SQL Documentation (`https://cloud.google.com/sql/docs/postgres/db-versions`), retrieved 2026-11-21:
"PostgreSQL version 18 is generally available (GA) for Cloud SQL for PostgreSQL. Supported for production workloads, creating new instances or performing in-place major version upgrades."

---

## 2. In-Database Empirical Verification

The live compatibility verification script was executed against active PostgreSQL 18.6:
1. `CREATE EXTENSION IF NOT EXISTS vector;` -> Status: **PASSED** (`extversion: 0.8.6`).
2. Vector column creation (`emb_768 vector(768), emb_1536 vector(1536)`) -> Status: **PASSED**.
3. Cosine nearest-neighbor query (`vector_embedding <=> %s::vector`) -> Status: **PASSED** (Distance: 0.0 for exact match).
4. PL/pgSQL immutability trigger -> Status: **PASSED** (Direct SQL DELETE and review_status downgrade blocked with exception).
