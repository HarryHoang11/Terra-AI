# Phase 19.7 — GitHub Actions Workflow Location & Recognition Audit

**Evidence Log:** [05_tracked_and_workflow_discovery.txt](file:///D:/Terra_ai/terra-trace/reports/phase19/evidence/repository_boundary/05_tracked_and_workflow_discovery.txt), [06_root_and_hygiene_checks.txt](file:///D:/Terra_ai/terra-trace/reports/phase19/evidence/repository_boundary/06_root_and_hygiene_checks.txt)

---

## 1. Workflow Inventory Across Workspace

Searching all directories under `D:\Terra_ai` (excluding `.git/`) found **exactly 2** workflow definitions (`SHA-256: FA58F5832F41B9E2446AF443ED00CD8E9046D835CBCB2F27B3194EA0D8A15871` — currently byte-identical):

| Attribute | Workflow 1: `D:\Terra_ai\.github\workflows\ci.yml` | Workflow 2: `D:\Terra_ai\terra-trace\.github\workflows\ci.yml` |
|---|---|---|
| **GitHub Actions Recognition** | **AUTHORITATIVE (Recognized & Executed by GitHub)** | **IGNORED by GitHub Actions** (not at repo root `.github/workflows/`) |
| **Git Tracked (`git ls-files`)?** | Yes (`M`) | Yes (`M`) |
| **Triggers** | `push` / `pull_request` (`main`, `master`), `workflow_dispatch` | Same (never triggered automatically) |
| **Permissions & PR Concurrency** | `contents: read`; PR `cancel-in-progress: true` | Same |
| **Working Directory** | `./terra-trace` (relative to repo root `D:\Terra_ai` — **VALID**) | `./terra-trace` (would FAIL if `terra-trace/` were ever a standalone repo root!) |
| **Python Matrix** | `"3.14"` (`ubuntu-latest` full gate, `windows-latest` unit smoke) | Same |
| **Dependency Lock Path** | `terra-trace/requirements.lock` (`--require-hashes`, cache path valid from root) | Same (`terra-trace/` prefix breaks standalone root assumption) |
| **DB Service (`ubuntu-latest`)** | `pgvector/pgvector:pg18` on `5432` + `postgresql-client-18` + `SchemaMigrator` + `TERRA_TEST_DB_URL` | Same |
| **Test Commands** | `pytest -v` + `python scripts/release_gate.py` (Ubuntu); offline/security smoke suite (Windows) | Same |
| **Docker Build / Cloud Build** | None (delegated to Cloud Build / manual gate) | None |
| **Artifact Path** | `terra-trace/reports/phase3/release-gate-summary.json` (`retention-days: 30`) | Same |
| **Secret References** | Zero `${{ secrets.* }}` referenced; ephemeral `ci_ephemeral_postgres_pw` bound strictly to localhost test container | Same |

---

## 2. Conflict Assessment & Recommendation

- **`terra-trace/.github/workflows/ci.yml` creates false ambiguity:** Developers browsing `terra-trace/` see `.github/workflows/ci.yml` and notice `working-directory: ./terra-trace`, which paradoxically references a child `terra-trace/` path from inside `terra-trace/`. If `terra-trace/` is ever split out or copied alone, Workflow 2 would fail immediately; while inside `D:\Terra_ai`, GitHub never runs it anyway, creating silent drift risk.
- **Proposed Remediation (Wait for Owner Approval):** Preserve **`D:\Terra_ai\.github\workflows\ci.yml`** as the single authoritative workflow and remove the redundant tracked `terra-trace/.github/workflows/ci.yml` via `git rm` when authorized (preserved untouched in Phase 19.7 per non-deletion rules).
