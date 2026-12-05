# Phase 18.0 — Initial Repository Audit (Baseline)

**Date:** 2026-11-25  
**Workspace:** `D:\Terra_ai\terra-trace` (Git toplevel: `D:\Terra_ai`)  
**Branch:** `main`  
**HEAD:** `ba2e223058bf5be705ae2fc2acc6827aec9d32f5`  
**Protected Baseline:** `363e99b27102d5a142a8241d2dc8033d59778b60` (`git merge-base --is-ancestor` exit code: `0`)

---

## 1. Git Integrity & Working Tree State

- **Execution Command:** `git rev-parse --show-toplevel && git branch --show-current && git rev-parse HEAD && git merge-base --is-ancestor 363e99b27102d5a142a8241d2dc8033d59778b60 HEAD`
- **Status:** **PASS** (Exit Code `0`)
- **Remote:** `origin -> https://github.com/HarryHoang11/Terra-AI.git`
- **Tags:** None
- **Recent Commit History (`git log --oneline -15`):**
  - `ba2e223 Continue`
  - `d44472f first commit`
  - `d55b57d Terra AI`
  - `363e99b chore: initial baseline before audit and security hardening`
- **Staged Changes:** None (`git diff --cached --stat` empty).
- **Unstaged Modified Tracked Files:**
  - 5 deleted `.tmp.driveupload/*` files
  - `terra-trace/Dockerfile` (modified in Phase 17.15)
  - 4 JSON report files (`phase17_2_5`, `phase17_2_6`, `phase3/release-gate-summary.json`, `terra-trace/reports/phase17_2_7`)
- **Untracked / Clutter Findings:**
  - **26 `.bak_phase17_*` backup files** located directly inside source directories (`packages/agents/`, `packages/orchestrator/`, `packages/providers/`, `packages/schemas/`, `services/retrieval/`, `services/verifier/`).
  - Duplicate root CI workflow (`D:\Terra_ai\.github\workflows\ci.yml` and `D:\Terra_ai\terra-trace\.github\workflows\ci.yml`) and duplicate `cloudbuild.yaml`.
  - `.env.local` remains excluded by `.gitignore` (`git status` confirms untracked and ignored).

## 2. Host Toolchain Availability Matrix

| Tool / Binary | Availability | Evidence / Path |
|---|---|---|
| Python | Available (`3.14.8`) | `C:\Users\Admin\AppData\Local\Python\pythoncore-3.14-64\python.exe` |
| pip / pip-tools | Available (`pip 26.3`, `pip-tools 7.7.0`) | PyPI modules installed |
| pytest | Available (`9.1.1`) | PyPI module installed |
| pip-audit | Available (`2.10.1`) | PyPI module installed |
| PostgreSQL 18.6 | Running (`127.0.0.1:2402`, `pgvector 0.8.6`) | Verified via live `psycopg 3.3.6` connection; `psql.exe` at `C:\Program Files\PostgreSQL\18\bin\psql.exe` |
| ruff / mypy / pyright | **BLOCKED (Not Installed)** | `Get-Command` / `importlib.util.find_spec` = missing |
| bandit / semgrep / coverage | **BLOCKED (Not Installed)** | `Get-Command` / `importlib.util.find_spec` = missing |
| docker / trivy / terraform / gcloud | **BLOCKED (Not Installed)** | `Get-Command` returned missing |

## 3. Codebase Scale

- **Total Source & Script Files Analyzed:** 110 Python files (36,291 lines), including **91 core modules** across `apps/`, `packages/`, `services/`, `training/` (**27,818 lines**) and 19 operational/benchmark scripts in `scripts/`.
- **Test Files:** 123 `.py` files (31,714 lines).
