# Phase 17.10 — Unresolved Risks & Operational Gaps

**Generated:** 2026-11-24T10:08:14.027714+00:00  
**Classification:** Pre-Staging Operational Risk Registry

---

1. **RISK-17.10-01: Cloud Build Pipeline Unexecuted in Google Cloud**
   - *Description:* While `cloudbuild.yaml` has been statically validated, it has not yet run inside Google Cloud Build.
   - *Impact:* Potential environment mismatch in container runner or IAM permissions during the initial build run.
   - *Mitigation:* Run Cloud Build with `--no-source` or manual trigger once owner approves non-destructive CI budget.

2. **RISK-17.10-02: Local Tooling Absence (Docker, Trivy, Terraform CLI)**
   - *Description:* Windows workstation host lacks Docker, Trivy, and Terraform CLI binaries.
   - *Impact:* Local pre-commit verification depends on Cloud Build containerized runners.
   - *Mitigation:* Rely on Cloud Build stages B and C to execute container build, Trivy scan, and Terraform fmt/validate.

3. **RISK-17.10-03: Budget Alert Is Not an Automated Hard Cap**
   - *Description:* GCP Budget Alert ($100.00) issues email alerts but does not stop running Cloud Run or Cloud SQL instances.
   - *Impact:* Sustained traffic could incur costs up to $180–$240/mo.
   - *Mitigation:* SRE team must monitor alerts; implement an automated billing shutdown Cloud Function if strict cost capping is required.

4. **RISK-17.10-04: Gemini API Live Key Unverified in Cloud Run**
   - *Description:* `GEMINI_API_KEY` was intentionally unpopulated in local tests.
   - *Impact:* Runtime model quota or regional API endpoint connectivity has not been exercised against live Google AI endpoints.
   - *Mitigation:* Execute `benchmarks/phase17_10/gemini_live_smoke_test.py` once Secret Manager is provisioned in staging.

---

## Compliance Phrasing
*Supports selected data-integrity controls relevant to US FDA 21 CFR Part 11 and EU GMP Annex 11.*
