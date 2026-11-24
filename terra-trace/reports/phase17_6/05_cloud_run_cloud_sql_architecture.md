# Phase 17.6 — Cloud Run & Cloud SQL Architecture & Capacity Budget Report

## 1. Executive Summary
This report analyzes the interaction between Google Cloud Run serverless container scaling and Google Cloud SQL connection pooling for Terra Trace.

We provide exact connection allocation budgets, worker sizing, VPC ingress/egress configurations, and cost guardrails ensuring staging reliability without runaway billing.

---

## 2. Infrastructure Architecture & Scaling Boundaries

```mermaid
flowchart TD
    Client[Client Traffic / Partner API] --> LB[Google Cloud Run Load Balancer]
    
    subgraph Cloud Run Autoscaling Group
        LB --> C1[Container Instance 1]
        LB --> C2[Container Instance 2]
        LB --> C10[Container Instance 10 (maxScale)]
        
        subgraph Container Worker Process
            C1 --> W1[Uvicorn Worker 1: 5 Repo + 5 Audit Pool]
            C1 --> W2[Uvicorn Worker 2: 5 Repo + 5 Audit Pool]
        end
    end

    subgraph Networking & Security
        W1 --> VPC[Serverless VPC Access Connector: terra-staging-vpc-conn]
        W2 --> VPC
        VPC --> PrivateIP[Private RFC-1918 Google Network]
    end

    subgraph Google Cloud SQL
        PrivateIP --> CloudSQL[(Cloud SQL PostgreSQL 18.x: db-custom-2-7680)]
        CloudSQL --> Headroom[Max Connections: 500 | Peak App: 100 | Headroom: 80%]
    end
```

---

## 3. Mathematical Connection Budget Calculation

The formula for maximum application connections is:
$$\text{Max DB Connections} = \text{max\_instances} \times \text{workers\_per\_instance} \times \text{pool\_max\_per\_worker}$$

### Configuration Variables
- **`max_instances` (Cloud Run `maxScale`):** `10` instances
- **`workers_per_instance` (Uvicorn `--workers`):** `2` workers
- **`pool_max_per_worker` (`DB_POOL_MAX` in `staging_service.yaml`):** `5` connections per subsystem (5 for `evidence_records`, 5 for `audit_log_entries` = 10 total per worker)
- **Total Connections Per Container Instance:** `2 workers × 10 conn = 20 connections`
- **Peak Application Connections at Max Scale (10 instances):** `10 × 20 = 200 connections`

### Headroom Analysis Against Cloud SQL Tiers

| Cloud SQL Machine Tier | vCPU / RAM | Max Database Connections | Peak App Connections (10 Instances) | Admin / Maintenance Reserve | Available Safety Headroom (%) |
| :---: | :---: | :---: | :---: | :---: | :---: |
| **`db-custom-2-7680`** | 2 vCPU / 7.68 GB | 500 | 200 | 50 | **50.0% Headroom (250 free)** |
| **`db-custom-4-15360`** | 4 vCPU / 15.36 GB | 1,000 | 200 | 50 | **75.0% Headroom (750 free)** |

> [!TIP]
> Setting `DB_POOL_MAX=5` per subsystem limits container usage to 20 connections per instance. Even under sudden autoscale spikes to 10 instances, Cloud SQL maintains a 250-connection buffer for DBA queries, migration jobs, and monitoring probes, completely eliminating connection exhaustion risks.

---

## 4. Secret Manager & VPC Configuration
- **Zero Secrets in Code:** `DATABASE_URL`, `GEMINI_API_KEY`, and `STAGING_API_KEYS` are injected directly via Secret Manager secretKeyRefs.
- **Private Egress Only:** Cloud Run egress is constrained to `PRIVATE_RANGES_ONLY` via Serverless VPC Access connector `terra-staging-vpc-conn`, ensuring database traffic never traverses the public internet.

---

## 5. Regulatory Compliance Affirmation
> [!NOTE]
> *Supports selected data-integrity controls relevant to US FDA 21 CFR Part 11 and EU GMP Annex 11.*
