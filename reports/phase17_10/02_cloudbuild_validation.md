# Phase 17.10 — Cloud Build Validation Report

**Generated:** 2026-11-24T10:08:14.027714+00:00  
**Auditor:** Principal Cloud Architect & DevSecOps Engineer  
**Pipeline File:** `cloudbuild.yaml` (196 lines)  
**Configuration Status:** VERIFIED BY STATIC INSPECTION (EXECUTION UNEXECUTED)

---

## 1. Pipeline Overview & Architecture

The `cloudbuild.yaml` configuration defines a multi-stage, non-destructive verification pipeline intended for execution in Google Cloud Build. It guarantees that security and quality checks run in hermetic containers before any human approval gate.

### Stage Breakdown:
1. **Stage A — Source Compilation & Unit Tests:**
   - `stage-a1-source-compilation`: Runs `python -m compileall`.
   - `stage-a2-git-provenance`: Enforces `git merge-base HEAD ${_PROTECTED_BASELINE}`. Exits 1 if ancestry fails.
   - `stage-a3-unit-and-security-tests`: Executes pytest across security suites.
2. **Stage B — Terraform Validation:**
   - `stage-b1-terraform-fmt`: Runs `terraform fmt -check`.
   - `stage-b2-terraform-init`: Runs `terraform init -backend=false`.
   - `stage-b3-terraform-validate`: Runs `terraform validate`.
3. **Stage C — Container Security & Vulnerability Scanning:**
   - `stage-c1-container-build`: Builds image `asia-southeast1-docker.pkg.dev/${PROJECT_ID}/terra-trace-repo/terra-trace:${SHORT_SHA}`.
   - `stage-c2-verify-nonroot`: Runs container and checks `id -u` and `id -g`. Fails closed if not `10001:10001`.
   - `stage-c3-vulnerability-scan`: Runs `aquasec/trivy:latest` with `--exit-code 1 --severity CRITICAL`. Genuine failure gate.
   - `stage-c4-sbom-generation`: Generates SPDX JSON SBOM (`sbom.spdx.json`).
4. **Stage D — Secrets & Private Networking Audit:**
   - `stage-d1-secrets-audit`: Fails if exposed API keys (`AIzaSy`) or plaintext passwords are in source/deploy.
   - `stage-d2-networking-and-scaling-audit`: Enforces `ipv4_enabled = false` and `DB_POOL_MAX` in staging configs.
5. **Stage E — Evidence Generation:**
   - Produces `cloud_build_verification_summary.json`.

---

## 2. Failure Propagation & Exit Code Audit

| Stage | Command | Exit Code on Failure | Failure Propagation |
|---|---|---|---|
| Stage A2 | `git merge-base HEAD ${_PROTECTED_BASELINE} \|\| exit 1` | 1 | Halts build immediately |
| Stage A3 | `python -m pytest ...` | 1 | Halts build immediately |
| Stage B1-B3 | `terraform validate / fmt` | Non-zero | Halts build immediately |
| Stage C2 | `[ "$RUN_UID" != "10001" ] && exit 1` | 1 | Halts build immediately |
| Stage C3 | `trivy image --exit-code 1 --severity CRITICAL` | 1 | Halts build immediately |
| Stage D1 | `grep -rn "AIzaSy" ... && exit 1` | 1 | Halts build immediately |
| Stage D2 | `grep -q 'ipv4_enabled.*=.*false' ... \|\| exit 1` | 1 | Halts build immediately |

**Audit Finding:** All security checks use genuine exit code 1 gates. No failures are swallowed with `|| true` or passive warnings.

---

## 3. Billable Operations & Cloud Safety Boundary

- **Automatic Deployments:** NONE. No `terraform apply` or `gcloud run deploy`.
- **Artifact Registry Publishing:** NONE. No `images:` block in `cloudbuild.yaml`. Images built during CI are discarded unless explicitly pushed.
- **Cost Incurred:** $0.00. Pipeline was inspected statically; zero Cloud Build jobs were submitted to Google Cloud.

---

## 4. Compliance Phrasing
*Supports selected data-integrity controls relevant to US FDA 21 CFR Part 11 and EU GMP Annex 11.*
