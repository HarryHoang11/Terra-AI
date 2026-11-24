# PHASE 17.3 — 13. UNRESOLVED RISKS & MITIGATION ROADMAP

**Project:** Terra AI / Terra Trace  
**Auditor:** Principal Risk Auditor & Release Manager  
**Date:** 2026-11-23  
**Status:** ACTIVE RISK REGISTER

---

## 1. Active Risk Register

| Risk ID | Severity | Category | Risk Description | Current Mitigation | Target Resolution Milestone |
|---|---|---|---|---|---|
| **RISK-17-3-01** | High | Authorization | Cloud staging deployment blocked due to missing written owner billing authorization | Complete non-destructive staging preparation; all manifests and tests ready; marked `BLOCKED_PENDING_APPROVAL`. | Owner Authorization Sign-off |
| **RISK-17-3-02** | Medium | Environment | `gcloud` CLI not installed in execution environment | Local testing performed via Starlette ASGI test harness; deployment commands packaged in runbook. | Staging Environment Setup |
| **RISK-17-3-03** | Medium | Integration | Live Gemini API verification operates in hermetic fallback mode without active API key | Mocked LLM responses, circuit breaker, and epistemic calibration fully verified. | Secret Manager Injection in Staging |
| **RISK-17-3-04** | Low | Performance | Cold start latency on Cloud Run if min instances scaled to 0 | Manifest sets `autoscaling.knative.dev/minScale: 1` to guarantee warm standby container. | Staging Deployment Validation |
| **RISK-17-3-05** | Low | Compliance | US FDA 21 CFR Part 11 and EU GMP Annex 11 formal computerized system validation package | Implemented tamper-evident cryptographic hash chaining, append-only triggers, and zero-PII logging. | Pre-Commercial CSV Audit |

---

## 2. Risk Mitigation Roadmap

1. **Stage 1 (Immediate):** Present Staging Deployment Plan and budget estimate ($212.16/mo) to owner for sign-off.
2. **Stage 2 (Upon Sign-off):** Provision Cloud SQL PostgreSQL 18 instance with `pgvector` and Cloud Run service in `asia-southeast1`.
3. **Stage 3 (Validation):** Run live staging smoke tests and security validation against deployed cloud endpoints.
