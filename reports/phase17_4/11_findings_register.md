# PHASE 17.4 — 11. INDEPENDENT FINDINGS REGISTER

**Project:** Terra AI / Terra Trace  
**Auditor:** Principal Software Auditor & Security Engineer  
**Date:** 2026-11-23  
**Status:** ALL CONFIRMED FINDINGS RESOLVED / DOCUMENTED

---

## 1. Structured Findings Log

### FINDING-17-4-01: Audit Persistence Exception Swallowing (Fail-Open on Audit Loss)
- **Severity:** HIGH
- **Affected File:** `apps/staging_app.py`, Line 242
- **Reproduction:** Mock `audit_logger.record_event` raising `AuditPersistenceError`. Original code caught the exception, logged a warning, and returned `HTTP 200` with the approved verification verdict.
- **Impact:** Critical regulatory violation under US FDA 21 CFR Part 11 and EU GMP Annex 11. Allows pharmaceutical product verification verdicts to be issued without a permanent, tamper-evident audit ledger record.
- **Root Cause:** Permissive `try/except Exception` in HTTP request handler prioritizing service availability over regulatory data integrity.
- **Remediation:** Refactored `apps/staging_app.py` to **fail closed**: On audit persistence failure, the endpoint immediately aborts and returns `HTTP 503 Service Unavailable` with `Audit Persistence Failure`, withholding all candidate release answers.
- **Retest Result:** **VERIFIED** via `test_adv_16_audit_persistence_failure_fails_closed`.

---

### FINDING-17-4-02: Unhandled ValueError on Non-Integer Content-Length Header
- **Severity:** MEDIUM
- **Affected File:** `apps/staging_app.py`, Line 128
- **Reproduction:** Client sends request with header `Content-Length: not_a_number`. Original code invoked `int(content_length)` without exception handling, triggering an unhandled 500 error.
- **Impact:** Denial-of-service / unhandled server crash on malformed client headers.
- **Root Cause:** Missing type conversion validation in `SecurityMiddleware`.
- **Remediation:** Added try/except block around `int(content_length)`, returning `HTTP 400 Bad Request` with structured error detail.
- **Retest Result:** **VERIFIED** via `test_adv_07_oversized_requests`.

---

### FINDING-17-4-03: Readiness Probe Bypassed Connection Pool
- **Severity:** MEDIUM
- **Affected File:** `apps/staging_app.py`, Line 175
- **Reproduction:** `/health/ready` probe invoked `psycopg.connect(...)` directly on each health check rather than testing checkout from the pre-warmed connection pool.
- **Impact:** Health check was misleading; could report `200 READY` even if the connection pool was exhausted, frozen, or deadlocked. Created unnecessary unpooled connection churn on database.
- **Root Cause:** Health probe implemented as standalone direct query instead of instrumented pool check.
- **Remediation:** Refactored `/health/ready` to check out a pooled connection via `audit_backend._get_connection(timeout=3.0)` and inspect `audit_backend.get_pool_status()`.
- **Retest Result:** **VERIFIED** via `test_adv_11_database_unavailable_health_probe`.

---

### FINDING-17-4-04: Multi-Worker Process Multiplies Allocated Database Connections
- **Severity:** LOW (Capacity Planning)
- **Affected File:** `Dockerfile`, Line 68
- **Reproduction:** `CMD` specifies `uvicorn ... --workers 2`. Each worker process initializes an independent connection pool (`DB_POOL_MAX=10`).
- **Impact:** Each container instance holds up to 20 connections instead of 10. Across 10 max containers, peak connections reach 200.
- **Remediation:** Verified against Cloud SQL `db-custom-2-7680` default connection limit (500 connections). Peak 200 connections utilizes 40.0% of capacity, preserving 60.0% safe headroom for administration and monitoring.
- **Retest Result:** **VERIFIED** via mathematical capacity budget.

---

### FINDING-17-4-05: Cloud Run Always-On CPU Allocation Increases Monthly Compute Cost
- **Severity:** INFORMATIONAL (FinOps)
- **Affected File:** `deploy/staging_service.yaml`, Line 21
- **Impact:** Setting `cpu-throttling: false` with `minScale: 1` bills 2 vCPU and 2 GiB constantly (~$186.62/month compute).
- **Remediation:** Documented as an explicit architectural decision in FinOps reassessment.
- **Status:** Documented for owner decision.
