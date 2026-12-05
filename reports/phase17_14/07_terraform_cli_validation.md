# Phase 17.14 — Terraform CLI Validation Report

**Date:** 2026-11-24 16:34:34 UTC  
**Auditor:** Infrastructure Security Auditor  
**Target:** `deploy/terraform/staging`  
**Compliance Statement:** *Supports selected data-integrity controls relevant to US FDA 21 CFR Part 11 and EU GMP Annex 11.*

---

## 1. Availability Probe
- Command: `Get-Command terraform` / `shutil.which("terraform")`
- Result: `None`
- Status: **STATICALLY_INSPECTED_CLI_BLOCKED**

## 2. Static HCL Audit
Files verified: `main.tf`, `variables.tf`, `outputs.tf`, `versions.tf`.
- Provider: Google Cloud provider `>= 5.0.0`.
- Security invariants: Private IP Cloud SQL, SSL enforced, deletion protection enabled, PITR enabled, least privilege IAM.
Local CLI validation (`terraform fmt -check`, `terraform validate`) is delegated to Cloud Build Step B (`hashicorp/terraform:1.5.7`).
