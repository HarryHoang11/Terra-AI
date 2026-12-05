# Phase 17.14 — Unresolved Risks & Remediation Plan

**Date:** 2026-11-24 16:34:34 UTC  
**Auditor:** Principal Risk Assessor  
**Compliance Statement:** *Supports selected data-integrity controls relevant to US FDA 21 CFR Part 11 and EU GMP Annex 11.*

---

## 1. High-Priority Architectural Risks
1. **Risk 1: Incomplete Dependency Lockfile**
   - *Impact:* Fresh environments and container builds installing strictly from `requirements.lock` cannot run `apps.staging_app` or services requiring `cryptography`, `pgvector`, and `requests`.
   - *Remediation:* Update `requirements.in` to include `cryptography`, `pgvector`, and `requests`, and re-compile with `pip-compile --generate-hashes`.
2. **Risk 2: Dockerfile Not Using Lockfile**
   - *Impact:* `Dockerfile` installs unpinned ranges (`pydantic>=2.0.0`), defeating supply chain determinism.
   - *Remediation:* Update `Dockerfile` to copy `requirements.lock` and run `pip install --require-hashes -r requirements.lock`.
3. **Risk 3: Unvalidated Container in CI**
   - *Impact:* Docker build, Trivy scan, and Terraform validation are blocked locally.
   - *Remediation:* Await Owner authorization to execute `gcloud builds submit --config=cloudbuild.yaml`.
