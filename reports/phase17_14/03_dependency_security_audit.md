# Phase 17.14 — Dependency Security Audit Report

**Date:** 2026-11-24 16:34:34 UTC  
**Auditor:** DevSecOps Lead  
**Tool:** `pip-audit 2.10.1`  
**Database:** PyPI / OSV Database  
**Target:** `requirements.lock`  
**Compliance Statement:** *Supports selected data-integrity controls relevant to US FDA 21 CFR Part 11 and EU GMP Annex 11.*

---

## 1. Audit Execution & Results

`pip-audit` was executed with JSON output:
```bash
python -m pip_audit -r requirements.lock --format json
```

- **Exit Code:** 0
- **Total Packages Audited:** 17
- **Direct Dependencies Audited:** 6 (`pydantic`, `psycopg`, `starlette`, `uvicorn`, `httpx`, `anyio`)
- **Transitive Dependencies Audited:** 11
- **Vulnerabilities Found:** 0
- **Fixes Suggested:** 0

## 2. Crucial Scope Limitations
Zero findings in `pip-audit` cannot be interpreted as proof that the entire application is vulnerability-free:
1. **Unlisted Dependencies:** `cryptography`, `pgvector`, and `requests` were not present in `requirements.lock` and were therefore not audited by this command.
2. **OS Packages:** Operating system packages (e.g., Debian packages in `python:3.14-slim`) are outside Python package audits.
3. **Base Image:** Docker base image vulnerabilities are not inspected.
4. **Application Code:** Static application vulnerabilities (e.g. logic bugs) are not evaluated by dependency scanners.
