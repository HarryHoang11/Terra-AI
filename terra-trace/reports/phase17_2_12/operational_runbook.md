# Phase 17.2.12 Staging & Production Operational Runbook

**Audit Target:** Terra AI / Terra Trace  
**Auditor:** Production Reliability Engineer & DevOps Architect  
**Date:** November 21, 2026  
**Status:** **OPERATIONAL PROCEDURES FORMALIZED**

---

## 1. Staging Deployment Procedure

### 1.1 Pre-Flight Checks
1. Verify Git commit: `git rev-parse HEAD` must match audited commit.
2. Confirm Python bytecode compilation: `python -m compileall packages services tests`.
3. Execute regression suite: `pytest -q` (all 991 tests must pass).

### 1.2 Environment & Secrets Injection
Set environment variables via container configuration (Kubernetes ConfigMap / Secrets):
```bash
DATABASE_URL=postgresql://staging_user:PASSWORD@staging-db.internal:5432/terra_trace_staging
DB_POOL_MIN_SIZE=8
DB_POOL_MAX_SIZE=20
DB_POOL_TIMEOUT=10.0
GEMINI_API_KEY=AIzaSy...STAGING_KEY
ENCRYPTION_SECRET_KEY=32_BYTE_HEX_KEY
AUDIT_LOG_PATH=/var/log/terra-trace/staging_audit.log
ALLOW_PRIVATE_IP_INGESTION=false
```

### 1.3 Startup Lifecycle & Connection Pre-Warming
To prevent cold-pool latency spikes during traffic bursts:
```python
# During application startup lifecycle
from services.retrieval.repository_contract import PostgresConnectionPoolManager
pool = PostgresConnectionPoolManager.get_pool(db_url, min_size=8, max_size=20)
pool.wait(timeout=5.0)  # Pre-warms all 8 baseline sockets
```

---

## 2. Maintenance Runbooks

### 2.1 pgvector HNSW Indexing Runbook
When evidence table exceeds 100,000 records:
```sql
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_evidence_records_vector_hnsw 
ON evidence_records 
USING hnsw (vector_embedding vector_cosine_ops) 
WITH (m = 16, ef_construction = 64);
```

### 2.2 Backup & Disaster Recovery Runbook
- **Scheduled Backup (Daily at 02:00 UTC):**
  ```bash
  python scripts/backup_db.py --database terra_trace_staging --output-dir /var/backups/terra_trace
  ```
- **Restore into Staging Cluster:**
  ```bash
  python scripts/restore_db.py --archive /var/backups/terra_trace/latest.dump --target-db terra_trace_staging
  ```

---

## 3. Incident Management & Alert Thresholds

| Metric | Warning Threshold | Critical Threshold | Automated Action |
| :--- | :--- | :--- | :--- |
| **API Latency (P95)** | > 25 ms | > 100 ms | Scale pod replicas via HPA |
| **Connection Pool Usage** | > 80% (16/20 conns) | > 95% (19/20 conns) | Queue incoming requests; alert SRE |
| **Circuit Breaker State**| N/A | `OPEN` | Fallback model activated; trigger PagerDuty alert |
| **Cross-Tenant Probes** | > 1 per minute | > 5 per minute | Invalidate tenant session; block client IP |
