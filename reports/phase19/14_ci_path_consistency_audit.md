# Phase 19.7 — CI Path & Cross-Environment Consistency Audit

---

## 1. End-to-End Command & Path Consistency Matrix

| Operation | Local Command (from `terra-trace/`) | GitHub Actions (`D:\Terra_ai\.github\workflows\ci.yml`) | Cloud Build (`cloudbuild.yaml`) | Consistent? |
|---|---|---|---|---|
| Bytecode compilation | `python -m compileall -q apps packages services scripts tests` | Runs in `working-directory: ./terra-trace` | Lacks `dir: 'terra-trace'` (**breaks from repo root**) | **CI OK / CB BROKEN** |
| Dependency hash install | `pip install --require-hashes -r requirements.lock` | Uses `terra-trace/requirements.lock` from repo root | Uses `-r requirements.lock` without `dir: 'terra-trace'` (**breaks from repo root**) | **CI OK / CB BROKEN** |
| Pytest suite | `python -m pytest -v` (`pyproject.toml` `pythonpath = [".", "packages"]`) | Runs inside `working-directory: ./terra-trace` | Runs `pytest tests/...` without `dir: 'terra-trace'` (**breaks from repo root**) | **CI OK / CB BROKEN** |
| Database migrations | `packages.db.migrator.SchemaMigrator` resolves `<repo>/terra-trace/db/migrations` | Runs inside `working-directory: ./terra-trace` against `pgvector/pgvector:pg18` | N/A (note: `Dockerfile` excludes `db/`, requiring out-of-band run) | **CONSISTENT (Documented Caveat)** |
| Test fixtures (`OCR`) | `tests/fixtures/images/manifest.json` (`--dataset-dir tests/fixtures/images`) | Relative to `./terra-trace` | N/A | **CONSISTENT** |
| Release gate | `python scripts/release_gate.py` -> writes `reports/phase3/release-gate-summary.json` | Uploads `terra-trace/reports/phase3/release-gate-summary.json` | Not invoked cleanly | **CI OK** |
| Docker build context | Inside `terra-trace/`: `docker build -f Dockerfile .` (or root: `docker build -f terra-trace/Dockerfile terra-trace`) | N/A | `build -f Dockerfile .` without `dir: 'terra-trace'` (**breaks from repo root**) | **CB BROKEN** |
| Terraform staging dir | `terra-trace/deploy/terraform/staging` | N/A | `dir: 'deploy/terraform/staging'` without `terra-trace/` (**breaks from repo root**) | **CB BROKEN** |

---

## 2. Windows vs Linux GitHub Actions Equivalence Check
- **`linux-release-gate` (`ubuntu-latest`):** Runs full `1,126` pytest suite + `release_gate.py` backed by containerized `pgvector/pgvector:pg18` + `postgresql-client-18` (`pg_dump`/`pg_restore`).
- **`windows-unit-smoke` (`windows-latest`):** Explicitly scopes to compilation, Windows wheel hash verification, `pip-audit`, `ruff`, and offline/security/exposure/agent pytest targets because GitHub `windows-latest` runners do not natively support Linux Docker service containers (`pgvector/pgvector:pg18`). Both jobs use identical root working directory rules (`working-directory: ./terra-trace`, `terra-trace/requirements.lock`).
