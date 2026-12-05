# Phase 19.9 — Untracked Files & Directories Classification (33 Entries)

**Scope:** Recursive inventory and classification (Categories **A–I**) of all `33` `??` status entries in `git status --porcelain=v1`.  
**Pre-Report Audit Baseline (`04c`/`04f`):** `33` untracked `??` entries containing **`339` non-ignored files (`1,642,290` bytes)**, plus **`31` gitignored files** (`__pycache__/*.pyc` and `benchmarks/phase17_14|15/pytest_full_output.log`) inside those subtrees (`370` raw files on disk at audit start) and **`105` root-ignored `!!` paths**.  
**Evidence:** [03_untracked_tree_inventory.txt](file:///D:/Terra_ai/terra-trace/reports/phase19/evidence/phase19_9/03_untracked_tree_inventory.txt), [04b_cross_refs_and_sizes.json](file:///D:/Terra_ai/terra-trace/reports/phase19/evidence/phase19_9/04b_cross_refs_and_sizes.json), [04c_untracked_nonignored_and_hygiene.json](file:///D:/Terra_ai/terra-trace/reports/phase19/evidence/phase19_9/04c_untracked_nonignored_and_hygiene.json), [04d_secret_hit_triage_redacted.json](file:///D:/Terra_ai/terra-trace/reports/phase19/evidence/phase19_9/04d_secret_hit_triage_redacted.json)

---

## 1. Full Classification Table (Categories A–I)

*(Categories: **A** Core Application/Runtime; **B** DB Migrations/Schema; **C** Dependency Lock/Supply Chain; **D** Tests; **E** CI/CD/Docker/IaC; **F** Architecture & Runbook Docs; **G** Benchmark/Audit Scripts; **H** Historical Phase Reports & Evidence; **I** Local/Temp Artifacts.)*

| # | Untracked Status Entry | Class | Non-Ignored Files / Bytes | Clean-Clone Dependency & Secret/Hygiene Audit | Release Commit Disposition |
|---|---|---|---|---|---|
| 1 | [cloudbuild.yaml](file:///D:/Terra_ai/cloudbuild.yaml) | **E** | `1` / `7,791 B` | Authoritative root GCP Cloud Build pipeline (`13` steps A1–E1, root `/workspace` -> `terra-trace` `dir:` paths, zero secret hits). | **MUST COMMIT** *(Core RC)* |
| 2 | [terra-trace/.dockerignore](file:///D:/Terra_ai/terra-trace/.dockerignore) | **E** | `1` / `358 B` | Excludes `.git/`, `.venv/`, `.env*`, `*.enc`, `*.salt`, `scratch/`, `reports/`, `tests/` from Docker build context. Prevents image bloat & secret leakage. | **MUST COMMIT** *(Core RC)* |
| 3 | [packages/config/](file:///D:/Terra_ai/terra-trace/packages/config/) | **A** | `2` / `6,593 B` | **Mandatory runtime import** in `staging_app.py`, `storage_backend.py`, `llm.py`, `migrator.py`, `repository_contract.py` (`__init__.py`, `settings.py`). | **MUST COMMIT** *(Core RC)* |
| 4 | [packages/db/](file:///D:/Terra_ai/terra-trace/packages/db/) | **A** | `2` / `7,388 B` | **Mandatory CI/migration module** (`__init__.py`, `migrator.py`) imported by `.github/workflows/ci.yml` & `test_database_excellence_phase18.py`. | **MUST COMMIT** *(Core RC)* |
| 5 | [packages/observability/](file:///D:/Terra_ai/terra-trace/packages/observability/) | **A** | `3` / `6,111 B` | **Mandatory runtime import** (`__init__.py`, `logging.py`, `metrics.py`) used by `apps/staging_app.py` & `packages/providers/llm.py`. | **MUST COMMIT** *(Core RC)* |
| 6 | [packages/schemas/audit.py](file:///D:/Terra_ai/terra-trace/packages/schemas/audit.py) | **A** | `1` / `2,245 B` | **Mandatory schema module** imported by `packages/schemas/__init__.py` & all `packages/audit/*` modules. | **MUST COMMIT** *(Core RC)* |
| 7 | [db/](file:///D:/Terra_ai/terra-trace/db/migrations/) | **B** | `3` / `6,671 B` | `001_initial_schema.sql`, `002_hnsw_and_dedupe_indexes.sql`, `003_tenant_rls_policies.sql`. Executed by `.github/workflows/ci.yml` (`SchemaMigrator`) & verified in Phase 18.3 DB tests. | **MUST COMMIT** *(Core RC)* |
| 8 | [requirements.in](file:///D:/Terra_ai/terra-trace/requirements.in) | **C** | `1` / `470 B` | Top-level `10` runtime package spec matching `pyproject.toml` dependencies. | **MUST COMMIT** *(Core RC)* |
| 9 | [requirements.lock](file:///D:/Terra_ai/terra-trace/requirements.lock) | **C** | `1` / `58,747 B` | **Mandatory CI/Docker build input:** `26` packages, `660` SHA-256 hashes consumed by `Dockerfile`, `ci.yml`, `cloudbuild.yaml`. *(Minor comment reference to `scratch/test_requirements.in` is non-functional.)* | **MUST COMMIT** *(Core RC)* |
| 10 | [cyclonedx-sbom.json](file:///D:/Terra_ai/terra-trace/cyclonedx-sbom.json) | **C** | `1` / `9,514 B` | Exact 1:1 parity (`26/26` components & versions) with `requirements.lock`. | **MUST COMMIT** *(Core RC)* |
| 11 | [tests/test_database_excellence_phase18.py](file:///D:/Terra_ai/terra-trace/tests/test_database_excellence_phase18.py) | **D** | `1` / `9,913 B` | Verifies migrations `001..003`, HNSW index, checksum tamper fail-closed, and PostgreSQL RLS non-superuser isolation. | **MUST COMMIT** *(Core RC)* |
| 12 | [tests/test_packaging_and_runtime_boundaries.py](file:///D:/Terra_ai/terra-trace/tests/test_packaging_and_runtime_boundaries.py) | **D** | `1` / `4,614 B` | Explicitly referenced by `.github/workflows/ci.yml` (`windows-unit-smoke`) & `cloudbuild.yaml` (`stage-a3`). | **MUST COMMIT** *(Core RC)* |
| 13 | [tests/test_phase18_hardening_and_domain.py](file:///D:/Terra_ai/terra-trace/tests/test_phase18_hardening_and_domain.py) | **D** | `1` / `10,288 B` | Explicitly referenced by `ci.yml` (`windows-unit-smoke`). Note: contains **synthetic** test strings (`postgres:SuperSecretPass99@db`, `AIzaSyDummyKeyValue...`) specifically to test `sanitize_error_message()`. | **MUST COMMIT** *(Core RC)* |
| 14 | [architecture/](file:///D:/Terra_ai/terra-trace/architecture/) | **F** | `11` / `17,167 B` | `ADR-001`..`ADR-004` + 7 architecture docs linked from `terra-trace/README.md`. | **RECOMMEND INCLUDE** *(Docs/RC)* |
| 15 | [docs/phase18_operations_and_runbook.md](file:///D:/Terra_ai/terra-trace/docs/phase18_operations_and_runbook.md) | **F** | `1` / `5,924 B` | Operations & deployment runbook linked from `terra-trace/README.md`. | **RECOMMEND INCLUDE** *(Docs/RC)* |
| 16–23 | `terra-trace/benchmarks/phase17_8/` through `phase17_15/` (`8` dirs) | **G** | `32` / `449,651 B` | Historical deliverable generators (`generate_phase17_*_deliverables.py`), Phase 17 workstream scripts, raw logs/JSONs. **`0` runtime, test, CI, or Cloud Build imports (`04f`).** Contains **`12` scripts with hardcoded `D:\Terra_ai` Windows paths** AND **`verify_postgresql_reliability.py:22` + `generate_phase17_10|12_deliverables.py` contain unredacted local loopback `127.0.0.1:2402/terra_ai_test` PostgreSQL DSN password strings** (`04d`). | **EXCLUDE FROM CODE RC** *(Owner Exclusion Recommended)* |
| 24–33 | `terra-trace/reports/phase17_8/` through `phase17_15/`, `phase18/`, `phase19/` (`10` dirs) | **H** | `276` / `1,045,879 B` *(pre-Phase 19.9 docs)* | Historical phase audit markdown reports, JSON evidence, and logs (`0` runtime/test/CI imports). **`reports/phase17_10/05_secret_scanning.md` (L20, L41) & `reports/phase17_12/08_secret_scanner_comparison.md` (L32) contain unredacted `127.0.0.1:2402` test DSN examples**, and `phase19_8` preserved CI diffs show `ci_ephemeral_postgres_pw`. Also large (`>1 MB`). | **EXCLUDE / SEPARATE ARCHIVE** *(Owner Exclusion Recommended)* |

---

## 2. Category I — Gitignored & Excluded Local Artifacts (`105` `!!` Paths Preserved on Disk)

Verified present on disk yet cleanly suppressed from `git status` via `.gitignore` (`04e_ci_imports_and_lock_checks.json`):
- `terra-trace/.env.local` (contains local dev config — ignored via `.env.*`)
- `terra-trace/temp_test_keystore.enc` & `.salt` (indexed as staged `D`, ignored locally)
- `terra-trace/scratch/` (local scratch venvs/scripts — ignored via `terra-trace/scratch/`)
- `terra-trace/terra-trace/` (recursive benchmark output dir — ignored via `terra-trace/terra-trace/`)
- `.tmp.driveupload/`, `.venv/`, `reports/phase17_*` root mirrors, `*.log`, `__pycache__/`

**Hygiene Note on `04d_secret_hit_triage_redacted.json`:** Zero real cloud credentials (`AKIA*`, private keys, or live `AIza*` keys) exist anywhere in the `339` non-ignored untracked files (`AIza` hit was strictly the fake `'AIzaSyDummyKeyValue...'` unit-test vector in `tests/test_phase18_hardening_and_domain.py:188`). However, the hardcoded local loopback test DSN (`127.0.0.1:2402`) in `benchmarks/phase17_12/verify_postgresql_reliability.py`, `generate_phase17_10|12`, and `reports/phase17_10|12` **will trigger secret-scanning alerts** if pushed unredacted — reinforcing Owner Exclusion of Categories **G** and **H** from the core release commit.
