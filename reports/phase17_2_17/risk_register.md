# Phase 17.2.17 — Production Risk Register & Mitigation Matrix

## 1. Executive Summary

This risk register tracks all identified technical, operational, security, and cloud dependency risks for Terra Trace, along with their assigned severity, likelihood, impact, and mitigation controls.

---

## 2. Risk Matrix

| Risk ID | Category | Risk Description | Likelihood | Impact | Inherent Severity | Mitigation / Control Implemented | Residual Risk |
|---|---|---|---|---|---|---|---|
| **RSK-01** | Cloud Compatibility | Cloud SQL PostgreSQL 18 has achieved **General Availability (GA)**, supporting Asynchronous I/O and pgvector 0.8.5. Potential configuration mismatch if AIO flags or memory parameters are improperly set. | Low | Low | **LOW** | Verified against official Google Cloud SQL documentation (2026-11-21); pgvector 0.8.5 compatibility verified; standard AIO and memory flags documented in cloud_sql_readiness.md. | **LOW** |
| **RSK-02** | Security | Cross-tenant data leakage if query methods fail to enforce tenant constraints on null or empty tenant parameters. | Low | Critical | **CRITICAL** | Fixed in Phase 17.2.17 (`SEC-17.2.17-02`): queries without tenant default strictly to public/default; empty strings fail closed immediately. Tested with 15 independent test cases. | **LOW** |
| **RSK-03** | Security | Credential leakage in error messages and exception tracebacks (e.g., Google API keys or database passwords). | Low | High | **HIGH** | Fixed in Phase 17.2.17 (`SEC-17.2.17-01`): `sanitize_error_message` enhanced with regex redacting `AIza...` API keys, password URIs, and bearer tokens. | **LOW** |
| **RSK-04** | Performance | Python GIL contention under concurrent multi-client requests causing tail latency inflation in a single ASGI process. | Medium | Medium | **MEDIUM** | Validated `anyio.to_thread.run_sync` offloading; documented requirement for multi-worker Uvicorn (`--workers 2`) and horizontal Cloud Run autoscaling. | **LOW** |
| **RSK-05** | Performance | Database connection pool exhaustion under sudden traffic bursts exceeding Cloud SQL `max_connections = 100`. | Medium | High | **HIGH** | Connection pool sizing benchmark proved that `pool_max_size=16` per worker allows 2 containers $\times$ 2 workers = 64 connections, leaving 36 headroom connections. | **LOW** |
| **RSK-06** | Reliability | Gemini API rate limits (`RESOURCE_EXHAUSTED` / HTTP 429) or cloud network partitions. | Medium | Medium | **MEDIUM** | Built-in circuit breaker with automatic fallback to `HermeticOfflineProvider` ensures continuous verification even when external cloud is unreachable. | **LOW** |
| **RSK-07** | Compliance | Inaccurate compliance representations regarding regulatory certifications. | Low | Critical | **CRITICAL** | Enforced strict standard phrasing across all documentation: *"Supports selected data-integrity controls relevant to US FDA 21 CFR Part 11 and EU GMP Annex 11."* Never claims FDA approval/certification. | **LOW** |
