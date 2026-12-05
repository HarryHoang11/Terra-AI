# Phase 17.9 — Technical Findings & Audit Recommendations

| ID | Severity | Category | Finding Description | Audit Recommendation | Status |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **F-17.9-01** | Medium | FinOps | Google Cloud Budget Alert ($100) does not automatically cap or stop resources. | Owner should set up automated billing shutdown or actively monitor usage during initial staging. | **DOCUMENTED** |
| **F-17.9-02** | Medium | FinOps | Prior cost estimate ($74.50–$95) excluded Serverless VPC Connector idle cost (~$12.26/mo). | Updated itemized estimate to $85.00–$105.00/mo (expected) and $180.00–$240.00/mo (peak). | **REVISED** |
| **F-17.9-03** | Low | Security | Grep-based secret checks in `cloudbuild.yaml` can be bypassed by base64 or alternative keys. | Add dedicated entropy secret scanners (`gitleaks`/`trufflehog`) in CI/CD pipeline. | **DOCUMENTED** |
| **F-17.9-04** | Info | CI/CD | `cloudbuild.yaml` was authored but has not been executed on Google Cloud Build. | Owner must submit build via Cloud Build API to obtain live execution evidence. | **DOCUMENTED** |
| **F-17.9-05** | Info | Operational | Developer workstation lacks Terraform, Docker, and Trivy binaries. | Delegate live plan, build, and vulnerability scan to authenticated Google Cloud Build. | **DOCUMENTED** |

**Verdict: ALL FINDINGS DOCUMENTED WITH CLEAR OPERATIONAL GUIDANCE.**
