# Phase 19.8 — Task C: GitHub Actions Workflow Consolidation

**Authoritative Workflow Kept:** [D:\Terra_ai\.github\workflows\ci.yml](file:///D:/Terra_ai/.github/workflows/ci.yml)  
**Consolidated Duplicate Removed:** `terra-trace/.github/workflows/ci.yml` (removed via explicit `git rm -f -- "terra-trace/.github/workflows/ci.yml"`; full content and baseline diff preserved in [preserved_nested_ci_yml.txt](file:///D:/Terra_ai/terra-trace/reports/phase19/evidence/phase19_8/preserved_nested_ci_yml.txt) & [preserved_nested_ci_diff.txt](file:///D:/Terra_ai/terra-trace/reports/phase19/evidence/phase19_8/preserved_nested_ci_diff.txt)).  
**External GitHub Actions Run Status:** **NOT RUN** (Local YAML & path verification **PASS**).

---

## 1. Side-by-Side Comparison Before Consolidation

| Dimension | Root `.github/workflows/ci.yml` | Removed Nested `terra-trace/.github/workflows/ci.yml` | Unique Logic in Nested Copy? |
|---|---|---|---|
| Byte Content SHA-256 | `FA58F5832F41B9E2446AF443ED00CD8E9046D835CBCB2F27B3194EA0D8A15871` | Exact identical SHA-256 (`FA58F5832F...`) | **None (`SAME: True`)** |
| Recognized by GitHub Actions | **Yes** (matches Git toplevel `D:\Terra_ai`) | **No** (ignored by GitHub Actions) | N/A |
| Triggers | `push` / `pull_request` (`main`, `master`), `workflow_dispatch` | Identical | None |
| Permissions & Concurrency | `permissions: contents: read`; PR `cancel-in-progress: true` | Identical | None |
| PostgreSQL Service & Migrations | `pgvector/pgvector:pg18`, `postgresql-client-18`, `SchemaMigrator.migrate()` (`ubuntu-latest`) | Identical | None |
| Python Version & Lockfile | `"3.14"`, `--require-hashes -r terra-trace/requirements.lock` | Identical | None |
| Windows Compatibility | Dedicated `windows-unit-smoke` job for offline/security/wheel checks | Identical | None |
| Tests, Lint & Retention | `compileall`, `pip check`, `pip_audit`, `ruff`, advisory `mypy`/`bandit`, `pytest -v`, `release_gate.py`, `retention-days: 30` | Identical | None |

---

## 2. Post-Consolidation Validation
- Only **1** `ci.yml` exists across the entire `D:\Terra_ai` tree (`ON_DISK_CI_FILES: ['.github/workflows/ci.yml']`).
- `yaml.safe_load` parsed cleanly, `permissions` confirmed strict `{'contents': 'read'}`, all `working-directory: ./terra-trace` and `cache-dependency-path: terra-trace/requirements.lock` paths resolve against `D:\Terra_ai` (`04_ci_cloudbuild_validation.txt`).
- **Remaining External Gap:** Actual GitHub-hosted runner execution remains **NOT RUN** until committed/pushed by the owner.
