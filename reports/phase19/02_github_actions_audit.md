# Phase 19.1 — GitHub Actions CI/CD Audit & Preparation

**Inspected & Hardened Files:**
- Root active workflow: [D:\Terra_ai\.github\workflows\ci.yml](file:///D:/Terra_ai/.github/workflows/ci.yml)
- Subdirectory mirror workflow: [D:\Terra_ai\terra-trace\.github\workflows\ci.yml](file:///D:/Terra_ai/terra-trace/.github/workflows/ci.yml)

**Execution Status:** **NOT RUN** (External GitHub runner access & `gh` / `GITHUB_TOKEN` unavailable locally; ready for push/dispatch execution).

---

## 1. Pre-Phase 19 Workflow Deficiencies Found

Inspecting `.github/workflows/ci.yml` against Phase 19.1 criteria uncovered concrete blockers that would have caused failures or insecure defaults on a real GitHub Actions run:
1. **Missing PostgreSQL 18 + `pgvector` Service Container:** `release_gate.py` Stage 5, `tests/test_postgres_integration.py` (asserts `"PostgreSQL 18" in pg_version`), `tests/phase17_3/test_staging_app_integration.py`, `tests/test_database_excellence_phase18.py`, and `tests/test_backup_restore.py` (`pg_dump`/`pg_restore`) all require PostgreSQL 18 + `pgvector` and `TERRA_TEST_DB_URL`. Running without a database service would fail Stage 5 and HTTP integration tests on GitHub Actions.
2. **Windows Runner Docker Service Incompatibility:** Running identical full-DB commands in a `windows-latest` matrix leg would fail because GitHub-hosted Windows runners do not run Linux Docker service containers (`pgvector/pgvector:pg18`).
3. **Unconstrained `GITHUB_TOKEN` Permissions:** Top-level `permissions:` was unset (defaulting to broad read/write token scope).
4. **Missing PR Cancellation (`concurrency:`):** Rapid PR updates would queue redundant 20-minute builds.
5. **Missing Artifact Retention Policy & Job Timeouts:** `actions/upload-artifact@v4` lacked `retention-days` and jobs lacked `timeout-minutes`.

---

## 2. Hardening Applied in Phase 19.1

| Requirement | Implementation in `.github/workflows/ci.yml` | Verification |
|---|---|---|
| Python version matrix | `python-version: "3.14"` across `ubuntu-latest` & `windows-latest` matching `Dockerfile` | Static YAML inspection |
| Hash-locked dependencies | `pip install --no-cache-dir --require-hashes -r terra-trace/requirements.lock` + cache key `terra-trace/requirements.lock` | Local `--dry-run --require-hashes` PASS (`phase18/evidence/final_lock_dryrun.txt`) |
| Ruff & static checks | Blocking `compileall`, `pip check`, `pip_audit -r requirements.lock`, `ruff check apps packages services`; non-blocking baseline `mypy` + `bandit -ll` | `compileall`/`pip check`/`pip_audit` local PASS; `ruff`/`mypy`/`bandit` **NOT RUN** locally |
| Test execution & DB parity | `linux-release-gate` runs `services: postgres: image: pgvector/pgvector:pg18` + `postgresql-client-18` + `SchemaMigrator.migrate()` + `pytest -v` + `release_gate.py`; `windows-unit-smoke` runs offline core/security/exposure/agent tests | Workflow structure verified; remote CI **NOT RUN** |
| Environment & Secret hygiene | Ephemeral localhost CI container credential (`ci_ephemeral_postgres_pw`) scoped strictly to `127.0.0.1:5432`; zero production secrets referenced | Verified (`SECRET_SCAN: CLEAN`) |
| Workflow permissions | `permissions: contents: read` at workflow top level | Static inspection |
| PR behavior & timeouts | `concurrency` with `cancel-in-progress: ${{ github.event_name == 'pull_request' }}`, `timeout-minutes: 20` (Linux) / `15` (Windows) | Static inspection |
| Artifact retention & failure reporting | `if: always()` upload of `release-gate-summary.json` with `retention-days: 30` | Static inspection |

**Important Architectural Note:** Because `git rev-parse --show-toplevel` is `D:\Terra_ai`, GitHub Actions automatically triggers ONLY `D:\Terra_ai\.github\workflows\ci.yml`. Both root and `terra-trace/.github/workflows/ci.yml` were updated identically to avoid drift. **GitHub Actions CI remains `NOT RUN` until pushed/dispatched by the project owner.**
