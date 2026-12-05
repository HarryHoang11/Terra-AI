# Phase 19.9 — Explicit Release Candidate Commit Manifest (UNEXECUTED PROPOSAL)

> [!IMPORTANT]
> **NO GIT COMMANDS WERE EXECUTED TO STAGE OR COMMIT THESE FILES.** This manifest is a strictly read-only release proposal separating the **clean Core Release Candidate Scope** from **Owner Exclusions**. Authoritative Git root is **`D:\Terra_ai`**.

---

## Bucket Summary Table (All Current Working Tree Entries)

| Bucket | Status / Scope | Entry Count | Non-Ignored Files / Bytes | Explicit Disposition | Rationale |
|---|---|---:|---:|---|---|
| **1. Staged Index Removals (Preserve Already-Staged)** | Already Staged (`D`) | `9` | `-617` lines / `-1,645 B` | **INCLUDE** | Removes `5` deleted `.tmp.driveupload/*`, duplicate nested `terra-trace/.github/workflows/ci.yml`, tracked `temp_test_keystore.*` (`git rm --cached`), and recursive `rag_benchmark_100_results.json`. |
| **2. Core Application & Domain Modules** | `M` (`12`) + `??` (`8`) | `20` | `20` files | **INCLUDE (MUST COMMIT)** | Modified `staging_app.py`, `packages/{audit,orchestrator,providers,schemas,security}`, `services/{exposure,retrieval}` PLUS new runtime packages (`config/`, `db/`, `observability/`, `schemas/audit.py`). |
| **3. Database Migrations** | `??` `db/migrations/` | `1` dir (`3` files) | `3` / `6,671 B` | **INCLUDE (MUST COMMIT)** | Versioned SQL DDL `001`, `002`, `003` required by `SchemaMigrator` in CI and DB integration tests. |
| **4. Packaging, Dependency Lock & SBOM** | `M` (`1`) + `??` (`3`) | `4` | `4` / `~72 KB` | **INCLUDE (MUST COMMIT)** | `pyproject.toml`, `requirements.in`, `requirements.lock` (`660` hashes), `cyclonedx-sbom.json` (`26` matching components). |
| **5. CI/CD, Docker, Terraform & Git Hygiene** | `M` (`4`) + `??` (`2`) | `6` | `6` files | **INCLUDE (MUST COMMIT)** | `.github/workflows/ci.yml`, `.gitignore`, `cloudbuild.yaml`, `terra-trace/.dockerignore`, `terra-trace/Dockerfile`, `terra-trace/deploy/terraform/staging/main.tf`. |
| **6. Tests (Existing Unchanged + 3 New Suites)** | `??` (`3`) | `3` | `3` / `24,815 B` | **INCLUDE (MUST COMMIT)** | `test_database_excellence_phase18.py`, `test_packaging_and_runtime_boundaries.py`, `test_phase18_hardening_and_domain.py` referenced by CI & Cloud Build. |
| **7. Architecture & Operations Docs** | `M` (`1`) + `??` (`12`) | `13` (`M` + `2 ??`) | `13` / `~29 KB` | **INCLUDE (RECOMMENDED)** | `terra-trace/README.md`, `terra-trace/architecture/` (`11` files), `terra-trace/docs/phase18_operations_and_runbook.md`. |
| **8. Pre-Existing Modified Benchmark & Gate JSONs** | `M` (`3`) | `3` | `3` files | **OWNER EXCLUSION RECOMMENDED** | `phase17_2_5/benchmark_100_results.json` (`230` lines) & `phase17_2_6/benchmark_200_results.json` (`476` lines) are latency jitter only (`0` logic changes); `phase3/release-gate-summary.json` is CI-regenerated telemetry (owner-optional). |
| **9. Historical Phase 17 Benchmarks & Phase 17.8–19 Reports** | `??` (`18` dirs) | `18` dirs | `308+` / `>1.5 MB` | **EXCLUDE FROM CORE RC (OWNER REVIEW / ARCHIVE)** | Zero runtime/test/CI imports; `benchmarks/phase17_8..15` (`32` files) & `reports/phase17_10|12` contain `12` Windows `D:\Terra_ai`-hardcoded scripts and unredacted `127.0.0.1:2402/terra_ai_test` PostgreSQL test DSN credentials (`04d`). |
| **10. Gitignored Local/Secret Artifacts** | Ignored (`!!`) | `105` paths | Preserved locally | **NEVER COMMIT** | `.env.local`, `temp_test_keystore.*`, `.venv/`, `scratch/`, `terra-trace/terra-trace/`, `.tmp.driveupload/`, duplicate root `reports/phase17_*`. |

---

## Exact File Manifest for Core Release Candidate (Owner Review Reference Only)

**Pre-existing Staged Deletions (`9`):**  
`.tmp.driveupload/313139`, `.tmp.driveupload/313171`, `.tmp.driveupload/313185`, `.tmp.driveupload/313203`, `.tmp.driveupload/313213`, `terra-trace/.github/workflows/ci.yml`, `terra-trace/temp_test_keystore.enc`, `terra-trace/temp_test_keystore.salt`, `terra-trace/terra-trace/reports/phase17_2_7/rag_benchmark_100_results.json`

**Core Modified Files (`20` — excludes the `3` modified JSON reports):**  
`.github/workflows/ci.yml`, `.gitignore`, `terra-trace/Dockerfile`, `terra-trace/README.md`, `terra-trace/apps/staging_app.py`, `terra-trace/deploy/terraform/staging/main.tf`, `terra-trace/packages/audit/external_anchoring.py`, `terra-trace/packages/audit/privacy_logger.py`, `terra-trace/packages/audit/storage_backend.py`, `terra-trace/packages/orchestrator/publisher.py`, `terra-trace/packages/providers/llm.py`, `terra-trace/packages/schemas/__init__.py`, `terra-trace/packages/security/http_fetcher.py`, `terra-trace/packages/security/kms_provider.py`, `terra-trace/pyproject.toml`, `terra-trace/services/exposure/engine.py`, `terra-trace/services/exposure/unit_converter.py`, `terra-trace/services/retrieval/evaluator.py`, `terra-trace/services/retrieval/hybrid_retrieval.py`, `terra-trace/services/retrieval/repository_contract.py`

**Core Untracked Files (`31` individual files — excludes `benchmarks/phase17_8..15` & `reports/`):**  
`cloudbuild.yaml`, `terra-trace/.dockerignore`, `terra-trace/cyclonedx-sbom.json`, `terra-trace/requirements.in`, `terra-trace/requirements.lock`, `terra-trace/packages/schemas/audit.py`, `terra-trace/packages/config/{__init__.py,settings.py}`, `terra-trace/packages/db/{__init__.py,migrator.py}`, `terra-trace/packages/observability/{__init__.py,logging.py,metrics.py}`, `terra-trace/db/migrations/{001_initial_schema.sql,002_hnsw_and_dedupe_indexes.sql,003_tenant_rls_policies.sql}`, `terra-trace/tests/{test_database_excellence_phase18.py,test_packaging_and_runtime_boundaries.py,test_phase18_hardening_and_domain.py}`, `terra-trace/docs/phase18_operations_and_runbook.md`, `terra-trace/architecture/` (`11` docs & ADRs `001..004`)

**Suggested Explicit Owner Command (Do NOT run automatically; for owner when ready):**  
Review exclusions (`benchmark_100_results.json`, `benchmark_200_results.json`, `benchmarks/phase17_8..15/`, `reports/`), explicitly stage only the `20` modified + `31` core untracked files alongside the `9` staged deletions (`60` pathspecs total, NEVER `git add .`), and run `ruff check` + GH Actions CI upon push.
