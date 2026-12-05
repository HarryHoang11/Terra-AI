# PHASE 17.4 — 13. UNRESOLVED RISKS & MITIGATION ROADMAP

**Project:** Terra AI / Terra Trace  
**Auditor:** Principal Risk Auditor & Security Engineer  
**Date:** 2026-11-23  
**Status:** ACTIVE RISK REGISTER

---

## 1. Unresolved Risk Register

| Risk ID | Severity | Category | Risk Description | Current Mitigation | Target Resolution Milestone |
|---|---|---|---|---|---|
| **RISK-17-4-01** | High | Authorization | Cloud staging deployment blocked pending written owner authorization for paid GCP resources | Complete deployment manifests, runbooks, and budget estimates prepared; awaiting owner approval. | Owner Authorization Sign-off |
| **RISK-17-4-02** | Medium | Environment | `gcloud` CLI not installed in execution environment | All deployment commands packaged into step-by-step automated deployment runbook. | Staging Environment Setup |
| **RISK-17-4-03** | Medium | Live AI Integration | Live Gemini 2.5 API verification operates in verified hermetic fallback mode without production key | Secret Manager secret reference defined in manifest; key injection will activate live provider upon cloud deploy. | Staging Secret Injection |
| **RISK-17-4-04** | Low | Cost Variance | `cpu-throttling: false` in Cloud Run increases baseline compute spend if traffic is low | Provided two clear FinOps options ($60.88/mo cost-optimized vs $212.16/mo standard HA). | Owner FinOps Selection |
| **RISK-17-4-05** | Low | Compliance | Formal Computerized System Validation (CSV) package required prior to commercial release | Cryptographic tamper-evident hash chaining, append-only triggers, and zero-PII logging implemented. | Pre-Commercial GxP CSV Audit |
