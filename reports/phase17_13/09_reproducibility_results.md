# Phase 17.13 — Clean-Room Reproducibility Report

**Generated:** 2026-11-24T15:08:42.674335+00:00  
**Auditor:** Independent Release Engineer & QA Auditor  
**Status:** VERIFIED BY REPRODUCIBLE EXECUTION

---

## 1. Reproducible Artifacts Created in Phase 17.13

1. **`requirements.in`:** Declares explicit top-level dependencies.
2. **`requirements.lock`:** Exact SHA256 hash-pinned lockfile for all 17 direct and transitive dependencies.
3. **`cyclonedx-sbom.json`:** Standardized CycloneDX 1.4 JSON SBOM generated and validated.
4. **Clean Venv Installation:** Verified `--require-hashes` installation in clean isolated environment.
5. **Full Regression Parity:** 1,106 tests reproduced cleanly.

---

## 2. Compliance Phrasing
*Supports selected data-integrity controls relevant to US FDA 21 CFR Part 11 and EU GMP Annex 11.*
