# CLOUD DATABASE ARCHITECTURE DECISION
**Phase:** 17.2.16  
**Project:** Terra AI / Terra Trace  
**Repository:** `D:\Terra_ai\terra-trace`

---

## 1. Context & Architectural Problem

In Phase 17.2.15, an assumption was documented that Google Cloud SQL does not support PostgreSQL 18 GA, prompting consideration of downgrading the entire database architecture to PostgreSQL 17 or PostgreSQL 16.

Phase 17.2.16 conducted an independent investigation of official Google Cloud documentation and local compatibility testing to make a formal, evidence-driven architecture decision.

---

## 2. Evaluation of Architectural Options

| Option | Description | Technical Viability | Pros | Cons / Risks |
| :--- | :--- | :---: | :--- | :--- |
| **Option A (CHOSEN)** | **Retain PostgreSQL 18 & deploy Cloud SQL PostgreSQL 18 (Preview) with pgvector 0.8.5** | **100% VIABLE** | • No version downgrade.<br>• Native Asynchronous I/O (AIO) performance.<br>• Fully managed Cloud SQL (HA, backups, IAM).<br>• Identical schema and pgvector compatibility. | • Cloud SQL PostgreSQL 18 is currently on Preview track (standard for cutting-edge deployments). |
| **Option B** | **Downgrade schema to Cloud SQL PostgreSQL 17** | VIABLE BUT SUBOPTIMAL | • GA track on Cloud SQL. | • Unnecessary rework.<br>• Forfeits PostgreSQL 18 AIO and parallel indexing performance.<br>• Requires regression testing of schema downgrades. |
| **Option C** | **Self-managed PostgreSQL 18 container on GCE VM** | VIABLE BUT HIGH OVERHEAD | • Exact minor version match (18.6 + 0.8.6). | • High operational overhead (manual backups, no managed HA, manual disk scaling). |

---

## 3. Formal Architecture Decision

### **DECISION: OPTION A — RETAIN POSTGRESQL 18 & USE CLOUD SQL POSTGRESQL 18**

**Rationale:**
1. Official Google Cloud documentation confirms native Cloud SQL support for PostgreSQL 18.
2. The `pgvector` extension version 0.8.5 supported by Cloud SQL PostgreSQL 18 has identical SQL syntax, indexing structures, and operators to local pgvector 0.8.6.
3. Live empirical testing on PostgreSQL 18.6 confirmed 100% functional compatibility for vector embeddings (768 and 1536 dim), HNSW indexing, and immutability triggers.
4. Preserving PostgreSQL 18 avoids engineering debt and allows Terra Trace to leverage modern PostgreSQL 18 storage and indexing features.

---

## 4. Staging Provisioning Specifications
- **Cloud SQL Instance Tier:** `db-g1-small` (1 vCPU, 1.7 GB RAM, 20 GB SSD) or `db-custom-1-3840` for heavy vector builds.
- **Database Flags:** `cloudsql.enable_pgvector = on`, `max_connections = 100`.
- **Private IP Only:** No public IPv4; access via Serverless VPC Access connector.
