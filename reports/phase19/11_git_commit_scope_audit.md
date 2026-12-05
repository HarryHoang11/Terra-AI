# Phase 19.7 — Git Commit Scope & File Classification Audit

**Evidence Logs:** [02_git_ls_files.txt](file:///D:/Terra_ai/terra-trace/reports/phase19/evidence/repository_boundary/02_git_ls_files.txt), [03_git_status_short_branch.txt](file:///D:/Terra_ai/terra-trace/reports/phase19/evidence/repository_boundary/03_git_status_short_branch.txt), [04_git_status_ignored.txt](file:///D:/Terra_ai/terra-trace/reports/phase19/evidence/repository_boundary/04_git_status_ignored.txt), [05_tracked_and_workflow_discovery.txt](file:///D:/Terra_ai/terra-trace/reports/phase19/evidence/repository_boundary/05_tracked_and_workflow_discovery.txt)

---

## 1. Repository Scale & Index State
- **Total Tracked Files (`git ls-files`):** `992` (`961` in `terra-trace/`, `22` in root `reports/`, `5` in `.tmp.driveupload/`, `1` `.github/workflows/ci.yml`, `1` `.gitignore`, `1` `README.md`, `1` `.vscode/settings.json`).
- **Currently Staged Changes:** **`0`** (clean staging index).
- **Root Ignore Rules (`D:\Terra_ai\.gitignore`):** Covers `__pycache__/`, `*.py[cod]`, `*$py.class`, `.pytest_cache/`, `.coverage`, `htmlcov/`, `*.log`, `.env`, `.env.*`, `*.env`, `!.env.example`, `backups/`, `*.dump`.

---

## 2. Exact Classification of Modified, Untracked, and Ignored Files

| Category | Exact Paths / Scope | Commit Eligibility | Rationale |
|---|---|---|---|
| **1. Phase 18 Core Code & Migrations (Modified/New)** | `terra-trace/apps/staging_app.py`, `terra-trace/packages/config/`, `db/`, `observability/`, `schemas/audit.py`, `schemas/__init__.py`, `schemas/exposure.py`, `audit/*`, `orchestrator/publisher.py`, `providers/llm.py`, `security/http_fetcher.py`, `kms_provider.py`, `services/exposure/*`, `services/retrieval/*`, `terra-trace/db/migrations/*` | **INCLUDE (Stage Explicitly)** | Core hardened Terra Trace application, migrations, and architecture fixes verified by `1,126` passing tests. |
| **2. Phase 18 & 19 Tests, Architecture & Docs** | `terra-trace/tests/test_database_excellence_phase18.py`, `test_packaging_and_runtime_boundaries.py`, `test_phase18_hardening_and_domain.py`, `terra-trace/architecture/`, `terra-trace/docs/phase18_operations_and_runbook.md`, `terra-trace/README.md`, `terra-trace/pyproject.toml`, `requirements.in`, `requirements.lock`, `cyclonedx-sbom.json` | **INCLUDE (Stage Explicitly)** | Verified supply chain, docs, and regression test suite. |
| **3. Container, IaC & Root CI** | `terra-trace/Dockerfile`, `terra-trace/.dockerignore`, `terra-trace/deploy/terraform/staging/main.tf`, `.github/workflows/ci.yml` | **INCLUDE** | Authoritative root GitHub Actions CI + container + Terraform definitions. |
| **4. Authoritative Audit Reports (`terra-trace/reports/`)** | `terra-trace/reports/phase18/*`, `terra-trace/reports/phase19/*` (note `*.log` files are already ignored by `.gitignore`), `phase17_8..17_15` + updated `phase3/release-gate-summary.json` | **INCLUDE (`terra-trace/reports/` only)** | Audit trail and machine-readable JSON evidence; exclude raw huge `*.log` (already ignored). |
| **5. `cloudbuild.yaml` (Root & Subdir Duplicates)** | `D:\Terra_ai\cloudbuild.yaml`, `D:\Terra_ai\terra-trace\cloudbuild.yaml` | **FIX FIRST BEFORE COMMIT** | Both omit `terra-trace/` path prefixes/working dirs; committing as-is fails on GitHub Cloud Build root triggers (`13_docker_cloudbuild_context_audit.md`). |
| **6. Duplicate Subdir CI Workflow** | `terra-trace/.github/workflows/ci.yml` (`M`) | **EXCLUDE / DEPRECATE WITH OWNER APPROVAL** | Ignored by GitHub Actions; duplicates root `.github/workflows/ci.yml` (`12_github_workflow_location_audit.md`). |
| **7. Local Scratch, Temp Keystores & Recursive Benchmark Artifacts** | `terra-trace/scratch/` (scripts + `scratch/test_venv_p15/`, `scratch/venv_phase17_14/`), `terra-trace/temp_test_keystore.enc`, `terra-trace/temp_test_keystore.salt`, `terra-trace/terra-trace/reports/phase17_2_7/rag_benchmark_100_results.json`, modified pre-existing `terra-trace/reports/phase17_2_5/` & `phase17_2_6/` JSONs | **DO NOT COMMIT BLINDLY** | Scratch scripts/venvs and recursive nested dirs pollute repo; `temp_test_keystore.*` shouldn't be versioned. |
| **8. Google Drive Metadata & Duplicate Root Reports** | `.tmp.driveupload/*` (`D` x5, `??` x5), `.tmp.drivedownload/`, untracked `D:\Terra_ai\reports/phase17_*` copies | **EXCLUDE (NEVER STAGE)** | Host cloud-sync clutter and duplicate report copies outside `terra-trace/reports/`. |
| **9. Ignored Local State & Secrets (`!!`)** | `D:\Terra_ai\.venv/`, `.pytest_cache/`, `D:\Terra_ai\backups/`, `terra-trace/.env.local`, `terra-trace/backups/*.dump`, `**/__pycache__/`, `*.log`, `tests_baseline.log` | **KEEP IGNORED (NEVER STAGE)** | Contains local credentials placeholder/URL (`.env.local`), DB dump files, bytecode, and multi-hundred-MB venvs. |

> **Commit Rule Enforced:** **NEVER** run `git add .` or `git add -A`. Stage only approved explicit Terra Trace paths after owner remediation sign-off.
