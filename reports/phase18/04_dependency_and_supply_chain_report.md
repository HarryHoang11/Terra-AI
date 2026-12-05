# Phase 18.7 / 18.10 — Dependency & Software Supply Chain Security Report

**Compliance Alignment:** *Supports selected data-integrity controls relevant to US FDA 21 CFR Part 11 and EU GMP Annex 11.*

---

## 1. Dependency, Hash-Lock & Vulnerability Verification

| Check | Exact Command | Status | Exit Code | Evidence File |
|---|---|---|---|---|
| Dependency Tree Consistency | `python -m pip check` | **PASS** | `0` | `evidence/phase18_10_cli_checks.txt` (`No broken requirements found.`) |
| Known CVE Audit | `python -m pip_audit -r requirements.lock --format json --output reports/phase18/evidence/final_pip_audit.json` | **PASS** | `0` | `evidence/final_pip_audit.json` (`26` dependencies scanned, **`0` vulnerabilities**) |
| Hash-Pinned Wheel Verification | `python -m pip install --dry-run --ignore-installed --require-hashes -r requirements.lock` | **PASS** | `0` | `evidence/final_lock_dryrun.txt` (all `26` pinned packages validated with `--require-hashes`) |
| CycloneDX 1.4 SBOM License Enrichment | `python scratch/phase18_sbom_license_audit.py` | **PASS** | `0` | `cyclonedx-sbom.json` + `evidence/sbom_license_audit.json` (`26/26` verified, **`0` unknown**) |
| GitHub Actions CI Parity Fix | Updated `D:\Terra_ai\.github\workflows\ci.yml` & `D:\Terra_ai\terra-trace\.github\workflows\ci.yml` | **PASS (Static)** | N/A | Updated to Python `3.14`, `--require-hashes -r requirements.lock`, `pip_audit`, `ruff` |

---

## 2. SBOM License Breakdown (`26/26` Packages)

- **Permissive Licenses (`23` packages):** `MIT`, `MIT-0`, `MIT-CMU`, `BSD-3-Clause`, `Apache-2.0`, `Apache-2.0 OR BSD-3-Clause`, `MPL-2.0`, `PSF-2.0`.
- **Weak Copyleft (`3` PostgreSQL driver packages):** `psycopg` (`3.3.9`), `psycopg-binary` (`3.3.9`), `psycopg-pool` (`3.3.3`) under `LGPL-3.0-only` (dynamically linked via standard PyPI package import).
- **Baseline Closure:** Baseline Phase 18.0 had `0` licenses populated in `cyclonedx-sbom.json`; Phase 18 enriched `cyclonedx-sbom.json` directly from installed Python distribution metadata (`dist_metadata:License-Expression` / `License`), achieving **100% (`26/26`)** verified license coverage.

## 3. Interpretation & Remaining Limitations

- Python runtime supply chain is deterministically hash-pinned (`requirements.lock`) with zero known CVEs in PyPI/OSV coverage.
- **Limitation:** Host lacks `trivy` (`BLOCKED`), so Debian OS packages inside `python:3.14-slim` runtime image (`libpq5`, `curl`, `libc`) are not scanned locally and await Cloud Build Stage C3/C4 execution. Dev tools (`pytest`, `ruff`, `mypy`, `bandit`) are listed in `pyproject.toml [project.optional-dependencies].dev` rather than `requirements.lock` so runtime containers remain minimal.
