# Phase 19.2 — Docker & Container Security Audit

**Inspected Files:** [Dockerfile](file:///D:/Terra_ai/terra-trace/Dockerfile), [.dockerignore](file:///D:/Terra_ai/terra-trace/.dockerignore), [cloudbuild.yaml](file:///D:/Terra_ai/terra-trace/cloudbuild.yaml)  
**Local Execution Status:** **BLOCKED** (`docker` and `trivy` binaries unavailable on Windows host — [preflight_and_tools.txt](file:///D:/Terra_ai/terra-trace/reports/phase19/evidence/preflight_and_tools.txt)).

---

## 1. Container Security Control Audit (Static Inspection)

| Security Control | Implementation Observed in `Dockerfile` & `.dockerignore` | Assessment |
|---|---|---|
| Reproducible dependency install | Builder stage installs `pip install --no-cache-dir --require-hashes --prefix=/install -r requirements.lock` (`26` pinned wheels); dev/test deps excluded | **CONFIGURED (Build BLOCKED)** |
| Non-root user & UID `10001` | `groupadd -g 10001 appgroup && useradd -u 10001 -g appgroup -s /bin/false -m appuser`; runtime switches via `USER appuser:appgroup` | **CONFIGURED (Runtime check BLOCKED)** |
| Read-only root filesystem compatibility | `PYTHONDONTWRITEBYTECODE=1`; `apps/staging_app.py` writes logs to stdout and persists evidence/audit data to PostgreSQL (`PostgresAuditBackend`, `PostgresEvidenceRepository`). Static write probe (`open/mkdir/write_*`) confirmed HTTP runtime writes **zero local files** when DB & cloud KMS are used. | **COMPATIBLE** *(Condition: keep PostgreSQL audit backend & cloud/env KMS; legacy `FileBackedKMSProvider` default `"backups/kms_keystore.enc"` and `JsonlAuditBackend` must NOT be selected under read-only rootfs; `/tmp` writable if temp buffers needed)* |
| Health check | `HEALTHCHECK --interval=15s --timeout=3s --start-period=5s --retries=3 CMD curl -f http://127.0.0.1:8080/health/live \|\| exit 1` | **CONFIGURED** |
| Runtime secrets protection | `.dockerignore` excludes `.env`, `.env.*` (only `!.env.example` template with placeholder), `*.bak*`, `*.enc`, `*.salt`, `*.dump`; Cloud Run injects secrets dynamically via Secret Manager env vars | **CONFIGURED** |
| Minimal attack surface | Multi-stage `python:3.14-slim`; `gcc` & `libpq-dev` remain strictly in `builder` stage; `runtime` installs only `libpq5` + `curl` and deletes apt lists | **GOOD** *(Optimization opportunity: replacing `curl` in `HEALTHCHECK` with stdlib Python `urllib.request` removes `curl`/`libcurl` CVE surface in runtime)* |
| Exposed ports & graceful shutdown | `ENV PORT=8080`, `EXPOSE 8080`; `exec uvicorn apps.staging_app:app --host 0.0.0.0 --port ${PORT} --workers 2 --timeout-graceful-shutdown 30` | **CONFIGURED** |
| Build context exclusions | `.dockerignore` blocks `.git/`, `.github/`, `tests/`, `benchmarks/`, `reports/`, `scratch/`, `backups/`, `docs/`, `architecture/`, `scripts/`, `training/`, all `26` `.bak_phase17_*` files, and `*.dump` | **CONFIGURED** |
| Dependency & image provenance | `cloudbuild.yaml` Stage C1–C4 tags `${SHORT_SHA}`, verifies UID/GID `10001`, runs `aquasec/trivy:0.50.1` (`--severity CRITICAL,HIGH --exit-code 1`), and exports SPDX SBOM (`sbom.spdx.json`); Python lock attested locally (`cyclonedx-sbom.json`) | **CONFIGURED (Trivy BLOCKED locally)** |

---

## 2. Why Container Gate Is BLOCKED (Not PASS)

Per Phase 19 strict truthfulness rules, neither container image build digest, Linux `amd64` binary compatibility, nor Debian `python:3.14-slim` OS package CVE count can be verified locally because `docker` and `trivy` are absent on the host. Execution must run on Google Cloud Build (`cloudbuild.yaml` Stages C1–C4) or a trusted Linux Docker host with Trivy before staging deployment.
