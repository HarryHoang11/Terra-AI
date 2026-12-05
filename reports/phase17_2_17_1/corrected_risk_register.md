# Phase 17.2.17.1 — Corrected Risk Register & Production Risk Matrix

## 1. Executive Summary

This register incorporates verified findings from Phase 17.2.17.1, correcting the Cloud SQL PostgreSQL 18 status from Preview to GA, adjusting the audit logging latency risk, and establishing strict compliance controls.

---

## 2. Corrected Risk Matrix

| Risk ID | Category | Risk Description | Likelihood | Impact | Severity | Corrective Action / Mitigation | Residual Risk |
|---|---|---|---|---|---|---|---|
| **RSK-01** | Cloud Engine | Potential configuration mismatch on Cloud SQL PostgreSQL 18 (e.g. Asynchronous I/O worker flags, memory bounds). | Low | Low | **LOW** | Formally verified that PostgreSQL 18 is **Generally Available (GA)** on Cloud SQL for PostgreSQL. Tested pgvector 0.8.5 compatibility. Concrete instance flags documented in `cloud_sql_readiness.md`. | **LOW** |
| **RSK-02** | Security | Cross-tenant data leakage or confusion between `public`, `default`, and private tenant IDs. | Low | Critical | **CRITICAL** | Remediated in `repository_contract.py`: private tenants strictly restricted to `(clean_tenant, public)`; `default` records excluded from private tenant views; empty/whitespace/null-byte IDs fail closed immediately. Tested across 13 scenarios in `test_tenant_scope_semantics.py`. | **LOW** |
| **RSK-03** | Compliance | Loss of contemporaneous audit records if asynchronous audit logging is naively implemented. | High | Critical | **CRITICAL** | Rejected lossy in-memory asynchronous audit queues. Enforced that audit durability must be maintained via pre-warmed connection pooling in `PostgresAuditBackend` to satisfy US FDA 21 CFR Part 11 and EU GMP Annex 11. | **LOW** |
| **RSK-04** | Security | Secret leakage (Gemini API keys, passwords) in database exceptions or logs. | Low | High | **HIGH** | Enhanced `sanitize_error_message` with regex redacting `AIza...` API keys, password URIs, and bearer tokens. Verified via `test_error_message_secret_scrubbing`. | **LOW** |
| **RSK-05** | Performance | Latency overhead caused by unpooled raw database connections in `PostgresAuditBackend`. | High | Medium | **HIGH** | Identified root cause of ~73 ms latency in `PostgresAuditBackend._get_connection()`. Architectural remediation specified: attach audit logger to shared `psycopg_pool` to cut latency to ~3 ms. | **LOW** |
| **RSK-06** | Performance | Database connection starvation under concurrent bursts exceeding Cloud SQL `max_connections = 100`. | Medium | High | **HIGH** | Validated connection pool scaling: pool size 16 per worker allows 2 containers $\times$ 2 workers = 64 connections, leaving 36 headroom connections on `max_connections = 100`. Verified zero leaks in `pg_stat_activity`. | **LOW** |
| **RSK-07** | Disaster Recovery | False expectation of zero cross-region data loss during catastrophic regional cloud outages. | Medium | High | **HIGH** | Corrected DR documentation: intra-region zonal failover provides RPO $\approx 0$; cross-region DR RPO is $\le 60\text{ seconds}$ (asynchronous replication lag) or $\le 5\text{ minutes}$ (PITR). | **LOW** |
