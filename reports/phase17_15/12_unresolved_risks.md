# Phase 17.15 — Unresolved Risks & Remediation Plan

**Date:** 2026-11-24 17:09:08 UTC  
**Auditor:** Principal Risk Assessor  
**Compliance Statement:** *Supports selected data-integrity controls relevant to US FDA 21 CFR Part 11 and EU GMP Annex 11.*

---

## 1. Resolved Risks
- Incomplete dependency lockfile: **RESOLVED** (25 packages hash-pinned).
- Psycopg driver import failure: **RESOLVED** (`psycopg-binary 3.3.9`).
- Dockerfile loose unpinned ranges: **RESOLVED** (uses `requirements.lock`).
- Staging app clean boot failure: **RESOLVED** (verified in clean venv).

## 2. Remaining External Boundaries
- Local execution of Docker/Trivy/Terraform remains blocked due to missing host binaries.
- Cloud Build execution in Google Cloud requires explicit Cloud Owner authorization ($0.00 spend boundary).
