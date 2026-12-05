# Phase 19.7 — Docker & Cloud Build Context Alignment Audit

**Inspected Files:** `D:\Terra_ai\terra-trace\Dockerfile`, `D:\Terra_ai\terra-trace\.dockerignore`, `D:\Terra_ai\cloudbuild.yaml`, `D:\Terra_ai\terra-trace\cloudbuild.yaml`, `D:\Terra_ai\terra-trace\deploy\terraform\staging\*`, `D:\Terra_ai\terra-trace\pyproject.toml`, `D:\Terra_ai\terra-trace\requirements.lock`

---

## 1. File Locations & Required Context Analysis

| File | Exact Path Relative to Git Root (`D:\Terra_ai`) | Expected Execution Directory | Status Relative to Git Root CI |
|---|---|---|---|
| `Dockerfile` | `terra-trace/Dockerfile` | Assumes context = **`terra-trace/`** (`COPY requirements.lock .`, `COPY pyproject.toml README.md ./`, `COPY packages/ services/ apps/`) | **VALID** *only when Docker context argument is `terra-trace/`* |
| `.dockerignore` | `terra-trace/.dockerignore` (untracked) | Docker reads `.dockerignore` from **root of build context** (`terra-trace/`) | **VALID** *only when build context = `terra-trace/`* (ignored if context is `.`!) |
| `requirements.lock` & `pyproject.toml` | `terra-trace/requirements.lock`, `terra-trace/pyproject.toml` | Inside `terra-trace/` | Referenced cleanly by `Dockerfile` when context is `terra-trace/` |
| Terraform Config | `terra-trace/deploy/terraform/staging/*.tf` | `terra-trace/deploy/terraform/staging` | Referenced relative to `terra-trace/` |
| `cloudbuild.yaml` (x2 identical copies) | `cloudbuild.yaml` (`??`) AND `terra-trace/cloudbuild.yaml` (`??`) (`SHA256: 010BEDC61D...`) | Assumes CWD = **`terra-trace/`** | **CRITICAL MISMATCH with Repo Root `D:\Terra_ai`!** |

---

## 2. Cloud Build Root-Context Breakage Analysis (No Changes Applied Yet)

Google Cloud Build repository triggers connected to `HarryHoang11/Terra-AI.git` mount `/workspace` at **Git repository root (`D:\Terra_ai`)** regardless of whether trigger YAML path is `cloudbuild.yaml` or `terra-trace/cloudbuild.yaml`.

Examining current `cloudbuild.yaml` steps under `/workspace = D:\Terra_ai`:
- **Stage A1 (`compileall packages services apps tests benchmarks`):** **FAILS** — those directories sit inside `terra-trace/`, not at `/workspace` root!
- **Stage A2 (`git merge-base HEAD ...`):** Succeeds anywhere inside Git tree.
- **Stage A3 (`pip install ... -r requirements.lock && pytest tests/...`):** **FAILS** — `requirements.lock` and `tests/` sit inside `terra-trace/`, not `/workspace` root!
- **Stage B1–B3 (`dir: 'deploy/terraform/staging'`):** **FAILS** — real path from repo root is `terra-trace/deploy/terraform/staging`!
- **Stage C1 (`docker build -t ... -f Dockerfile .`):** **FAILS** — `Dockerfile` is `terra-trace/Dockerfile` and required build context `.` must be `terra-trace` (`dir: 'terra-trace'` or `-f terra-trace/Dockerfile terra-trace`)!
- **Stage D1–D2 (`grep ... deploy/ apps/...`, `deploy/staging_service.yaml`):** **FAILS** — files live under `terra-trace/deploy/`, `terra-trace/apps/`, etc.!

### Proposed Safe Cloud Build Fix (Documented Only — Pending Approval)
1. Retain ONE canonical `D:\Terra_ai\cloudbuild.yaml` at Git root (remove duplicate `terra-trace/cloudbuild.yaml` when approved).
2. Add `dir: 'terra-trace'` on Steps A1, A3, C1, D1, D2, E1 (while Stage C1 runs `docker build -t ... -f Dockerfile .` *inside* `dir: 'terra-trace'` so `.dockerignore` and `COPY` paths resolve cleanly!).
3. Update Stage B1–B3 `dir:` from `'deploy/terraform/staging'` to `'terra-trace/deploy/terraform/staging'`.
4. Leave Stage A2 (`git merge-base`) at repo root.
