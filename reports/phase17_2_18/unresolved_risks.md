# UNRESOLVED RISKS & MITIGATION ROADMAP — PHASE 17.2.18

**Project:** Terra AI / Terra Trace  
**Auditor:** Principal Risk & Reliability Auditor  
**Date:** 2026-11-22

---

## 1. Risk Register

| Risk ID | Severity | Category | Risk Description | Current Mitigation | Target Resolution Phase |
|---|---|---|---|---|---|
| **RISK-18-01** | Low | Environment | Live Gemini API verification blocked by absence of configured production key in CI test runner | Full test suite utilizes mocked/stubbed responses with circuit breaker, timeout, and schema validation. Verified interface compatibility. | Cloud Staging Activation (with explicit key injection) |
| **RISK-18-02** | Medium | Infrastructure | Managed Cloud SQL Regional HA failover speed (60–120s) relies on Google Cloud control plane | Application-level connection pool handles connection drop, backoff, and retry cleanly without crashing container processes. | Live Cloud Staging Chaos Drill |
| **RISK-18-03** | Low | Compliance | US FDA 21 CFR Part 11 and EU GMP Annex 11 validation requires formal computerized system validation (CSV) package | Codebase implements tamper-evident cryptographic hash chaining, append-only triggers, and zero-PII logging. Phrasing strictly adheres to approved compliance text. | Pre-Commercial GxP CSV Audit |
| **RISK-18-04** | Low | Scaling | Vector search query latency scales with table volume if HNSW index parameters are unoptimized | HNSW index with `m=16`, `ef_construction=64` configured. Pre-filtering by `tenant_id` bounds candidate space. | Scale Testing at 1,000,000 lot records |

---

## 2. Risk Mitigation Roadmap

1. **Phase 17.3 (Cloud Staging Deployment):**
   - Deploy container to Google Cloud Run.
   - Configure Cloud SQL PG18 instance with `pgvector`.
   - Inject secret credentials via Secret Manager.
   - Execute live synthetic health and Gemini API verification calls.
2. **Phase 17.4 (Pre-Production GxP CSV):**
   - Produce formal System Requirement Specifications (SRS) and Installation Qualification (IQ) documentation for regulatory submission.
