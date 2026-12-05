# Phase 17.10 — Container Security Report

**Generated:** 2026-11-24T10:08:14.027714+00:00  
**Auditor:** DevSecOps Engineer & Security Specialist  
**Target:** `Dockerfile` (68 lines)  
**Status:** VERIFIED BY STATIC INSPECTION (DOCKER DAEMON UNAVAILABLE LOCALLY)

---

## 1. Dockerfile Security Analysis

The container image follows enterprise multi-stage build best practices:

```dockerfile
FROM python:3.14-slim AS builder
...
FROM python:3.14-slim AS runtime
...
RUN groupadd -g 10001 appgroup && \
    useradd -u 10001 -g appgroup -s /bin/false -m appuser
...
USER appuser:appgroup
```

### Security Properties Verified:
1. **Multi-Stage Build:** Compilation tools (`gcc`, `libpq-dev`) are isolated in the builder stage and completely absent from the final runtime image.
2. **Minimal Base Image:** Uses `python:3.14-slim` with `--no-install-recommends` and cleans `/var/lib/apt/lists/*`.
3. **Non-Root Execution:** Dedicated non-root user `appuser:appgroup` with explicit UID:GID `10001:10001`. Shell is disabled (`/bin/false`).
4. **Least-Privilege File Permissions:** Application directories are copied with `--chown=appuser:appgroup`.
5. **Port Binding:** Exposes unprivileged port `8080`.
6. **Graceful Termination:** Uses `exec uvicorn ... --timeout-graceful-shutdown 30` to ensure proper SIGTERM handling in Cloud Run.
7. **Healthcheck:** Configured with 15s interval and 3s timeout against `/health/live`.

---

## 2. Local Host Limitation vs CI Verification

- **Local Workstation:** Docker daemon is not installed on this host (`where.exe docker` returned code 1). Local image build was safely unexecuted.
- **CI Enforcement:** `cloudbuild.yaml` Stage C2 runs `docker run ... id -u` and enforces UID 10001.

---

## 3. Compliance Phrasing
*Supports selected data-integrity controls relevant to US FDA 21 CFR Part 11 and EU GMP Annex 11.*
