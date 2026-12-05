# CLOUD SECURITY & HARDENING CHECKLIST
**Phase:** 17.2.15  
**Project:** Terra AI / Terra Trace  
**Repository:** `D:\Terra_ai\terra-trace`

---

## 1. Cloud Security Architecture

The Terra Trace staging deployment on GCP adheres to a defense-in-depth security model across compute, data, network, and application layers.

```mermaid
flowchart LR
    subgraph Edge ["Perimeter Security"]
        CA[Cloud Armor WAF / Rate Limiter]
        LB[HTTPS Load Balancer - TLS 1.3]
    end

    subgraph Compute ["Compute Layer"]
        CR[Cloud Run Service]
        SA[Dedicated Service Account]
    end

    subgraph Data ["Data & Secrets Layer"]
        SM[Secret Manager]
        CSQL[(Cloud SQL - Private IP Only)]
    end

    Edge --> Compute
    Compute --> Data
```

---

## 2. Hardening Checklist

### 2.1 Identity & Access Management (IAM)
- [x] Dedicated Service Account (`sa-terra-trace-staging@project.iam.gserviceaccount.com`).
- [x] Least privilege role assignment:
  - `roles/cloudsql.client`
  - `roles/secretmanager.secretAccessor` (scoped to specific secret resource IDs)
  - `roles/logging.logWriter`
- [x] Primitive roles (`roles/owner`, `roles/editor`) strictly prohibited.
- [x] Workload Identity Federation for CI/CD runners (no permanent service account JSON keys).

### 2.2 Network Security & Isolation
- [x] Private Service Access: Cloud SQL configured without public IPv4.
- [x] Cloud Run ingress configured to "Internal and Cloud Load Balancing" only.
- [x] Outbound egress from Cloud Run routed through Serverless VPC Access connector.
- [x] In-flight encryption: TLS 1.3 enforced at load balancer; `sslmode=verify-full` on PostgreSQL connection string.

### 2.3 Secret Management & Key Hygiene
- [x] Zero plaintext secrets in repository or Git history.
- [x] No credentials or secrets committed in container image layers.
- [x] Secrets injected into Cloud Run as mounted environment variables directly from Secret Manager:
  - `DATABASE_URL`
  - `STAGING_BEARER_TOKEN`
  - `GEMINI_API_KEY`
- [x] Secret rotation policy defined (90-day rotation for service tokens).

### 2.4 Application & Data Integrity
- [x] Multi-tenant data segregation enforced at database query level (`tenant_id = :tenant_id`).
- [x] Database immutability trigger (`trg_protect_verified_evidence`) protects verified audit records against `DELETE` and `UPDATE` status downgrades.
- [x] Standard pharmaceutical data integrity statement:
  > *"Supports selected data-integrity controls relevant to US FDA 21 CFR Part 11 and EU GMP Annex 11."*
- [!] Application-layer rate limiting: To be added before external exposure (e.g. `slowapi` or Cloud Armor rate limiting rule: 60 req/min per IP).
- [!] Maximum request payload size: Set to 10 MB to prevent memory exhaustion DoS.
