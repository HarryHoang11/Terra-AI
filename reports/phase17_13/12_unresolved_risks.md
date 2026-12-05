# Phase 17.13 — Unresolved Risks & Operational Registry

**Generated:** 2026-11-24T15:08:42.674335+00:00  
**Auditor:** Infrastructure Security Auditor & FinOps Engineer

---

1. **RISK-17.13-01: Developer Workstation Toolchain Absence (Docker, Trivy, Terraform)**
   - *Description:* Local Windows host lacks Docker, Trivy, and Terraform CLI in PATH.
   - *Impact:* Local image building and Terraform formatting rely on Cloud Build containerized runners.
   - *Mitigation:* Install Docker Desktop and Terraform locally or delegate to Cloud Build.

2. **RISK-17.13-02: Cloud Build CI Unexecuted in Active Google Cloud Worker**
   - *Description:* `cloudbuild.yaml` has not run inside an active Google Cloud Build project runner.
   - *Impact:* Potential IAM permission or regional artifact quota issues during initial run.
   - *Mitigation:* Execute Cloud Build manually or with `--no-source` once owner approves CI budget.

3. **RISK-17.13-03: Google Cloud Budget Alerts Do Not Force-Stop Infrastructure**
   - *Description:* The $100 budget alert is an asynchronous notification, not a hard spend cap.
   - *Impact:* Sustained peak traffic could reach $180–$240/mo.
   - *Mitigation:* Implement an automated Cloud Function to shut down Cloud Run if spend exceeds threshold.

---

## Compliance Phrasing
*Supports selected data-integrity controls relevant to US FDA 21 CFR Part 11 and EU GMP Annex 11.*
