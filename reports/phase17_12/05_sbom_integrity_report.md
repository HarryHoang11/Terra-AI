# Phase 17.12 — Software Bill of Materials (SBOM) Integrity Report

**Generated:** 2026-11-24T14:23:27.636970+00:00  
**Auditor:** Software Supply Chain Security Specialist  
**Standard:** SPDX 2.3 JSON (ISO/IEC 5962:2021)  
**Status:** CI SPECIFICATION VERIFIED (LOCAL GENERATION BLOCKED ON CLI)

---

## 1. SBOM Specification & Traceability

In `cloudbuild.yaml`, Stage C4 mandates automated SBOM generation for every container build:

```yaml
- name: 'aquasec/trivy:latest'
  id: 'stage-c4-sbom-generation'
  args:
    - 'image'
    - '--format'
    - 'spdx-json'
    - '--output'
    - 'sbom.spdx.json'
    - '${_CONTAINER_IMAGE}:${SHORT_SHA}'
```

### Requirements for Compliance:
1. **Package Identifiers:** Standardized Package URLs (PURL) for all Debian deb packages and PyPI wheels.
2. **Cryptographic Hashes:** SHA256 checksums for each installed package file.
3. **Licensing Information:** Declared and concluded SPDX license identifiers.
4. **Build Association:** Pinned to `${SHORT_SHA}` commit hash.

---

## 2. Compliance Phrasing
*Supports selected data-integrity controls relevant to US FDA 21 CFR Part 11 and EU GMP Annex 11.*
