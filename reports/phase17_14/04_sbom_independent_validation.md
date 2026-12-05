# Phase 17.14 — SBOM Independent Validation Report

**Date:** 2026-11-24 16:34:34 UTC  
**Auditor:** Software Supply Chain Specialist  
**Standard:** CycloneDX 1.4 JSON  
**Files:** `cyclonedx-sbom.json` (Phase 17.13) vs `regenerated_cyclonedx_sbom.json` (Phase 17.14)  
**Compliance Statement:** *Supports selected data-integrity controls relevant to US FDA 21 CFR Part 11 and EU GMP Annex 11.*

---

## 1. Independent Regeneration & Comparison

The SBOM was independently regenerated using `pip-audit --format cyclonedx-json -r requirements.lock`.

### Comparative Metrics:
- **Spec Version:** 1.4 (Both)
- **Component Count:** 17 components (Both)
- **Component Inventory Match:** 100% identical package names and versions.
- **Packages:** `annotated-types`, `anyio`, `certifi`, `click`, `h11`, `httpcore`, `httpx`, `idna`, `psycopg`, `psycopg-pool`, `pydantic`, `pydantic-core`, `starlette`, `typing-extensions`, `typing-inspection`, `tzdata`, `uvicorn`.
- **Serial Number Comparison:**
  - Phase 17.13: `urn:uuid:0f2a2b1e-d50d-41c6-aab4-589c9ad326f6`
  - Phase 17.14: `urn:uuid:df691907-7f88-47cc-b2a2-0bc3dd529559`
  - Variance is expected and compliant with CycloneDX UUID generation.

### Scope Warning:
This SBOM describes ONLY the 17 Python packages in `requirements.lock`. It does not represent a complete deployable container image.
