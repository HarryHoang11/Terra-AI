# Phase 19.7 — Final Decision & Safe Pre-Commit Remediation Plan

**Authoritative Git Root:** `D:\Terra_ai` (`main` @ `ba2e223058bf5be705ae2fc2acc6827aec9d32f5`)  
**Protected Baseline:** `363e99b27102d5a142a8241d2dc8033d59778b60` (`Exit 0` linear ancestor)  
**Git Status Changes Made During Phase 19.7:** Zero commits, zero staging, zero deletions, zero rewrites.

---

## FINAL DECISION: **REPOSITORY STRUCTURE VERIFIED WITH REMEDIATION REQUIRED**

### Why This Decision Applies
1. **Repository Boundary Is Unambiguous (Option D):** `D:\Terra_ai` is the sole authoritative `.git` repository root enclosing `terra-trace/` as its single project directory (`0` nested `.git` directories, `0` submodules). `D:\Terra_ai\.github\workflows\ci.yml` is the sole workflow recognized by GitHub Actions, and `D:\Terra_ai\terra-trace` is the required Docker build context.
2. **Concrete Configuration & Index Remediations Are Required Before Commit / Cloud Build:**
   - **Blocker 1 (`cloudbuild.yaml` root path failure):** Both `D:\Terra_ai\cloudbuild.yaml` and duplicate `D:\Terra_ai\terra-trace\cloudbuild.yaml` assume CWD is `terra-trace/` rather than Git root `D:\Terra_ai`. Running either via a GitHub-triggered Cloud Build job (`workingDir = repo root`) will fail at Stages A1, A3, B1–B3, C1, D1, D2.
   - **Blocker 2 (Duplicate tracked workflow):** `terra-trace/.github/workflows/ci.yml` is tracked in Git alongside authoritative `.github/workflows/ci.yml`, risking confusion and drift.
   - **Blocker 3 (Repository clutter & index hygiene):** `.tmp.driveupload/` (5 tracked + 5 untracked sync artifacts), `terra-trace/temp_test_keystore.enc` & `.salt` (tracked temp keystores), `terra-trace/terra-trace/reports/...` (double-nested tracked folder), duplicate root `reports/phase17_*` untracked copies, and `terra-trace/scratch/` (containing local `.venv`s) must be excluded from any commit or cleaned up explicitly with owner consent. Also `D:\Terra_ai\.gitignore` should be strengthened (`*.enc`, `*.salt`, `.venv/`, `venv_*/`, `.tmp.drive*/`, `scratch/venv*/`).
   - **Finding 4 (Legacy Phase 17 test loopback URI literals):** `43` lines in legacy Phase 17 tests/benchmarks/reports embed a 5-character loopback PostgreSQL fallback password (absent from all Phase 18–19 code and core `apps/`/`packages/`/`services/`).

---

## Exact Safe Remediation Sequence (Awaiting Explicit Owner Approval)

Do **not** run `git add .`. After owner approval:

1. **Fix `cloudbuild.yaml` at Repo Root (`D:\Terra_ai\cloudbuild.yaml`):**
   - Set `dir: 'terra-trace'` on Steps A1, A3, C1, D1, D2, E1.
   - Set `dir: 'terra-trace/deploy/terraform/staging'` on Steps B1–B3.
   - Remove redundant `terra-trace/cloudbuild.yaml`.
2. **Consolidate GitHub Actions Workflow:**
   - Keep `D:\Terra_ai\.github\workflows\ci.yml`; run `git rm terra-trace/.github/workflows/ci.yml`.
3. **Clean Tracked Index Clutter & Harden `.gitignore`:**
   - Update `D:\Terra_ai\.gitignore` to ignore `.venv/`, `.tmp.driveupload/`, `.tmp.drivedownload/`, `scratch/venv*/`, `scratch/test_venv*/`, `scratch/dr_p18_test/`, `temp_test_keystore.*`, `*.enc`, `*.salt`.
   - Remove accidental tracked artifacts from index (`git rm --cached terra-trace/temp_test_keystore.enc terra-trace/temp_test_keystore.salt`, resolve `.tmp.driveupload/*` and double-nested `terra-trace/terra-trace/`).
4. **Stage Explicitly & Re-Verify:**
   - Stage only curated Terra Trace paths (`terra-trace/apps/`, `packages/`, `services/`, `db/`, `architecture/`, `docs/`, `deploy/`, `tests/`, `requirements.*`, `Dockerfile`, `.dockerignore`, `.github/workflows/ci.yml`, `cloudbuild.yaml`, `.gitignore`, `terra-trace/reports/phase18..19/`).
   - Verify `git diff --cached --stat` and `git status`, then commit/push when authorized to kick off live GitHub Actions CI & Cloud Build verification.
