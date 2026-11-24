# Phase 17.6 — Cloud Staging Deployment Runbook

## 1. Scope & Execution Principles
This Runbook defines the step-by-step procedure for deploying Terra Trace to Google Cloud Staging (`asia-southeast1`).

> [!CAUTION]
> **STRICT COMPLIANCE NOTICE:** No command that incurs Google Cloud billing or creates paid cloud resources may be executed without signed authorization from the human project owner. All provisioning steps below are documented for review and operator execution.

---

## 2. 17-Step Staging Deployment Procedure

```mermaid
flowchart TD
    S1[1. Prerequisites & GCP Login] --> S2[2. Project Selection]
    S2 --> S3[3. Human Billing Approval Gate]
    S3 --> S4[4. Enable Required APIs]
    S4 --> S5[5. Create Service Accounts]
    S5 --> S6[6. Configure Least-Privilege IAM]
    S6 --> S7[7. Populate Secret Manager]
    S7 --> S8[8. Provision Cloud SQL PostgreSQL 18]
    S8 --> S9[9. Configure Serverless VPC Connector]
    S9 --> S10[10. Build & Push Container Image]
    S10 --> S11[11. Deploy Cloud Run Service]
    S11 --> S12[12. Health Probes Verification]
    S12 --> S13[13. End-to-End Lot Verification]
    S13 --> S14[14. Cloud Monitoring & Alerting]
    S14 --> S15[15. Cost & Budget Alerts Setup]
    S15 --> S16[16. Rollback Procedure]
    S16 --> S17[17. Staging Teardown & Cleanup]
```

### Step 1: Prerequisites Verification
- Operator workstation must have `gcloud` CLI `>= 480.0.0` and `terraform` `>= 1.5.0`.
- Verify authenticated identity:
  ```bash
  gcloud auth list
  ```

### Step 2: Google Cloud Project Selection
- Set the designated project context:
  ```bash
  gcloud config set project <PROJECT_ID>
  ```

### Step 3: Explicit Human Billing Approval [HUMAN APPROVAL REQUIRED]
- **ACTION:** Verify project owner signature on Phase 17.6 Authorization Package.
- Confirm billing account attachment:
  ```bash
  gcloud billing projects describe <PROJECT_ID>
  ```

### Step 4: Enable Required Google Cloud APIs [BILLING EVENT]
- Enable core services:
  ```bash
  gcloud services enable \
    run.googleapis.com \
    sqladmin.googleapis.com \
    secretmanager.googleapis.com \
    artifactregistry.googleapis.com \
    vpcaccess.googleapis.com \
    cloudbuild.googleapis.com
  ```

### Step 5: Service Account Setup
- Create dedicated runtime service account:
  ```bash
  gcloud iam service-accounts create terra-trace-staging-sa \
    --display-name="Terra Trace Staging Application Service Account"
  ```

### Step 6: IAM Configuration (Least Privilege)
- Bind runtime permissions:
  ```bash
  gcloud projects add-iam-policy-binding <PROJECT_ID> \
    --member="serviceAccount:terra-trace-staging-sa@<PROJECT_ID>.iam.gserviceaccount.com" \
    --role="roles/secretmanager.secretAccessor"

  gcloud projects add-iam-policy-binding <PROJECT_ID> \
    --member="serviceAccount:terra-trace-staging-sa@<PROJECT_ID>.iam.gserviceaccount.com" \
    --role="roles/cloudsql.client"
  ```

### Step 7: Secret Manager Configuration [SENSITIVE DATA]
- Store secrets without committing to Git:
  ```bash
  gcloud secrets create terra-trace-gemini-api-key --data-file=- < /path/to/gemini.key
  gcloud secrets create terra-trace-staging-api-tokens --data-file=- < /path/to/tokens.txt
  gcloud secrets create terra-trace-staging-db-url --data-file=- < /path/to/db_url.txt
  ```

### Step 8: Cloud SQL Setup [BILLING EVENT - APPROVAL REQUIRED]
- Provision via Terraform:
  ```bash
  cd deploy/terraform/staging
  terraform init
  terraform plan -var="project_id=<PROJECT_ID>"
  # HUMAN CONFIRMATION REQUIRED BEFORE APPLY
  terraform apply -var="project_id=<PROJECT_ID>"
  ```

### Step 9: Serverless VPC Access Configuration
- Verify connector status:
  ```bash
  gcloud compute networks vpc-access connectors describe terra-staging-vpc-conn \
    --region=asia-southeast1
  ```

### Step 10: Container Image Build & Push
- Build using Cloud Build:
  ```bash
  gcloud builds submit --tag asia-southeast1-docker.pkg.dev/<PROJECT_ID>/terra-trace-repo/terra-trace:staging-v0.1.0 .
  ```

### Step 11: Cloud Run Deployment [BILLING EVENT]
- Deploy Knative service definition:
  ```bash
  gcloud run services replace deploy/staging_service.yaml --region=asia-southeast1
  ```

### Step 12: Health Probes Verification
- Verify all three probes respond HTTP 200:
  ```bash
  export STAGING_URL=$(gcloud run services describe terra-trace-staging --region=asia-southeast1 --format='value(status.url)')
  curl -f "${STAGING_URL}/health/live"
  curl -f "${STAGING_URL}/health/ready"
  curl -f "${STAGING_URL}/health/llm"
  ```

### Step 13: End-to-End Integration Validation
- Submit test verification request:
  ```bash
  curl -X POST "${STAGING_URL}/api/v1/verify" \
    -H "Content-Type: application/json" \
    -H "Authorization: Bearer <TEST_TOKEN>" \
    -d '{"query": "Verify batch LOT-DR-17-6 for Paracetamol 500mg"}'
  ```

### Step 14: Cloud Monitoring & Alerting
- Verify logs in Cloud Logging:
  ```bash
  gcloud logging read 'resource.type="cloud_run_revision" AND resource.labels.service_name="terra-trace-staging"' --limit=20
  ```

### Step 15: FinOps & Budget Alerts Setup
- Enforce strict $100 monthly budget threshold with automated email alerts.

### Step 16: Rollback Procedure
- In case of critical failure, instantly revert to previous Cloud Run revision:
  ```bash
  gcloud run services update-traffic terra-trace-staging \
    --region=asia-southeast1 \
    --to-revisions=<PREVIOUS_REVISION>=100
  ```

### Step 17: Staging Teardown & Resource Cleanup [DESTRUCTIVE]
- To prevent unnecessary cloud spend when staging testing completes:
  ```bash
  cd deploy/terraform/staging
  terraform destroy -var="project_id=<PROJECT_ID>"
  ```

---

## 3. Regulatory Compliance Affirmation
> [!NOTE]
> *Supports selected data-integrity controls relevant to US FDA 21 CFR Part 11 and EU GMP Annex 11.*
