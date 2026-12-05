# Phase 17.11 — Secret Security & IAM Audit Report

**Generated:** 2026-11-24T13:27:40.016749+00:00  
**Auditor:** Application Security Specialist & Cloud Security Architect  
**Execution Script:** `benchmarks/phase17_11/run_secret_scanner.py`  
**Status:** VERIFIED BY EXECUTION (PASS — ZERO COMMITTED SECRETS)

---

## 1. Scanner Execution & Categorization

The dedicated scanner evaluated the full repository and commit history using Shannon entropy analysis (>3.8) and high-confidence regex patterns:

- **Files Scanned:** 997 files.
- **Git History Scanned:** 178,760 diff lines from baseline `363e99b2` to HEAD `ba2e2230`.
- **Total Detections:** 176.
- **Confirmed Real Secrets:** **0**.
- **Test Fixture Mocks:** 49 (mock keys inside `tests/` directories, e.g., `tests/test_audit_ledger_adversarial.py`).
- **Placeholder False Positives:** 127 (HCL variables, template strings, documentation examples).

---

## 2. IAM Least Privilege Verification

The Cloud Run staging service account `terra-trace-staging-sa` was audited against least-privilege principles:
- **Granted Roles:**
  - `roles/secretmanager.secretAccessor` (access secrets at runtime)
  - `roles/cloudsql.client` (connect to Cloud SQL via proxy or private IP)
  - `roles/logging.logWriter` (emit application logs to Cloud Logging)
- **Omitted Roles:**
  - `roles/owner` or `roles/editor` (strictly prohibited)
  - `roles/cloudsql.admin` (cannot alter or drop database instances)

---

## 3. Compliance Phrasing
*Supports selected data-integrity controls relevant to US FDA 21 CFR Part 11 and EU GMP Annex 11.*
