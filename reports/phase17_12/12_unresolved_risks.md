# Phase 17.12 — Unresolved Risks & Operational Registry

**Generated:** 2026-11-24T14:23:27.636970+00:00  
**Auditor:** Infrastructure Security Auditor & FinOps Engineer

---

1. **RISK-17.12-01: Developer Workstation Toolchain Absence (Docker, Trivy, Terraform)**
   - *Description:* The local Windows host lacks Docker, Trivy, and Terraform binaries in PATH.
   - *Impact:* Local image building, Trivy CVE scanning, and `terraform validate` rely on Cloud Build containerized runners.
   - *Mitigation:* Follow the installation plan in `02_toolchain_inventory.md` or execute via Cloud Build.

2. **RISK-17.12-02: Cloud Build CI Unexecuted in Active Google Cloud Worker**
   - *Description:* `cloudbuild.yaml` has not run inside an active Google Cloud Build project runner.
   - *Impact:* Potential IAM permission or regional artifact quota issues during first execution.
   - *Mitigation:* Execute manual dry-run trigger once owner approves CI budget.

3. **RISK-17.12-03: Google Cloud Budget Alerts Do Not Force-Stop Infrastructure**
   - *Description:* The $100 budget alert is an asynchronous notification, not a hard spend cap.
   - *Impact:* Sustained peak traffic could reach $180–$240/mo.
   - *Mitigation:* Implement an automated Cloud Function to shut down Cloud Run if spend exceeds threshold.

4. **RISK-17.12-04: Mutable Image Tags in CI Pipeline**
   - *Description:* `aquasec/trivy:latest` uses `:latest`.
   - *Impact:* Upstream breaking changes could alter CI scan behavior unexpectedly.
   - *Mitigation:* Pin Trivy to `aquasec/trivy:0.50.0`.

---

## Compliance Phrasing
*Supports selected data-integrity controls relevant to US FDA 21 CFR Part 11 and EU GMP Annex 11.*
