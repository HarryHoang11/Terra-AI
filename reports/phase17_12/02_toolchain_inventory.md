# Phase 17.12 — Toolchain Readiness & Environment Inventory

**Generated:** 2026-11-24T14:23:27.636970+00:00  
**Auditor:** DevSecOps Lead & Software Supply Chain Specialist  
**Host Platform:** Windows 11 Build 26300 (AMD64)

---

## 1. Toolchain Audit Matrix

| Binary / Capability | Path / Version on Host | Status | Installation & CI Strategy |
|---|---|---|---|
| **Python** | 3.14.8 (`pythoncore-3.14-64`) | **AVAILABLE** | Pinned enterprise interpreter |
| **Git** | 2.56.0.windows.2 | **AVAILABLE** | Pinned enterprise VCS |
| **psycopg** | 3.3.6 (with pool 3.3.3) | **AVAILABLE** | Pinned database driver |
| **PostgreSQL** | 18.6 (Port 2402) | **AVAILABLE** | Local isolated test database |
| **pgvector** | 0.8.6 | **AVAILABLE** | Native vector extension active |
| **Docker Engine** | Not found in PATH | **NOT_FOUND** | Run in Cloud Build Stage C or install Docker Desktop |
| **Docker CLI** | Not found in PATH | **NOT_FOUND** | Run in Cloud Build Stage C or install Docker Desktop |
| **Trivy CLI** | Not found in PATH | **NOT_FOUND** | Provided in CI by `aquasec/trivy:latest` |
| **Terraform CLI** | Not found in PATH | **NOT_FOUND** | Provided in CI by `hashicorp/terraform:1.5.7` |
| **Google Cloud SDK**| Not found in PATH | **NOT_FOUND** | Provided in CI by `gcr.io/cloud-builders/gcloud` |

---

## 2. Documented Remediation & Verification Plan

In strict conformance with Phase 17.12 safety rules:
- **No untrusted binaries were downloaded or executed during this audit.**
- **Local Toolchain Installation Plan for Developers:**
  1. *Docker:* Install Docker Desktop for Windows with WSL2 engine integration.
  2. *Terraform:* Download verified official binary from `releases.hashicorp.com/terraform/1.5.7/` with SHA256 checksum verification.
  3. *Trivy:* Download signed release from `github.com/aquasecurity/trivy/releases`.
  4. *Google Cloud SDK:* Install via official Google Cloud installer.
- **Cloud Build Delegation Strategy:**
  In the official CI/CD pipeline (`cloudbuild.yaml`), every missing tool is natively supplied via official container images, ensuring clean-room isolation across all developer environments.

---

## 3. Compliance Phrasing
*Supports selected data-integrity controls relevant to US FDA 21 CFR Part 11 and EU GMP Annex 11.*
