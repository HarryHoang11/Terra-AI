# Phase 19.8 — Task A & Task D: Cloud Build Path Remediation & Consolidation

**Authoritative File:** [D:\Terra_ai\cloudbuild.yaml](file:///D:/Terra_ai/cloudbuild.yaml)  
**Removed Duplicate (Preserved Copy Saved):** Deleted untracked `D:\Terra_ai\terra-trace\cloudbuild.yaml` (`SHA256: 010BEDC61D31C1CD0F60C1755010AA643FCBEC0D295A32E12392C782B9675C18`, byte-identical copy preserved in [preserved_nested_cloudbuild_yaml.txt](file:///D:/Terra_ai/terra-trace/reports/phase19/evidence/phase19_8/preserved_nested_cloudbuild_yaml.txt)).  
**Evidence Logs:** [03_git_index_and_cleanup_ops.txt](file:///D:/Terra_ai/terra-trace/reports/phase19/evidence/phase19_8/03_git_index_and_cleanup_ops.txt), [04_ci_cloudbuild_validation.txt](file:///D:/Terra_ai/terra-trace/reports/phase19/evidence/phase19_8/04_ci_cloudbuild_validation.txt)  
**Cloud Build Live Execution Status:** **NOT RUN** (`gcloud` & GCP Cloud Build workers unavailable locally; static YAML & filesystem path validation **PASS**).

---

## 1. Root Cause Fixed

When GCP Cloud Build triggers from GitHub (`HarryHoang11/Terra-AI.git`), `/workspace` mounts Git repository root (`D:\Terra_ai`), while application source, `Dockerfile`, `.dockerignore`, `requirements.lock`, `tests/`, and `deploy/terraform/staging/` live under `/workspace/terra-trace`. Both prior identical `cloudbuild.yaml` copies omitted `terra-trace` `dir:` settings and had an unquoted POSIX shell `pytest>=8.0.0` redirection hazard in Stage A3.

- **Root `cloudbuild.yaml` Updated:** Added explicit `dir: 'terra-trace'` on Stages `A1`, `A3`, `C1`, `C3`, `C4`, `D1`, `D2`, `E1`; updated Terraform `dir:` to `'terra-trace/deploy/terraform/staging'` on `B1`–`B3`; left `A2` (`git merge-base --is-ancestor`) at repo root `/workspace`; quoted `"pytest>=8.0.0" "pip-audit>=2.7.0"` in Stage A3; updated [terra-trace/README.md](file:///D:/Terra_ai/terra-trace/README.md) link to `../cloudbuild.yaml`.
- **Consolidation Check:** `git` and filesystem scan confirm `cloudbuild.yaml` at repo root is now the **only** active `cloudbuild.yaml` (`ON_DISK_CLOUDBUILD_FILES: ['cloudbuild.yaml']`).

---

## 2. Cloud Build Stage Path Consistency Matrix

*(Verified via `python scratch/phase19_8_verify_ci_cloudbuild.py` — `VALIDATION_ERRORS: 0`, Exit `0`)*

| Stage | Command | Working directory (`/workspace/...`) | Referenced path | Expected location | Result |
|---|---|---|---|---|---|
| `stage-a1-source-compilation` | `python -m compileall packages services apps tests benchmarks` | `terra-trace` | `packages`, `services`, `apps`, `tests`, `benchmarks` | `/workspace/terra-trace/{packages,services,apps,tests,benchmarks}` | **PASS (Path & Local Run)** |
| `stage-a2-git-provenance` | `git merge-base --is-ancestor ${_PROTECTED_BASELINE} HEAD` | `/workspace` (root) | `.git` history | `/workspace/.git` | **PASS (Path & Local Run)** |
| `stage-a3-unit-and-security-tests` | `pip install --require-hashes -r requirements.lock && pip install "pytest>=8.0.0" "pip-audit>=2.7.0" && pip_audit && pytest ...` | `terra-trace` | `requirements.lock`, `tests/security/`, 4 core test modules | `/workspace/terra-trace/requirements.lock` & test targets | **PASS (Path & Local Run)** *(Live Cloud Build: NOT RUN)* |
| `stage-b1-terraform-fmt` | `terraform fmt -check` | `terra-trace/deploy/terraform/staging` | `*.tf` | `/workspace/terra-trace/deploy/terraform/staging/` | **PASS (Path Only; Terraform CLI BLOCKED)** |
| `stage-b2-terraform-init` | `terraform init -backend=false` | `terra-trace/deploy/terraform/staging` | `versions.tf`, `main.tf` | `/workspace/terra-trace/deploy/terraform/staging/` | **PASS (Path Only; Terraform CLI BLOCKED)** |
| `stage-b3-terraform-validate` | `terraform validate` | `terra-trace/deploy/terraform/staging` | `main.tf`, `variables.tf`, `outputs.tf` | `/workspace/terra-trace/deploy/terraform/staging/` | **PASS (Path Only; Terraform CLI BLOCKED)** |
| `stage-c1-container-build` | `docker build -t ... -f Dockerfile .` | `terra-trace` | `Dockerfile`, `.dockerignore`, `requirements.lock`, `pyproject.toml`, `README.md`, `packages/`, `services/`, `apps/` | `/workspace/terra-trace/` build context | **PASS (Context Verified; Docker CLI BLOCKED)** |
| `stage-c2-verify-nonroot` | `docker run --rm ... id -u / id -g` (UID:GID 10001) | `/workspace` (Docker daemon) | Built image `${_CONTAINER_IMAGE}:${SHORT_SHA}` | Local Cloud Build Docker daemon | **BLOCKED Locally (Docker absent)** |
| `stage-c3-vulnerability-scan` | `trivy image --exit-code 1 --severity CRITICAL,HIGH --output trivy-staging-report.json ...` | `terra-trace` | `trivy-staging-report.json` | `/workspace/terra-trace/trivy-staging-report.json` | **BLOCKED Locally (Trivy absent)** |
| `stage-c4-sbom-generation` | `trivy image --format spdx-json --output sbom.spdx.json ...` | `terra-trace` | `sbom.spdx.json` | `/workspace/terra-trace/sbom.spdx.json` | **BLOCKED Locally (Trivy absent)** |
| `stage-d1-secrets-audit` | `grep -rn "AIzaSy" deploy/ apps/ packages/ services/` & `grep -rn "password.*=" deploy/` | `terra-trace` | `deploy/`, `apps/`, `packages/`, `services/` | `/workspace/terra-trace/{deploy,apps,packages,services}` | **PASS (Simulated Locally: 0 hits)** |
| `stage-d2-networking-and-scaling-audit` | `grep -q 'ipv4_enabled.*=.*false' deploy/terraform/staging/main.tf` & `DB_POOL_MAX` in `deploy/staging_service.yaml` | `terra-trace` | `deploy/terraform/staging/main.tf`, `deploy/staging_service.yaml` | `/workspace/terra-trace/deploy/...` | **PASS (Simulated Locally)** |
| `stage-e1-evidence-generation` | Python script writes `cloud_build_verification_summary.json` | `terra-trace` | `cloud_build_verification_summary.json` | `/workspace/terra-trace/cloud_build_verification_summary.json` | **NOT RUN (Cloud Build artifact)** |
