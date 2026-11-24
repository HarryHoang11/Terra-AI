# PHASE 17.3 — 06. STAGING DEPLOYMENT MANIFEST & BLUEPRINT

**Project:** Terra AI / Terra Trace  
**Auditor:** Principal Cloud Architect  
**Date:** 2026-11-23  
**Manifest Path:** `deploy/staging_service.yaml`  
**Classification:** PLANNED & PREPARED (PENDING AUTHORIZATION)

---

## 1. Cloud Run Knative Service Manifest

The complete declarative configuration is stored in `deploy/staging_service.yaml`:

```yaml
apiVersion: serving.knative.dev/v1
kind: Service
metadata:
  name: terra-trace-staging
  namespace: default
  labels:
    cloud.googleapis.com/location: asia-southeast1
    app.kubernetes.io/name: terra-trace
    app.kubernetes.io/environment: staging
    app.kubernetes.io/part-of: terra-ai
spec:
  template:
    metadata:
      annotations:
        autoscaling.knative.dev/minScale: "1"
        autoscaling.knative.dev/maxScale: "10"
        run.googleapis.com/cpu-throttling: "false"
        run.googleapis.com/vpc-access-connector: projects/PROJECT_ID/locations/asia-southeast1/connectors/terra-staging-vpc-conn
        run.googleapis.com/vpc-access-egress: private-ranges-only
        run.googleapis.com/execution-environment: gen2
    spec:
      containerConcurrency: 80
      timeoutSeconds: 60
      serviceAccountName: terra-trace-staging-sa@PROJECT_ID.iam.gserviceaccount.com
      containers:
      - name: terra-trace-api
        image: asia-southeast1-docker.pkg.dev/PROJECT_ID/terra-trace-repo/terra-trace:staging-v0.1.0
        resources:
          limits:
            cpu: "2000m"
            memory: "2Gi"
        ports:
        - name: http1
          containerPort: 8080
        env:
        - name: ENVIRONMENT
          value: "staging"
        - name: DB_POOL_MIN
          value: "2"
        - name: DB_POOL_MAX
          value: "10"
        - name: DB_POOL_TIMEOUT
          value: "5.0"
        - name: DATABASE_URL
          valueFrom:
            secretKeyRef:
              name: terra-trace-staging-db-url
              key: latest
        - name: GEMINI_API_KEY
          valueFrom:
            secretKeyRef:
              name: terra-trace-gemini-api-key
              key: latest
        - name: STAGING_API_KEYS
          valueFrom:
            secretKeyRef:
              name: terra-trace-staging-api-tokens
              key: latest
        startupProbe:
          httpGet:
            path: /health/live
            port: 8080
          initialDelaySeconds: 5
          periodSeconds: 10
          failureThreshold: 6
        livenessProbe:
          httpGet:
            path: /health/live
            port: 8080
          periodSeconds: 15
          timeoutSeconds: 3
        readinessProbe:
          httpGet:
            path: /health/ready
            port: 8080
          periodSeconds: 10
          timeoutSeconds: 5
```

---

## 2. Infrastructure Deployment Sequence (Post-Authorization Runbook)

Once owner authorization is granted, provisioning executes in 5 sequential steps:

```bash
# 1. Enable Required GCP APIs
gcloud services enable run.googleapis.com sqladmin.googleapis.com secretmanager.googleapis.com \
  artifactregistry.googleapis.com vpcaccess.googleapis.com compute.googleapis.com

# 2. Provision Cloud SQL PostgreSQL 18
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

# 3. Provision Serverless VPC Connector
gcloud compute networks vpc-access connectors create terra-staging-vpc-conn \
  --region=asia-southeast1 \
  --range=10.8.0.0/28 \
  --network=default

# 4. Inject Secrets
gcloud secrets create terra-trace-staging-db-url --data-file=db_url.txt
gcloud secrets create terra-trace-gemini-api-key --data-file=gemini_key.txt
gcloud secrets create terra-trace-staging-api-tokens --data-file=api_tokens.txt

# 5. Build and Deploy Cloud Run Service
gcloud builds submit --tag asia-southeast1-docker.pkg.dev/PROJECT_ID/terra-trace-repo/terra-trace:staging-v0.1.0
gcloud run services replace deploy/staging_service.yaml
```
