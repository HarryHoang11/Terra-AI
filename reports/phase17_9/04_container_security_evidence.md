# Phase 17.9 — Container Security & SBOM Evidence Audit

## 1. Dockerfile Static Inspection
Inspected `Dockerfile`:
- Multi-stage build (`python:3.14-slim AS builder` -> `python:3.14-slim AS runtime`).
- Compiler tools (`gcc`, `libpq-dev`) discarded in builder stage; only `libpq5` and `curl` present in runtime.
- Creates dedicated non-root user `appuser:appgroup` (UID/GID `10001:10001`).
- Enforces `USER appuser:appgroup`.
- Source code copied with explicit `--chown=appuser:appgroup`.
- Health check configured to query `/health/live`.

---

## 2. Local Execution Evidence Assessment
- **Has a Docker image been built locally?** **NO.**
- **Reason:** Docker daemon / CLI is not installed on the host workstation (`docker : The term 'docker' is not recognized`).
- **Has Trivy or Syft been executed locally?** **NO.**
- **Classification:** **VERIFIED BY STATIC INSPECTION / IMAGE BUILD NOT EXECUTED LOCALLY.**
- **CI Pipeline Gating:** Stage C of `cloudbuild.yaml` is fully wired to execute the build, verify non-root UID 10001, run Trivy vulnerability scanning, and generate an SPDX SBOM when triggered in Google Cloud Build.

**Verdict: STATIC DOCKERFILE CONTRACT VERIFIED — Local image build unverified due to missing Docker engine.**
