# Phase 18.7 — Container Build & Packaging Verification Report

**Compliance Alignment:** *Supports selected data-integrity controls relevant to US FDA 21 CFR Part 11 and EU GMP Annex 11.*

---

## 1. Container Configuration Hardening Summary

- **Dockerfile Review (`Dockerfile`):**
  - Multi-stage `python:3.14-slim` build -> minimal runtime stage (`libpq5`, `curl`).
  - Hash-locked installation: `pip install --no-cache-dir --require-hashes --prefix=/install -r requirements.lock`.
  - Non-root user: `groupadd -g 10001 appgroup && useradd -u 10001 -g appgroup ...`, `USER appuser:appgroup`.
  - Copies `pyproject.toml`, `README.md`, `packages/`, `services/`, `apps/`.
  - `HEALTHCHECK` targets `http://127.0.0.1:8080/health/live`.
  - Entrypoint: `uvicorn apps.staging_app:app --host 0.0.0.0 --port ${PORT} --workers 2 --timeout-graceful-shutdown 30`.
- **New Build Context Exclusion (`.dockerignore`):**
  - Created `.dockerignore` excluding `.git/`, `.github/`, `.env`, `.env.*` (except `!.env.example`), `*.bak*` (blocks all 26 legacy `.bak_phase17_*` files), `backups/`, `benchmarks/`, `reports/`, `scratch/`, `tests/`, `docs/`, `architecture/`, `scripts/`, `training/`, `*.dump`, `*.enc`, `*.salt`, `cyclonedx-sbom.json`.

---

## 2. Verification Status

| Check | Command | Status | Exit Code | Notes & Evidence |
|---|---|---|---|---|
| Static Inspection of `Dockerfile` & `.dockerignore` | File inspection + runtime packaging tests | **PASS** | N/A | Verified exclusion patterns, non-root `10001`, `--require-hashes` |
| Container Image Build (`docker build`) | `docker build -t ... -f Dockerfile .` (`cloudbuild.yaml` Stage C1) | **BLOCKED** | N/A | `docker` daemon/CLI not installed on Windows host (`evidence/phase18_10_cli_checks.txt`) |
| Non-Root Container Runtime Verification | `docker run ... id -u` (`cloudbuild.yaml` Stage C2) | **BLOCKED** | N/A | Requires `docker` runtime |
| Container OS Vulnerability Scan & SPDX SBOM (`trivy`) | `trivy image --severity CRITICAL,HIGH ...` (`cloudbuild.yaml` C3/C4) | **BLOCKED** | N/A | `trivy` CLI not installed on Windows host (`evidence/phase18_10_cli_checks.txt`) |

- **Operational Note Discovered:** `Dockerfile` does not copy `db/` into `/app` and relies on out-of-band `SchemaMigrator` execution prior to routing traffic on a clean database (documented in [docs/phase18_operations_and_runbook.md](file:///D:/Terra_ai/terra-trace/docs/phase18_operations_and_runbook.md)).
- **Remaining Limitations:** Actual OCI image build reproducibility on Linux `amd64`, dynamic binary loading of `libpq5`, and Debian base image CVE scan remain unverified locally and MUST execute cleanly in Cloud Build Stage C before deployment.
