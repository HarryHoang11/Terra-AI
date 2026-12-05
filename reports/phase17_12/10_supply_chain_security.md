# Phase 17.12 — Software Supply Chain Security Report

**Generated:** 2026-11-24T14:23:27.636970+00:00  
**Auditor:** Software Supply Chain Security Specialist & DevSecOps Lead  
**Scope:** Dependencies, Base Images, Lockfiles, and Pinning Strategy

---

## 1. Supply Chain Findings

1. **Python Dependencies:**
   - In `Dockerfile`: dependencies are specified with floating minimum constraints (`pydantic>=2.0.0`, `psycopg[pool]>=3.2.0`, `starlette>=0.37.0`, `uvicorn>=0.30.0`, `httpx>=0.27.0`, `anyio>=4.0.0`).
   - *Risk:* Floating constraints allow upstream minor or patch releases to introduce behavioral changes or supply-chain vulnerabilities without developer intervention.
2. **Base Image Mutable Tags:**
   - In `Dockerfile`: `FROM python:3.14-slim AS builder` and `FROM python:3.14-slim AS runtime`.
   - *Risk:* `python:3.14-slim` is updated on Docker Hub over time as Debian packages update.
3. **CI Image Tags:**
   - In `cloudbuild.yaml`: `aquasec/trivy:latest` uses `:latest`.
   - In `cloudbuild.yaml`: `hashicorp/terraform:1.5.7` is pinned to an explicit semver tag.

---

## 2. Enterprise Hardening Strategy

1. **Generate Hash-Pinned Lockfile:**
   Generate `requirements.lock` using `pip-compile --generate-hashes` and install via `pip install --no-cache-dir --require-hashes -r requirements.lock`.
2. **Digest-Pin Base Images:**
   Update `Dockerfile` to pin base images by SHA256 digest:
   `FROM python:3.14-slim@sha256:d8b... AS builder`.
3. **Pin CI Images:**
   Update `cloudbuild.yaml` to pin Trivy to an exact immutable release:
   `name: 'aquasec/trivy:0.50.0'`.

---

## 3. Compliance Phrasing
*Supports selected data-integrity controls relevant to US FDA 21 CFR Part 11 and EU GMP Annex 11.*
