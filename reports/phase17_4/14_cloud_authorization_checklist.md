# PHASE 17.4 — 14. CLOUD DEPLOYMENT AUTHORIZATION CHECKLIST

**Project:** Terra AI / Terra Trace  
**Auditor:** Principal Cloud Architect & Release Manager  
**Date:** 2026-11-23  
**Target Environment:** Google Cloud Platform (Region: `asia-southeast1`)

---

## 1. Pre-Deployment Prerequisite Gates

Before any paid GCP resource is provisioned, the following gates must be formally checked off:

- [ ] **Gate 1: Owner Written Authorization**
  - Explicit written confirmation to incur Google Cloud charges under the designated monthly budget ($212.16 / month for Standard Staging).
- [ ] **Gate 2: Project & Billing Designation**
  - Designated Google Cloud Project ID (e.g. `terra-trace-staging`).
  - Active Google Cloud Billing Account linked to the project.
- [ ] **Gate 3: Environment Credentials**
  - Authenticated gcloud CLI session or CI/CD deployment service account key with `roles/run.admin`, `roles/sql.admin`, and `roles/secretmanager.admin`.
- [ ] **Gate 4: Secret Manager Credentials Injection**
  - Database password secret: `terra-trace-staging-db-url`
  - Google Gemini API key secret: `terra-trace-gemini-api-key`
  - Staging authentication tokens secret: `terra-trace-staging-api-tokens`
- [ ] **Gate 5: Database Migration Bootstrap**
  - Initialization of PostgreSQL 18 instance with `uuid-ossp`, `pgcrypto`, and `vector` extensions.
  - Creation of `audit_log_entries` append-only ledger and immutability triggers.

---

## 2. Immediate Post-Authorization Execution Steps

Once Gates 1 through 5 are satisfied:
```bash
# Step 1: Enable Cloud APIs
gcloud services enable run.googleapis.com sqladmin.googleapis.com secretmanager.googleapis.com \
  artifactregistry.googleapis.com vpcaccess.googleapis.com compute.googleapis.com

# Step 2: Create Cloud SQL Instance
gcloud sql instances create terra-trace-staging-pg18 \
  --database-version=POSTGRES_18 \
  --tier=db-custom-2-7680 \
  --region=asia-southeast1 \
  --availability-type=REGIONAL \
  --storage-type=SSD \
  --storage-size=50GB \
  --storage-auto-increase \
  --backup-start-time=02:00 \
  --enable-point-in-time-recovery

# Step 3: Build & Deploy Container to Cloud Run
gcloud builds submit --tag asia-southeast1-docker.pkg.dev/PROJECT_ID/terra-trace-repo/terra-trace:staging-v0.1.0
gcloud run services replace deploy/staging_service.yaml

# Step 4: Run Live Synthetic Smoke Tests
curl -f https://<cloud-run-url>/health/live
curl -f https://<cloud-run-url>/health/ready
curl -f -X POST https://<cloud-run-url>/api/v1/verify -H "Authorization: Bearer <token>" -d '{"query": "LOT-E2E-1"}'
```
