# Phase 17.13 — Dependency Locking & Supply Chain Hardening

**Generated:** 2026-11-24T15:08:42.674335+00:00  
**Auditor:** Python Supply Chain Security Specialist & DevSecOps Engineer  
**Locking Tool:** `pip-tools 7.7.0` (`pip-compile`)  
**Input:** `requirements.in`  
**Output:** `requirements.lock`

---

## 1. Lockfile Compilation Methodology

Floating minimum version constraints in `Dockerfile` and `requirements.in` were compiled into an immutable, SHA256 hash-pinned lockfile:

```powershell
pip-compile --generate-hashes --output-file=requirements.lock requirements.in
```

### 1.1 Locked Direct & Transitive Dependencies:
1. `annotated-types==0.8.0` (hash pinned)
2. `anyio==4.16.0` (hash pinned)
3. `certifi==2026.11.20` (hash pinned)
4. `click==8.5.1` (hash pinned)
5. `h11==0.16.0` (hash pinned)
6. `httpcore==1.0.9` (hash pinned)
7. `httpx==0.28.1` (hash pinned)
8. `idna==3.20` (hash pinned)
9. `psycopg[pool]==3.3.9` (hash pinned)
10. `psycopg-pool==3.3.3` (hash pinned)
11. `pydantic==2.14.4` (hash pinned)
12. `pydantic-core==2.50.5` (hash pinned)
13. `starlette==1.10.0` (hash pinned)
14. `typing-extensions==4.16.0` (hash pinned)
15. `typing-inspection==0.4.5` (hash pinned)
16. `tzdata==2026.6` (hash pinned)
17. `uvicorn==0.54.0` (hash pinned)

Every package has multiple cryptographic SHA256 hashes generated across wheel architectures and sdists, guaranteeing bit-for-bit reproducible installation.

---

## 2. Compliance Phrasing
*Supports selected data-integrity controls relevant to US FDA 21 CFR Part 11 and EU GMP Annex 11.*
