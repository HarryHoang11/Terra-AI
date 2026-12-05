# Phase 17.7 — Container & Dependency Security Review

## 1. Dockerfile Security Analysis
Static inspection of `Dockerfile`:
- **Multi-Stage Build:** Uses `python:3.14-slim AS builder` to compile dependencies, then copies only wheel artifacts into a minimal `python:3.14-slim AS runtime` image.
- **Non-Root User:** Creates dedicated user `appuser` and group `appgroup` (UID/GID `10001:10001`). Enforces `USER appuser:appgroup` before container entrypoint.
- **Minimal Runtime Dependencies:** Only `libpq5` and `curl` are installed in the runtime stage.
- **File Ownership:** Source code copied with explicit `--chown=appuser:appgroup`.
- **Health Check Probe:** Configured with `HEALTHCHECK --interval=15s --timeout=3s CMD curl -f http://127.0.0.1:8080/health/live || exit 1`.

---

## 2. Dependency Audit & Workstation Limitations
- **Workstation Limitations:**
  - `docker` CLI is not installed on the Windows developer workstation (`docker : The term 'docker' is not recognized`).
  - Automated container vulnerability scanners (`trivy`, `grype`, `docker scout`) are unavailable.
  - Automated Python vulnerability scanner (`pip-audit`) is not installed in the local virtualenv.
- **Classification:** **PARTIALLY VERIFIED (STATIC SPECIFICATION ONLY) / SCANNER TOOLING UNAVAILABLE**.
- **Action for Staging Pipeline:** Container build and vulnerability scanning (`trivy image --severity HIGH,CRITICAL`) must be executed inside Google Cloud Build before deployment.

**Verdict: PASS (STATIC DOCKERFILE CONTRACT) / TOOL_UNAVAILABLE (CONTAINER SCANNER).**
