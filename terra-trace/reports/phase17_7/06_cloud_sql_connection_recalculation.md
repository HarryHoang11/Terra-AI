# Phase 17.7 — Cloud SQL Connection Budget Recalculation

## 1. Connection Derivation Formula
```
Max Application Connections = max_instances × workers_per_instance × pools_per_worker × max_connections_per_pool
```

### Parameters
- `max_instances`: 10 (Cloud Run maximum autoscaling scale limit)
- `workers_per_instance`: 2 (Uvicorn / Gunicorn worker processes per container)
- `pools_per_worker`: 2 (Subsystem separation: Audit Backend Pool + Evidence Repository Pool)
- `max_connections_per_pool`: 5 (`DB_POOL_MAX`)

### Application Connection Calculation
$$\text{Max App Connections} = 10 \times 2 \times 2 \times 5 = 200 \text{ connections}$$

---

## 2. Auxiliary Connections Allowance
To ensure database resilience, allowances for non-application connections must be budgeted:
- Schema migrations (Liquibase / Alembic / DDL runners): **5 connections**
- Administrative tasks / Emergency operator sessions: **5 connections**
- Cloud SQL Query Insights / Monitoring probes: **10 connections**
- Background workers / Asynchronous indexing tasks: **5 connections**
- **Total Auxiliary Connections:** **25 connections**

$$\text{Grand Total Peak Connections} = 200 + 25 = 225 \text{ connections}$$

---

## 3. Cloud SQL Headroom Analysis
- **Instance Tier:** `db-custom-2-7680` (2 vCPU, 7.5 GB RAM)
- **PostgreSQL Maximum Connection Limit:** 500 connections
- **Peak Utilization:**
  $$\text{Utilization} = \frac{225}{500} \times 100\% = 45.0\%$$
- **Safe Headroom Margin:**
  $$\text{Headroom} = 100\% - 45.0\% = 55.0\% \text{ (275 available connection slots)}$$

---

## 4. Remediation Implemented in Phase 17.7
- **Discrepancy Discovered:** `deploy/staging_service.yaml` line 48 had `DB_POOL_MAX: "10"`, whereas `deploy/terraform/staging/main.tf` line 154 had `DB_POOL_MAX: "5"`.
- **Impact if Unremediated:** With `DB_POOL_MAX: "10"`, peak app connections would reach $10 \times 2 \times 2 \times 10 = 400$ connections. With 25 auxiliary connections, total would reach 425 (85% of Cloud SQL limit), leaving only 15% headroom.
- **Remediation:** Modified `deploy/staging_service.yaml` line 48 to `value: "5"`. Both configurations now strictly align at 200 max app connections.

**Verdict: VERIFIED & REMEDIATED — Connection budget bounded at 45% peak utilization.**
