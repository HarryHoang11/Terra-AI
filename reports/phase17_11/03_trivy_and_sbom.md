# Phase 17.11 — Trivy Vulnerability Scanning & SBOM Audit

**Generated:** 2026-11-24T13:27:40.016749+00:00  
**Auditor:** DevSecOps Specialist & Security Auditor  
**Tools Evaluated:** Aqua Security Trivy, Anchore Syft  
**Status:** STATIC POLICY VERIFIED (EXECUTION GATED ON CLOUD BUILD)

---

## 1. Host Tooling Status

- **Trivy Binary:** Not installed on host.
- **Syft Binary:** Not installed on host.
- **Audit Decision:** In adherence to strict evidentiary standards, vulnerability scan counts and SBOM files were NOT fabricated.

---

## 2. Automated Pipeline Specification

In `cloudbuild.yaml`, Stages C3 and C4 specify automated scanning:

```yaml
- name: 'aquasec/trivy:latest'
  id: 'stage-c3-vulnerability-scan'
  args:
    - 'image'
    - '--exit-code'
    - '1'
    - '--severity'
    - 'CRITICAL'
    - '--format'
    - 'json'
    - '--output'
    - 'trivy-staging-report.json'
    - '${_CONTAINER_IMAGE}:${SHORT_SHA}'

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

### Policy Controls:
- **Fail-Closed Threshold:** Any CRITICAL CVE halts the build with exit code 1.
- **SBOM Format:** Machine-readable SPDX 2.3 JSON specification detailing package provenance, licenses, and checksums.

---

## 3. Compliance Phrasing
*Supports selected data-integrity controls relevant to US FDA 21 CFR Part 11 and EU GMP Annex 11.*
