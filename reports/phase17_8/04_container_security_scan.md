# Phase 17.8 — Container Security & Supply-Chain Posture

## 1. Multi-Stage Dockerfile Analysis
- **Build Stage (`python:3.14-slim AS builder`):** Installs compiler tools (`gcc`, `libpq-dev`), builds Python wheels to `/install`, then discards the build environment.
- **Runtime Stage (`python:3.14-slim AS runtime`):**
  - Installs only minimal runtime C libraries: `libpq5` and `curl`.
  - Creates dedicated non-root application user:
    ```dockerfile
    RUN groupadd -g 10001 appgroup &&         useradd -u 10001 -g appgroup -s /bin/false -m appuser
    ```
  - Enforces `USER appuser:appgroup` before entrypoint.
  - Copies application code with `--chown=appuser:appgroup`.
- **No Hardcoded Credentials:** Zero secrets or environment files are copied into the image.

---

## 2. Vulnerability Scanning Gate
- Integrated into `cloudbuild.yaml` (Stage C) using Aquasec Trivy:
  ```yaml
  - name: 'aquasec/trivy:latest'
    args: ['image', '--exit-code', '1', '--severity', 'CRITICAL', '...']
  ```
- Fails the build immediately if any unmitigated `CRITICAL` vulnerability is detected in the image layers or Python dependencies.

**Verdict: VERIFIED — Hardened container design with automated vulnerability gating.**
