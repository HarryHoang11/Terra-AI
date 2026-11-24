# Phase 17.2.17 — Cloud Run Readiness & Serverless Configuration

## 1. Overview

This document defines the staging and production deployment configurations for running Terra Trace on Google Cloud Run fully managed serverless infrastructure.

---

## 2. Service Specifications

### Recommended Staging Configuration (`gcloud run deploy`)
```bash
gcloud run deploy terra-trace-staging \
    --image=gcr.io/terra-ai-staging/terra-trace:phase17.2.17 \
    --region=asia-southeast1 \
    --platform=managed \
    --no-allow-unauthenticated \
    --cpu=2 \
    --memory=4Gi \
    --concurrency=80 \
    --min-instances=1 \
    --max-instances=5 \
    --timeout=60s \
    --service-account=terra-trace-sa@terra-ai-staging.iam.gserviceaccount.com \
    --add-cloudsql-instances=terra-ai-staging:asia-southeast1:terra-sql-preview \
    --set-env-vars="TERRA_USE_THREADPOOL=1,ENVIRONMENT=staging" \
    --set-secrets="TERRA_TEST_DB_URL=terra-db-url:latest,GEMINI_API_KEY=gemini-api-key:latest"
```

---

## 3. Ingress, Health Probes & Scaling Dynamics

### 3.1 Probing Configuration
Cloud Run supports container startup and liveness HTTP probes:
- **Startup Probe:** Path `/health/live`, Initial Delay: 2s, Period: 5s, Failure Threshold: 5.
- **Liveness Probe:** Path `/health/live`, Period: 15s, Timeout: 3s.
- **Readiness Check (Traffic Ingress):** Path `/health/ready` (checks DB and pgvector connectivity).

### 3.2 Autoscaling Behaviors
- **Concurrency Target:** 80 requests per container instance.
- **Cold-Start Mitigation:** With `--min-instances=1`, at least one container is always kept warm in the staging environment, eliminating cold starts for interactive verification.
- **Scale-to-Zero Option:** For non-business hours, `--min-instances=0` can be configured to reduce compute costs to zero when idle.

### 3.3 Network Connectivity to Cloud SQL
Cloud Run instances connect to Cloud SQL PostgreSQL 18 via the built-in Cloud SQL Auth Proxy (`/cloudsql/INSTANCE_CONNECTION_NAME`), providing:
1. End-to-end mTLS encryption without managing client TLS certificates.
2. IAM-based database access authentication.
3. Automatic rotation of short-lived ephemeral certificates.
