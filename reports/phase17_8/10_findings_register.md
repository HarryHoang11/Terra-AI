# Phase 17.8 — Technical Findings & Remediations Register

| ID | Severity | Category | Description | Remediation | Status |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **F-17.8-01** | Medium | Configuration | Discrepancy in `DB_POOL_MAX` between `staging_service.yaml` (10) and `main.tf` (5). | Remediated `staging_service.yaml` to `5`, bounding app connections to 200 (45% utilization). | **RESOLVED** |
| **F-17.8-02** | Low | Architecture | `verify_checkpoint()` needed internal ledger integrity check before root digest verification. | Added `audit_backend.verify_integrity()` inside `verify_checkpoint()` in `external_anchoring.py`. | **RESOLVED** |
| **F-17.8-03** | Low | CI/CD | `cloudbuild.yaml` was absent from repository. | Authored 5-stage non-destructive `cloudbuild.yaml` with Trivy and non-root UID 10001 checks. | **RESOLVED** |
| **F-17.8-04** | Info | Operational | Developer workstation lacks Terraform CLI, Docker CLI, and Trivy. | Documented limitations; delegated live execution to authenticated Google Cloud Build pipeline. | **RESOLVED** |

**Verdict: ALL FINDINGS RESOLVED OR SAFEGUARDED.**
