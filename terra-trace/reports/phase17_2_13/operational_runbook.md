# Phase 17.2.13 — Operational Runbook
## Staging & Production Deployment, Maintenance, and Troubleshooting

**Target Service:** Terra Trace Core Engine & API  
**Runtime:** Python 3.14 + PostgreSQL 18.6 + pgvector 0.8.6  

---

### 1. Environment Configuration Checklist

The following environment variables must be configured in production/staging environments:

```env
# Database Configuration
DATABASE_URL=postgresql://terra_user:StrongPassword@localhost:2402/terra_ai
DB_POOL_MIN_SIZE=8
DB_POOL_MAX_SIZE=16
DB_POOL_TIMEOUT=10.0

# LLM & Embedding Credentials
GEMINI_API_KEY=AIzaSy...ProductionKeyHere
GEMINI_FLASH_MODEL=gemini-2.5-flash
GEMINI_PRO_MODEL=gemini-2.5-pro

# Security & Audit
AUDIT_HMAC_SALT=a8f9c2d1e4b7...HexSalt
POLICY_ENFORCEMENT_MODE=STRICT
ALLOW_OFFLINE_FALLBACK=false
```

---

### 2. Pre-Deployment Verification Runbook

Before enabling production ingress traffic:

1. **Bytecode Compilation Check:**
   ```powershell
   & "C:\Users\Admin\AppData\Local\Python\pythoncore-3.14-64\python.exe" -m compileall terra-trace
   ```
2. **Run Full Regression Suite:**
   ```powershell
   & "C:\Users\Admin\AppData\Local\Python\pythoncore-3.14-64\python.exe" -m pytest terra-trace/tests -v
   ```
   *Requirement: 991/991 tests must pass.*
3. **Verify Pre-Warmed Connection Pool:**
   ```powershell
   curl http://localhost:8000/health/ready
   ```
   *Requirement: Returns HTTP 200 with database status `READY`.*

---

### 3. Database Maintenance & HNSW Reindexing

1. **Routine Vacuum & Statistics Update:**
   ```sql
   VACUUM ANALYZE evidence_records;
   ```
2. **Reindexing HNSW Vector Embeddings:**
   After large batch ingestions (>50,000 evidence items), rebuild the vector index to prevent index fragmentation:
   ```sql
   REINDEX INDEX CONCURRENTLY idx_evidence_embedding_hnsw;
   ```

---

### 4. Safe Staging Test Execution Runbook

To prevent test cleanup failures caused by the immutable evidence trigger `trg_protect_verified_evidence`:

1. **Always use isolated tenant prefixes for automated runs:**
   ```python
   test_tenant_id = f"test_run_{uuid.uuid4().hex[:8]}"
   ```
2. **For transient unit tests, wrap operations in transactions:**
   ```python
   with conn.transaction():
       # Insert records, run assertions
       # Automatic rollback on block exit; trigger will not complain
   ```
3. **Never execute raw `DELETE FROM evidence_records` without a `review_status = 'raw'` predicate.**
