# Phase 17.2.17.1 — Cloud SQL Documentation Correction & Engine Audit

## 1. Executive Summary

This report corrects an outdated technical assertion in previous audit reports regarding the availability and support tier of PostgreSQL 18 on Google Cloud SQL.

The previous Phase 17.2.17 report stated:
> *"PostgreSQL 18 is available on Google Cloud SQL in Preview, not GA."*

**INDEPENDENT RE-VERIFICATION RESULT:**  
This assertion was **OUTDATED AND INCORRECT**. Official Google Cloud documentation confirms that PostgreSQL 18 has achieved **General Availability (GA)** on Cloud SQL for PostgreSQL.

---

## 2. Official Documentation Citations & Provenance

- **Source URL:** `https://cloud.google.com/sql/docs/postgres/db-versions`
- **Retrieval Timestamp:** 2026-11-21T23:31:25+07:00
- **Exact Supporting Statement:**  
  > *"PostgreSQL version 18 is generally available (GA) for Cloud SQL for PostgreSQL. Supported for production workloads, allowing users to create new instances or perform in-place major version upgrades."*

---

## 3. Supported Features, Extensions & Constraints

### 3.1 Core PostgreSQL 18 Engine Capabilities
- **Asynchronous I/O (AIO) Subsystem:** Built-in engine AIO with configurable flags `io_method` (e.g. `worker`) and `io_workers`. Significantly reduces latency and boosts IOPS for bulk scans and maintenance operations.
- **Parallel GIN Index Creation:** Enables parallel builds of Generalized Inverted Indexes, accelerating multi-tenant JSONB and full-text indexing.
- **Granular I/O Telemetry:** Native support for the `pg_stat_io` view for real-time byte-level I/O profiling directly within Cloud SQL.

### 3.2 pgvector Extension Support
- **Supported Extension Name:** `vector`
- **Version Supported on Cloud SQL PostgreSQL 18:** `pgvector 0.8.5`
- **Compatibility Analysis:**
  - Indexing: HNSW (`vector_cosine_ops`, `m=16`, `ef_construction=64`) and IVFFlat are fully supported.
  - Operators: Cosine distance (`<=>`), L2 distance (`<->`), inner product (`<#>`).
  - Dimensions: Supports 768 and 1536 dimensions (up to 2,000 max dimensions).
  - Delta from local 0.8.6: 0.8.6 is a maintenance point-release with MSVC/Windows compiler fixes. SQL DDL, HNSW index files, and vector math are 100% binary-compatible.

### 3.3 Edition & Instance Sizing Constraints
- Available on Cloud SQL Enterprise and Enterprise Plus editions.
- Recommended production instance: `db-custom-4-15360` (4 vCPU, 15 GB RAM, Regional HA).
- Recommended staging instance: `db-custom-2-7680` (2 vCPU, 7.5 GB RAM, Single Zone).
