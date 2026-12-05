# Phase 17.8 — Database Connection Budget Reconciliation

## 1. Mathematical Derivation
```
Max Application Connections = max_instances × workers_per_instance × pools_per_worker × max_connections_per_pool
```

### Parameters
- `max_instances`: 10 (Cloud Run maxScale limit)
- `workers_per_instance`: 2 (Uvicorn / Gunicorn worker processes)
- `pools_per_worker`: 2 (Audit Backend Pool + Evidence Repository Pool)
- `max_connections_per_pool`: 5 (`DB_POOL_MAX`)

$$\text{Max Application Connections} = 10 \times 2 \times 2 \times 5 = 200 \text{ connections}$$

---

## 2. Auxiliary Allowances
- Schema migrations (DDL runner): **5 connections**
- Administrative tasks / DBA emergency access: **5 connections**
- Cloud SQL Query Insights / Monitoring probes: **10 connections**
- Background asynchronous tasks: **5 connections**
- **Total Auxiliary Connections:** **25 connections**

$$\text{Grand Total Peak Connections} = 200 + 25 = 225 \text{ connections}$$

---

## 3. Cloud SQL Headroom Analysis
- **Machine Tier:** `db-custom-2-7680` (2 vCPU, 7.68 GB RAM)
- **Maximum Connection Limit:** 500 connections
- **Peak Utilization:**
  $$\text{Utilization} = \frac{225}{500} \times 100\% = 45.0\%$$
- **Safe Operating Headroom:**
  $$\text{Headroom} = 100\% - 45.0\% = 55.0\% \text{ (275 free connection slots)}$$

---

## 4. Configuration Alignment Verification
Confirmed that `deploy/staging_service.yaml` and `deploy/terraform/staging/main.tf` both configure `DB_POOL_MAX: 5`.

**Verdict: VERIFIED — Connection budget bounded at 45% peak utilization.**
