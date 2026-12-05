# Phase 19.8 — Pre-Execution Remediation Plan

**Authoritative Git Root:** `D:\Terra_ai`  
**Project Root:** `D:\Terra_ai\terra-trace`  
**Branch:** `main`  
**Verified Starting HEAD:** `ba2e223058bf5be705ae2fc2acc6827aec9d32f5` (`ANCESTOR_EXIT: 0`, `STAGED_COUNT: 0`)

---

## 1. Exact Planned Modifications & Rationale

| Target Path | Planned Action | Detailed Rationale & Safety Check |
|---|---|---|
| `D:\Terra_ai\cloudbuild.yaml` | **Modify** | Authoritative Cloud Build file executed from Git root `/workspace`. Fix Step `dir:` paths (`dir: 'terra-trace'` on A1, A3, C1, C3, C4, D1, D2, E1; `dir: 'terra-trace/deploy/terraform/staging'` on B1–B3; keep A2 at root `/workspace`), and quote `pip install ... "pytest>=8.0.0" "pip-audit>=2.7.0"` in Stage A3 to fix unquoted `sh` `>` redirection hazard. |
| `D:\Terra_ai\terra-trace\cloudbuild.yaml` | **Remove after snapshot** | Byte-identical (`SHA256: 010BEDC61D...`) untracked duplicate. Snapshot saved to `reports/phase19/evidence/phase19_8/preserved_nested_cloudbuild_yaml.txt` first; zero scripts/tests execute it directly. |
| `D:\Terra_ai\terra-trace\README.md` | **Modify line 78 link** | Update `[Container & IaC Verification Pipeline](cloudbuild.yaml)` -> `(../cloudbuild.yaml)` so link stays valid after consolidation. |
| `D:\Terra_ai\terra-trace\.github\workflows\ci.yml` | **Remove (`git rm`) after snapshot** | Byte-identical (`SHA256: FA58F5832F...`) duplicate ignored by GitHub Actions. Diff/snapshot preserved in `evidence/phase19_8/` before narrowly scoped `git rm -- terra-trace/.github/workflows/ci.yml`. Authoritative `D:\Terra_ai\.github\workflows\ci.yml` remains active. |
| `D:\Terra_ai\.gitignore` | **Modify** | Add narrowly justified root-anchored ignores: `/.tmp.driveupload/`, `/.tmp.drivedownload/`, `/.venv/`, `venv/`, `*_venv*/`, `venv_*/`, `terra-trace/temp_test_keystore.*`, `*.enc`, `*.salt`, `terra-trace/terra-trace/`, `terra-trace/scratch/`, `/reports/phase17_*`, `!/reports/phase17_2_7/`, `!/reports/phase17_2_8/`. *(Prevents accidental commit of local venvs, encrypted keystores, Drive sync caches, recursive benchmark outputs, and duplicate root Phase 17 report mirrors while keeping `terra-trace/reports/` fully trackable).* |
| `terra-trace/temp_test_keystore.enc`, `terra-trace/temp_test_keystore.salt` | **Untrack (`git rm --cached`)** | Tracked `0`-ref local dev keystore/salt (`1,645` B & `16` B); untrack from Git index while **preserving files on disk** cleanly. |
| `.tmp.driveupload/313139`, `313171`, `313185`, `313203`, `313213` | **Untrack (`git rm --cached`)** | Deleted baseline Google Drive temp sync files still in Git index; untrack cleanly without touching disk folder. |
| `terra-trace/terra-trace/reports/phase17_2_7/rag_benchmark_100_results.json` | **Untrack (`git rm --cached`)** | Generated dynamically on `pytest` run via `benchmarks/phase17_2_7/rag_benchmark_100.py:345` when run from `terra-trace/`; untrack from Git index & ignore `terra-trace/terra-trace/` while preserving local file cleanly. |
| Pre-existing `phase17_2_5`, `phase17_2_6` benchmark JSONs & `D:\Terra_ai\reports\phase17_*` | **Preserve Untouched** | Pre-existing dirty baseline benchmark JSONs and local duplicate root report dirs remain preserved on disk without deletion. |

## 2. Explicit Prohibitions Respected
- No commit, no push, no `git reset`, no `git clean`, no history rewrite, no `git add .`, no secret printing, no cloud provisioning, no DB changes.
