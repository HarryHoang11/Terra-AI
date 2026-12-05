# Phase 17.15 — Docker Dependency Integration Report

**Date:** 2026-11-24 17:09:08 UTC  
**Auditor:** Container Security Specialist  
**Compliance Statement:** *Supports selected data-integrity controls relevant to US FDA 21 CFR Part 11 and EU GMP Annex 11.*

---

## 1. Dockerfile Remediation
`Dockerfile` was updated to consume `requirements.lock`:
```dockerfile
COPY requirements.lock .
RUN pip install --no-cache-dir --require-hashes --prefix=/install -r requirements.lock
```
- Eliminates loose, unpinned package ranges.
- Guarantees bit-for-bit dependency determinism inside the container.
- Preserves multi-stage build, non-root user (`appuser:appgroup`), and health check probes.

## 2. Cloud Build Pipeline Synchronization
`cloudbuild.yaml` Step A3 was updated to install from `requirements.lock` with `--require-hashes`.
