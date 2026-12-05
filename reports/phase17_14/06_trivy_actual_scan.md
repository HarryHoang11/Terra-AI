# Phase 17.14 — Actual Trivy Scanning Report

**Date:** 2026-11-24 16:34:34 UTC  
**Auditor:** DevSecOps Lead  
**Host Toolchain Probe:** `Get-Command trivy`  
**Compliance Statement:** *Supports selected data-integrity controls relevant to US FDA 21 CFR Part 11 and EU GMP Annex 11.*

---

## 1. Availability Probe
- Command: `Get-Command trivy` / `shutil.which("trivy")`
- Result: `None`
- Status: **BLOCKED_HOST_TOOLCHAIN_ABSENT**

## 2. Audit Conclusion
Because Docker image building and Trivy CLI are unavailable locally, container vulnerability scanning cannot be executed on the Windows host.
The fail-closed gate is specified in `cloudbuild.yaml` Step C3:
```yaml
- name: 'aquasec/trivy:0.50.1'
  args: ['image', '--exit-code', '1', '--severity', 'CRITICAL,HIGH', '...']
```
This step will execute when Cloud Build is submitted in GCP.
