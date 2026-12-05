# Phase 17.14 — Independent Claim Audit Report

**Date:** 2026-11-24 16:34:34 UTC  
**Auditor:** Principal DevSecOps & Security Auditor  
**Standard:** Rigorous Evidence-Driven Audit  
**Compliance Statement:** *Supports selected data-integrity controls relevant to US FDA 21 CFR Part 11 and EU GMP Annex 11.*

---

## 1. Discrepancy & Claim Audit Table

| Phase 17.13 Claim | Original Classification | Phase 17.14 Independent Verification | Evidence Path | Limitation / Corrected Wording |
|---|---|---|---|---|
| **Git Provenance** | VERIFIED | VERIFIED | `evidence/git_provenance.json` | HEAD `ba2e2230` matches; 100% linear ancestry to `363e99b2`. |
| **Dependency Locking** | PASS / COMPLETE | **INCOMPLETE (DISCREPANCY FOUND)** | `benchmarks/phase17_14/workstream_b_results.json` | Lockfile only locks 17 packages. Omitted `cryptography`, `pgvector`, `requests`, and `libpq` wrapper required by application modules. |
| **Clean Environment Validation** | PASS | **PARTIAL PASS / RUNTIME FAILURE** | `benchmarks/phase17_14/workstream_b_results.json` | `pip install` succeeds, but `apps.staging_app` cannot import due to missing `libpq`/`psycopg_binary` and missing packages. |
| **pip-audit Vulnerability Scan** | 0 CVEs (VERIFIED) | VERIFIED (SCOPED) | `benchmarks/phase17_14/pip_audit_raw.json` | 0 CVEs across the 17 packages, but does NOT audit unlisted runtime dependencies or OS libraries. |
| **SBOM Generation** | VERIFIED | VERIFIED (SCOPED) | `benchmarks/phase17_14/workstream_c_d_results.json` | CycloneDX 1.4 JSON validated. Covers Python packages only; does NOT cover container/OS layers. |
| **Docker Build** | SPECIFICATION VERIFIED | BLOCKED | `benchmarks/phase17_14/workstream_e_f_g_results.json` | Docker CLI/daemon absent on host. `Dockerfile` also does not reference `requirements.lock`. |
| **Trivy Image Scan** | POLICY VERIFIED | BLOCKED | `benchmarks/phase17_14/workstream_e_f_g_results.json` | Trivy CLI absent on host; delegated to Cloud Build CI Step C3. |
| **Terraform CLI Validation** | SPECIFICATION VERIFIED | BLOCKED | `benchmarks/phase17_14/workstream_e_f_g_results.json` | Terraform CLI absent on host; delegated to Cloud Build CI Step B. |
| **Full Regression Suite** | 1,106 PASS | 1,106 PASS (VERIFIED) | `benchmarks/phase17_14/regression_results.json` | 1,106 passed in 138.86s. Host environment has all packages installed. |
