# Phase 17.2.11 Production Deployment Checklist

**Audit Target:** Terra AI / Terra Trace  
**Auditor:** Production Reliability Engineer & DevOps Architect  
**Date:** November 21, 2026  
**Status:** **OPERATIONAL READINESS CHECKLIST APPROVED**

---

## 1. Pre-Deployment Verification Checklist

- [x] **Git Baseline Verification:** Protected baseline `363e99b27102d5a142a8241d2dc8033d59778b60` confirmed in direct Git ancestry.
- [x] **Static Compilation:** `python -m compileall packages services tests` completed with 0 errors.
- [x] **Full Pytest Regression Suite:** 991/991 tests passed (100.0%) in 78.14 seconds.
- [x] **Database Schema & Vector Extension:** PostgreSQL 18.6 with pgvector 0.8.6 confirmed.
- [x] **Live Backup & Restore Test:** `tests/test_backup_restore.py` verified end-to-end `pg_dump` and `pg_restore` into isolated database.
- [x] **Multi-Tenant Isolation:** Zero cross-tenant data leakage verified across RAG, publishing, and database layers.
- [x] **Immutable Record Invariant:** Verified records protected by `EvidenceOverwriteError`.

---

## 2. Production Secret & Environment Provisioning

Before spinning up containerized worker pods, provision the following secrets via Kubernetes Secret / Cloud Secret Manager:

| Variable Name | Required | Description | Target Value / Format |
| :--- | :--- | :--- | :--- |
| `DATABASE_URL` | YES | PostgreSQL connection string | `postgresql://user:pass@host:5432/dbname` |
| `GEMINI_API_KEY` | YES | Google Cloud Gemini API Key | `AIzaSy...` (39 chars) |
| `ENCRYPTION_SECRET_KEY` | YES | SHA-256 HMAC pseudonymization key | 64-char hex string |
| `DB_POOL_MIN_SIZE` | YES | Pre-warmed connection pool size | `4` per pod |
| `DB_POOL_MAX_SIZE` | YES | Maximum connection pool size | `20` per pod |
| `DB_POOL_TIMEOUT` | YES | Pool acquisition timeout (seconds) | `10.0` |
| `ALLOW_PRIVATE_IP_INGESTION`| YES | SSRF private IP blocking flag | `false` |
| `AUDIT_LOG_PATH` | YES | Tamper-evident audit ledger path | `/var/log/terra-trace/audit.log` |

---

## 3. Post-Deployment Verification Steps

1. **Verify Readiness Probe:**
   ```bash
   curl -s http://localhost:8000/health/ready | jq .
   # Expected: {"status": "ok", "pg_version": "...", "vector_version": "0.8.6"}
   ```
2. **Execute Single Smoke Test Verification:**
   Submit a test query with a known reference lot number (`LOT-VERIFY-001`) from an authorized test tenant. Verify `can_publish == True`, `verdict == "APPROVED"`, and `audit_event_id` is generated.
3. **Validate HMAC Audit Trail:**
   Inspect `/var/log/terra-trace/audit.log` to confirm the audit event was logged without cleartext PII or credentials.
4. **Verify Circuit Breaker Telemetry:**
   Check application metrics to ensure `gemini_circuit_breaker_state == "CLOSED"`.
