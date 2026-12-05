# Phase 19.7 — Git Security & Repository Hygiene Audit

**Evidence Logs:** [04_git_status_ignored.txt](file:///D:/Terra_ai/terra-trace/reports/phase19/evidence/repository_boundary/04_git_status_ignored.txt), [06_root_and_hygiene_checks.txt](file:///D:/Terra_ai/terra-trace/reports/phase19/evidence/repository_boundary/06_root_and_hygiene_checks.txt), [07_redacted_secret_triage.txt](file:///D:/Terra_ai/terra-trace/reports/phase19/evidence/repository_boundary/07_redacted_secret_triage.txt)

---

## 1. Security & Hygiene Verification Matrix

| Security Check | Empirical Observation | Status |
|---|---|---|
| **No `.env` secrets tracked** | `git ls-files` matches ONLY `terra-trace/.env.example` (template placeholder `YOUR_PASSWORD`). Real `.env.local` (`76 B`) is strictly ignored (`!! terra-trace/.env.local`). | **PASS** |
| **No private keys / SA credentials tracked** | `git ls-files` contains zero `.pem`, `.key`, service-account JSON, or OAuth token files. Only `certifi/cacert.pem` exists inside untracked local virtualenvs. | **PASS** |
| **No database dumps committed** | `terra-trace/backups/terra_ai_test_20261025_103912Z_f8277c0d.dump` (`4,096 B`) is strictly ignored (`!! terra-trace/backups/`, `*.dump` in `.gitignore`). | **PASS** |
| **No virtual environments tracked** | `.venv/`, `terra-trace/scratch/test_venv_p15/`, `terra-trace/scratch/venv_phase17_14/` are untracked & ignored via their internal `.gitignore` files (`!!`). *(Hardening recommendation: add explicit rules in root `D:\Terra_ai\.gitignore` so virtualenv folders don't rely on self-`.gitignore` behavior).* | **PASS (Improvement Recommended)** |
| **Clean keystore / temp artifact hygiene** | **FINDING:** `terra-trace/temp_test_keystore.enc` (`1,645 B`) and `terra-trace/temp_test_keystore.salt` (`16 B`) ARE **tracked in Git** (`git ls-files`); `.tmp.driveupload/` (`5` files) is ALSO tracked in Git; `terra-trace/terra-trace/reports/phase17_2_7/...` is a tracked nested typo folder. | **REMEDIATION REQUIRED** |
| **Hardcoded credentials in code/reports** | Zero live API keys (`AIzaSy...`), zero GitHub PATs (`ghp_`), and zero RSA private keys found. **FINDING:** `43` lines in **legacy Phase 17** tests, benchmarks, and old reports (`tests/phase17_2_17..17_7`, `benchmarks/phase17_*`, `reports/phase17_*`) embed a hardcoded 5-character loopback PostgreSQL fallback string (`postgresql://postgres:<5-char>@127.0.0.1:2402/terra_ai_test`). Phase 18/19 modules have zero hardcoded passwords (`get_test_database_url()` + `.env.local`). Secret characters suppressed per redaction rules. | **FINDING (Legacy Tests/Reports Only)** |
| **CI workflow secret & permission hygiene** | `.github/workflows/ci.yml` enforces `permissions: contents: read`, zero workflow secret echoing, and non-sensitive localhost container password `ci_ephemeral_postgres_pw`. | **PASS** |
