# Phase 19.9 — Clean-Clone Build, CI & Cloud Build Readiness Assessment

**Authoritative Git Root:** `D:\Terra_ai` (`git rev-parse --show-toplevel` -> `D:/Terra_ai`)  
**Evidence:** [ci.yml](file:///D:/Terra_ai/.github/workflows/ci.yml), [cloudbuild.yaml](file:///D:/Terra_ai/cloudbuild.yaml), [Dockerfile](file:///D:/Terra_ai/terra-trace/Dockerfile), [.dockerignore](file:///D:/Terra_ai/terra-trace/.dockerignore), [04e_ci_imports_and_lock_checks.json](file:///D:/Terra_ai/terra-trace/reports/phase19/evidence/phase19_9/04e_ci_imports_and_lock_checks.json), [04f_clean_clone_scope_check.json](file:///D:/Terra_ai/terra-trace/reports/phase19/evidence/phase19_9/04f_clean_clone_scope_check.json), [phase18_10_cli_checks.txt](file:///D:/Terra_ai/terra-trace/reports/phase18/evidence/phase18_10_cli_checks.txt)

---

## 1. Workflow & Build Topology Check (Clean Clone from `D:\Terra_ai`)

| Pipeline / Runtime Surface | Entrypoint / Root Assumption | Clean-Clone Verification Result |
|---|---|---|
| **GitHub Actions CI** ([.github/workflows/ci.yml](file:///D:/Terra_ai/.github/workflows/ci.yml)) | Clones root `D:\Terra_ai` -> uses `cache-dependency-path: 'terra-trace/requirements.lock'` & `working-directory: ./terra-trace`. Nested duplicate `terra-trace/.github/workflows/ci.yml` is staged for deletion (`D`). | **PASS (Statically Audited)** — All `12` test paths in `windows-unit-smoke`, full `pytest`, `SchemaMigrator`, `scripts/release_gate.py`, and `requirements.lock` exist in Core RC scope (`targets_missing: []`). |
| **Google Cloud Build** ([cloudbuild.yaml](file:///D:/Terra_ai/cloudbuild.yaml)) | Clones root `D:\Terra_ai` into `/workspace`; Stage A2 checks baseline ancestry at `/workspace`, Steps A1/A3/C1/C3/C4/D1/D2/E1 set `dir: 'terra-trace'`, B1–B3 set `dir: 'terra-trace/deploy/terraform/staging'`. | **PASS (Statically Audited)** — Verified `YAML` parse (`0` validation errors in Phase 19.8), all `5` Stage A3 test targets exist, `deploy/staging_service.yaml` (`DB_POOL_MAX`) and `main.tf` (`ipv4_enabled = false`) exist. |
| **Docker Multi-Stage Image** ([Dockerfile](file:///D:/Terra_ai/terra-trace/Dockerfile) + [.dockerignore](file:///D:/Terra_ai/terra-trace/.dockerignore)) | Build context `terra-trace/` (`dir: 'terra-trace'`, `-f Dockerfile .`). Copies `requirements.lock`, `pyproject.toml`, `README.md`, `packages/`, `services/`, `apps/`. | **PASS WITH ARCHITECTURE NOTE** — `.dockerignore` cleanly excludes secrets/venvs/scratch/reports/tests; `Dockerfile` does **not** copy `db/migrations/`, assuming DB migrations execute out-of-band before serving Cloud Run traffic. |

---

## 2. Explicit Distinction: Locally Verified vs Statically Audited vs Blocked / Not Run

| Check / Gate | Category | Observed Evidence |
|---|---|---|
| Full Python test suite (`pytest -v`) | **ACTUALLY EXECUTED LOCALLY** *(Pre-19.8 doc/YAML/ignore edits)* | `1,126 passed, 1 warning in 127.03s` ([phase19_pytest.log](file:///D:/Terra_ai/terra-trace/reports/phase19/evidence/phase19_pytest.log)). |
| Post-remediation `compileall`, `pip check`, Stage A3/DB/RAG tests | **ACTUALLY EXECUTED LOCALLY** | `compileall` Exit `0`; `pip check` Exit `0`; `124 passed in 33.92s` ([05_post_remediation_python_checks.txt](file:///D:/Terra_ai/terra-trace/reports/phase19/evidence/phase19_8/05_post_remediation_python_checks.txt)). |
| Vulnerability audit (`pip_audit -r requirements.lock`) | **ACTUALLY EXECUTED LOCALLY** | `No known vulnerabilities found`, `0` CVEs ([phase18_10_cli_checks.txt](file:///D:/Terra_ai/terra-trace/reports/phase18/evidence/phase18_10_cli_checks.txt), [phase19_pip_audit.json](file:///D:/Terra_ai/terra-trace/reports/phase19/evidence/phase19_pip_audit.json)). |
| PostgreSQL 18 migrations, RLS, concurrent load & DR smoke | **ACTUALLY EXECUTED LOCALLY** *(Windows localhost Postgres 18)* | Migrations `001..003` checksums OK; `109.81 req/s`, `0.0%` errors; DR `RTO=0.79s`, `RPO=0` (`phase18_10_cli_checks.txt`). |
| `requirements.lock` vs `cyclonedx-sbom.json`, internal imports, CI test paths | **STATICALLY INSPECTED** | `26/26` packages, `660` hashes, `0` mismatches, `0` missing internal imports outside Bucket **A** (`04`, `04e`, `04f`). |
| `ruff check apps packages services` (**BLOCKING in GH Actions CI**) | **NOT EXECUTED / TOOL MISSING** | `ruff` binary missing locally (`phase18_10_cli_checks.txt:13`). Style/lint failures on first clean CI run remain a **clean-clone CI risk** until executed in CI or locally after installing `ruff`. |
| `mypy` & `bandit` (`continue-on-error: true` in GH Actions CI) | **NOT EXECUTED / TOOL MISSING** | `mypy` & `bandit` binaries missing locally; non-blocking in `.github/workflows/ci.yml`. |
| Linux `pip install --require-hashes`, `docker build`, non-root UID check, `trivy` scan | **BLOCKED / NOT EXECUTED LOCALLY** | `docker` & `trivy` binaries missing locally; multi-platform wheels verified statically in `requirements.lock` (`66` `psycopg-binary`, `140` `pydantic-core`, `59` `cryptography` hashes). |
| `terraform fmt -check`, `init -backend=false`, `validate` | **BLOCKED / NOT EXECUTED LOCALLY** | `terraform` binary missing locally; [main.tf](file:///D:/Terra_ai/terra-trace/deploy/terraform/staging/main.tf) changes inspected statically only. |
| GitHub Actions run, Cloud Build trigger, GCP staging deploy, physical OCR images (`Stage 6`) | **NOT RUN / BLOCKED** | No remote push/deploy authorized; `tests/fixtures/images/` contains `0` physical images (`[NO_IMAGES]`). |
