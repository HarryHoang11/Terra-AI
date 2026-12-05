# TERRA AI — PHASE 3: POSTGRESQL & PGVECTOR INTEGRATION REPORT

**Execution Timestamp:** 2026-10-20T22:06:00+07:00  
**Auditor Roles:** Senior PostgreSQL/pgvector Integration Engineer & SRE  
**Target Repository:** `D:\Terra_ai\terra-trace`  
**Components Evaluated:** `services/retrieval/repository_contract.py`, `tests/test_repository_contract.py`  

---

## 1. Environment & Infrastructure Discovery

During Phase 3 runtime inspection, an investigation of PostgreSQL services and listening sockets was conducted:

```powershell
Get-Service postgresql-x64-18 | Select-Object Name, Status, StartType
Get-Process -Name *postgres* | ForEach-Object { Get-NetTCPConnection -OwningProcess $_.Id -ErrorAction SilentlyContinue }
& "C:\Program Files\PostgreSQL\18\bin\pg_isready.exe" -h localhost -p 2402
```

### Key Findings
1. **Service Status:** Service `postgresql-x64-18` is installed and `Running` (PostgreSQL 18.x x64).
2. **Port Configuration Discovery:**
   - Previous Phase 2 reports assumed standard port `5432` and reported TCP connection failure.
   - **Actual Configuration:** The local PostgreSQL service is bound to port **`2402`**, not `5432`.
   - `pg_isready.exe -h localhost -p 2402` returns: **`localhost:2402 - accepting connections`**.
3. **Authentication & Driver Blockers:**
   - Interactive password authentication is required for user `postgres`. No test credentials or `.env` configuration exist in the repository.
   - **Missing Python Drivers:** `pip list` confirmed that neither `psycopg`, `psycopg2`, `asyncpg`, nor `sqlalchemy` are installed in the active Python 3.14 environment.
   - **Docker:** Docker engine is not installed on the Windows host.

### Integration Status: **BLOCKED (for Live Database Execution)**
In accordance with Phase 5 guidelines, live database tests are marked as **`BLOCKED`** due to:
- Missing Python database drivers (`psycopg2` / `asyncpg`).
- Unprovisioned test database credentials for port 2402.

---

## 2. Schema DDL & Vector Dimension Contract

The formal PostgreSQL relational and pgvector schema is specified in [`services/retrieval/repository_contract.py`](file:///D:/Terra_ai/terra-trace/services/retrieval/repository_contract.py):

```sql
CREATE TABLE IF NOT EXISTS evidence_records (
    evidence_id VARCHAR(128) PRIMARY KEY,
    source_id VARCHAR(128) NOT NULL,
    source_url TEXT,
    publisher VARCHAR(256) NOT NULL,
    entity_type VARCHAR(64) NOT NULL,
    entity_id VARCHAR(128),
    published_at TIMESTAMPTZ,
    fetched_at TIMESTAMPTZ NOT NULL,
    valid_from TIMESTAMPTZ,
    valid_to TIMESTAMPTZ,
    lot_or_barcode VARCHAR(128),
    geo_point JSONB,
    raw_artifact_hash VARCHAR(64) NOT NULL,
    extracted_fields JSONB DEFAULT '{}'::jsonb,
    confidence_components JSONB DEFAULT '{}'::jsonb,
    review_status VARCHAR(32) NOT NULL,
    vector_embedding vector(1536),
    created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_evidence_entity ON evidence_records(entity_type, entity_id);
CREATE INDEX IF NOT EXISTS idx_evidence_lot_barcode ON evidence_records(lot_or_barcode);
CREATE INDEX IF NOT EXISTS idx_evidence_review_status ON evidence_records(review_status);
```

### Vector Embedding Invariants
- **Dimension:** Fixed at `1536` dimensions (conforming to standard dense retrieval models such as OpenAI `text-embedding-3-small` / Gemini Gecko).
- **Metric:** Cosine similarity ($<=>$ operator) with IVFFlat / HNSW index.
- **Safety Boundary:** Vector similarity search returns *candidate evidence*; similarity score alone **never** constitutes verification or safety certification without passing the deterministic `PolicyGateEngine`.

---

## 3. Contract & In-Memory Repository Verification

Tested in [`tests/test_repository_contract.py`](file:///D:/Terra_ai/terra-trace/tests/test_repository_contract.py):
1. **Schema DDL Contract Parity:** Validated that all fields in `EvidenceRecord` map 1:1 to SQL column types.
2. **Persistence & Retrieval:** In-memory store verifies primary key lookups and batch ID fetches.
3. **Fail-Closed Disconnect Handling:** Toggling `is_connected=False` raises `DatabaseConnectionError`, verifying that disconnection is never misinterpreted as empty evidence.

---

## 4. Manual Reproduction & Unblocking Runbook

To enable live PostgreSQL/pgvector integration testing:

```powershell
# Step 1: Install Python database driver and pgvector client
python -m pip install psycopg[binary] pgvector

# Step 2: Create isolated test database on port 2402
& "C:\Program Files\PostgreSQL\18\bin\psql.exe" -h localhost -p 2402 -U postgres -c "CREATE DATABASE terra_test;"
& "C:\Program Files\PostgreSQL\18\bin\psql.exe" -h localhost -p 2402 -U postgres -d terra_test -c "CREATE EXTENSION IF NOT EXISTS vector;"

# Step 3: Run schema migration
& "C:\Program Files\PostgreSQL\18\bin\psql.exe" -h localhost -p 2402 -U postgres -d terra_test -f "services/retrieval/schema.sql"

# Step 4: Execute live integration tests
$env:TERRA_TEST_DB_URL = "postgresql://postgres:YOUR_PASSWORD@localhost:2402/terra_test"
python -m pytest tests/test_postgres_live.py -v
```

---
**PostgreSQL / pgvector Integration Status:** **CONTRACT VERIFIED / LIVE SERVICE BLOCKED (Credentials & Drivers Missing).**

