# Phase 17.11 — Unresolved Risks & Operational Registry

**Generated:** 2026-11-24T13:27:40.016749+00:00  
**Classification:** Pre-Staging Operational Risk Registry

---

1. **RISK-17.11-01: Google Cloud Build CI Unexecuted in Cloud Runner**
   - *Description:* `cloudbuild.yaml` has not run inside an active Google Cloud Build worker.
   - *Impact:* Potential minor environment discrepancies (e.g., IAM permissions for Cloud Build service account) during first execution.
   - *Mitigation:* Execute Cloud Build manually or with `--no-source` once owner approves CI budget.

2. **RISK-17.11-02: Workstation Tooling Limitations (Docker, Trivy, Terraform CLI)**
   - *Description:* Host environment lacks Docker, Trivy, and Terraform CLI in PATH.
   - *Impact:* Local image building and local Trivy scanning cannot be run directly on the developer workstation.
   - *Mitigation:* Rely on Cloud Build containerized steps (Stages B and C) where container images provide all necessary tools.

3. **RISK-17.11-03: Budget Alerts Are Asynchronous Notifications, Not Hard Caps**
   - *Description:* GCP Budget Alert ($100.00) issues notifications but does not stop Cloud Run or delete Cloud SQL instances.
   - *Impact:* Sustained heavy traffic could incur costs up to $180–$240/mo.
   - *Mitigation:* Implement an automated Cloud Function to disable billing or scale Cloud Run instances to 0 if hard spend limit is required.

4. **RISK-17.11-04: Gemini Live API Credentials Unexercised in Staging Container**
   - *Description:* `GEMINI_API_KEY` was omitted locally to prevent accidental billing.
   - *Impact:* Live token rate limits and regional latency against Google AI Studio have not been measured from Cloud Run.
   - *Mitigation:* Run `benchmarks/phase17_11/gemini_live_smoke_test.py` once Secret Manager is populated in staging.

---

## Compliance Phrasing
*Supports selected data-integrity controls relevant to US FDA 21 CFR Part 11 and EU GMP Annex 11.*
