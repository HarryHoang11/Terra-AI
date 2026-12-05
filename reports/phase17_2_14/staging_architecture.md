# Phase 17.2.14 — Staging Architecture Plan
## Minimal Cloud Managed Deployment Architecture

**Audit Requirement:** Design an enterprise-grade staging topology avoiding unnecessary Kubernetes complexity while providing high availability, TLS, managed PostgreSQL with pgvector, and secret management.  
**Author:** Principal AI Systems Architect  
**Audit Date:** 2026-11-21  

---

### 1. Architectural Philosophy: Minimal Managed vs. Kubernetes

While Kubernetes (GKE / EKS) is frequently chosen for enterprise systems, it introduces significant operational complexity:
- Cluster control plane charges (~$75/month baseline).
- Node pool management, DaemonSets, CNI plugins, and ingress controllers.
- Increased attack surface and operational maintenance burden.

For Terra Trace staging, a **Serverless Container + Managed Database** architecture is recommended. Specifically, **Google Cloud Run + Cloud SQL for PostgreSQL 18 with pgvector**:
1. **Zero Idle Compute Cost:** Scales to zero when idle; autoscales instantly under burst.
2. **Built-in TLS & Networking:** Automatic Google-managed TLS 1.3 certificates and global anycast routing.
3. **Native Secret Management:** Direct integration with Google Secret Manager without third-party operators.
4. **Hardware Parity:** Exact PostgreSQL 18.6 + pgvector 0.8.6 configuration matching local staging.

---

### 2. Staging Infrastructure Topology Diagram

```mermaid
flowchart TD
    Client["HTTPS Clients (Staging Web / Mobile / CI)"] -->|"TLS 1.3 (port 443)"| LB["Cloud Run Managed Ingress & CDN"]
    
    subgraph CloudRunVPC["VPC Network & Cloud Run Service (terra-trace-staging)"]
        LB --> Service["Terra Trace API Container (FastAPI/Starlette)"]
        Service -->|"DB Pool (min=8, max=16)"| ConnPool["psycopg-pool (pre-warmed)"]
        Service -->|"Circuit Breaker"| Router["ModelTaskRouter"]
    end
    
    subgraph SecretTier["Google Secret Manager"]
        Service -->|"Runtime Secret Fetch"| Secrets["GEMINI_API_KEY, DB_PASS, HMAC_SALT"]
    end
    
    subgraph ExternalAI["Google Cloud AI"]
        Router -->|"Complexity >= 0.7"| ProModel["gemini-2.5-pro"]
        Router -->|"Complexity < 0.7"| FlashModel["gemini-2.5-flash"]
        Router -->|"Offline / Outage"| Fallback["Hermetic Fallback Provider"]
    end
    
    subgraph ManagedDB["Google Cloud SQL (PostgreSQL 18 + pgvector)"]
        ConnPool -->|"VPC Private Service Access"| PG[("Cloud SQL Instance: terra-ai-staging")]
        PG --> Table1["evidence_records (HNSW Index 1536d)"]
        PG --> Table2["audit_log_entries (Rolling HMAC Hash)"]
        PG --> Trigger["trg_protect_verified_evidence (Engine Immutability)"]
    end
    
    subgraph Observability["Google Cloud Operations Suite"]
        Service -->|"Structured JSON"| CloudLogging["Cloud Logging (50GB Free Tier)"]
        Service -->|"Latency & Pool Metrics"| CloudMetrics["Cloud Monitoring (Dashboards & Alerts)"]
        PG -->|"Automated Daily Dump"| CloudStorage["GCS Bucket (Immutable Object Lock)"]
    end
```

---

### 3. Detailed Component Specifications

#### 3.1. Compute: Google Cloud Run
- **Container Image:** `gcr.io/terra-ai-staging/terra-trace:v0.1.0`
- **vCPU:** 2 vCPU
- **Memory:** 4 GB RAM
- **Concurrency:** 80 requests per container instance
- **Min Instances:** 1 (keeps connection pool pre-warmed, eliminating cold starts)
- **Max Instances:** 5 (cost ceiling cap for staging)
- **Startup Probe:** HTTP GET `/health/ready` (timeout 5s, failure threshold 3)
- **Liveness Probe:** HTTP GET `/health/live` (period 10s)

#### 3.2. Database: Google Cloud SQL for PostgreSQL 18
- **Database Engine:** PostgreSQL 18 with `pgvector 0.8.6`
- **Instance Tier:** `db-custom-1-3840` (1 vCPU, 3.75 GB RAM)
- **Storage:** 20 GB SSD with auto-storage increase enabled
- **High Availability:** Single zone for staging (multi-zone reserved for production)
- **Networking:** Private IP only (VPC connector), no public IPv4 address
- **Flags:** `shared_preload_libraries = 'vector'`, `max_connections = 100`

#### 3.3. Secret Management & Cryptography
- **Google Secret Manager:**
  - `TERRA_GEMINI_API_KEY`: Staging Gemini API credential
  - `TERRA_DB_PASSWORD`: Managed Cloud SQL password
  - `TERRA_HMAC_SALT`: 256-bit cryptographic salt for privacy audit logger
- **Access Control:** Cloud Run service account granted `roles/secretmanager.secretAccessor` only.

#### 3.4. Backups & Disaster Recovery
- **Daily Automated Snapshots:** 7-day retention in Cloud SQL.
- **Offsite Export:** Nightly `pg_dump` exported to Google Cloud Storage bucket with Object Retention Lock enabled to support audit record integrity.
