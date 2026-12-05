# PHASE 17.3 — 03. GCP ACCOUNT & PROJECT READINESS AUDIT

**Project:** Terra AI / Terra Trace  
**Auditor:** Principal Cloud Architect & SRE Lead  
**Date:** 2026-11-23  
**Status:** BLOCKED_PENDING_APPROVAL (Zero Unauthorized Spending Rule)

---

## 1. Environment & CLI Inspection

In accordance with strict safety rules (Rule 2.1), we inspected the target runtime environment using non-destructive inspection:
- **`gcloud` CLI Availability:** Not installed / not configured in system PATH.
- **Active GCP Project:** None configured.
- **Active GCP Account:** None authenticated.
- **Billing Authorization:** **NONE**. Explicit written owner authorization to incur Google Cloud charges has not been provided.

---

## 2. Least-Privilege IAM Blueprint for Staging

To prepare for staging provisioning upon owner authorization, the required least-privilege IAM service account roles have been defined:

### Service Account: `terra-trace-staging-sa@PROJECT_ID.iam.gserviceaccount.com`

| Resource / Service | Required IAM Role | Justification |
|---|---|---|
| **Cloud SQL** | `roles/cloudsql.client` | Connect to Cloud SQL via Cloud SQL Proxy / Unix socket |
| **Secret Manager** | `roles/secretmanager.secretAccessor` | Read runtime database credentials and Gemini API keys |
| **Cloud Logging** | `roles/logging.logWriter` | Stream structured JSON access and audit telemetry |
| **Cloud Monitoring** | `roles/monitoring.metricWriter` | Emit custom latency, error rate, and pool metrics |
| **Artifact Registry** | `roles/artifactregistry.reader` | Pull container images during Cloud Run cold starts |

> [!IMPORTANT]
> Neither `roles/owner` nor `roles/editor` is permitted for application service accounts.

---

## 3. Required Google Cloud APIs

The following APIs must be enabled on the target GCP project before provisioning:
1. `run.googleapis.com` (Cloud Run Admin API)
2. `sqladmin.googleapis.com` (Cloud SQL Admin API)
3. `secretmanager.googleapis.com` (Secret Manager API)
4. `artifactregistry.googleapis.com` (Artifact Registry API)
5. `vpcaccess.googleapis.com` (Serverless VPC Access API)
6. `compute.googleapis.com` (Compute Engine API for VPC networking)

---

## 4. Current Status: BLOCKED_PENDING_APPROVAL

All preparation, manifests, and IAM definitions are complete. Physical provisioning is withheld until:
1. Owner provides explicit approval for staging infrastructure spend.
2. Target Google Cloud Project ID and billing account are designated.
