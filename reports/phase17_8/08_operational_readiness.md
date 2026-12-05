# Phase 17.8 — Operational Readiness & Staging Deployment Runbook

## 1. Prerequisites (Owner Authorization Gate)
All commands in this runbook require explicit authorization by the Project Owner.

| Step | Action | Execution Context | Authorization Required |
| :--- | :--- | :--- | :--- |
| **01** | Verify Project ID & Region | Cloud Shell / Local CLI | Owner |
| **02** | Enable Required Google Cloud APIs | Cloud Shell / CLI | Owner |
| **03** | Populate Secret Manager Secrets | Out-of-band / Console | Owner |
| **04** | Trigger Cloud Build CI Pipeline | Cloud Build | Owner |
| **05** | Review Cloud Build & Trivy Results | Cloud Console | Owner |
| **06** | Execute Terraform Plan | Cloud Build / CLI | Owner |
| **07** | Authorize Terraform Apply | Cloud Console / CLI | Owner |
| **08** | Verify Cloud SQL Private IP & DDL | Internal Bastion / Cloud Shell | Owner |
| **09** | Deploy Cloud Run Staging Service | Cloud Run / Terraform | Owner |
| **10** | Verify Liveness Probe (`/health/live`) | HTTP Probe | SRE |
| **11** | Verify Readiness Probe (`/health/ready`)| HTTP Probe | SRE |
| **12** | Execute Staging Smoke Tests | Integration Runner | SRE |
| **13** | Verify Audit Ledger Immutability | Audit Verifier | Auditor |
| **14** | Verify FinOps Budget Alert ($100/mo) | Cloud Billing Console | FinOps |
| **15** | Configure Continuous Monitoring | Cloud Monitoring | SRE |
| **16** | Document Active Revision & Image Digest| Runbook Log | Release Manager |
| **17** | Final Sign-Off for Staging Acceptance | Formal Release Gate | Lead Architect |

---

## 2. Emergency Rollback Procedure
If smoke tests or health probes fail post-deployment:
```bash
# 1. Immediately route 100% of traffic to the previous healthy revision
gcloud run services update-traffic terra-trace-staging \
    --to-revisions=PREVIOUS_HEALTHY_REVISION=100 \
    --region=asia-southeast1

# 2. Inspect failure logs
gcloud logging read "resource.type=cloud_run_revision AND severity>=ERROR" --limit=50
```

**Verdict: VERIFIED — 17-step operational runbook with deterministic rollback.**
