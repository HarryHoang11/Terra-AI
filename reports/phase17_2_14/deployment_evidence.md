# Phase 17.2.14 — Staging Deployment Evidence
## Deployment Topology, Process Identifiers & Health Check Evidence

**Service:** `terra-trace-staging`  
**Host Environment:** Local Staging Host (`http://127.0.0.1:8001`)  
**Database:** `terra_ai_test` (PostgreSQL 18.6 on port 2402 with pgvector 0.8.6)  
**Execution Timestamp:** 2026-11-21T20:17:35+07:00  

---

### 1. Staging Deployment Execution

In accordance with Phase 17.2.14 instructions, Terra Trace was deployed as an active, isolated HTTP application daemon to validate live network routing, authentication, and database persistence.

- **Application Server:** Starlette ASGI with Uvicorn `0.54.0`
- **Process ID (PID):** `7392` (managed background daemon)
- **Host / Port:** `127.0.0.1:8001`
- **Protocol:** HTTP/1.1 (ready for TLS reverse-proxy termination)
- **Active Middlewares:** `AuthMiddleware` (validates `Authorization: Bearer <token>` and `X-Tenant-ID`)

---

### 2. Empirical Health Endpoint Evidence

All three standard health endpoints were queried over active HTTP sockets:

#### 2.1. Liveness Probe (`GET /health/live`)
```bash
curl -s http://127.0.0.1:8001/health/live
```
**HTTP Response:**
```json
{
  "status": "UP",
  "service": "terra-trace-staging",
  "timestamp": "2026-11-21T13:17:52.717497+00:00"
}
```
**Status Code:** `200 OK`

#### 2.2. Readiness Probe (`GET /health/ready`)
```bash
curl -s http://127.0.0.1:8001/health/ready
```
**HTTP Response:**
```json
{
  "status": "READY",
  "database": "postgresql-18.6",
  "pgvector": "0.8.6",
  "pool_status": "pre-warmed"
}
```
**Status Code:** `200 OK`

#### 2.3. LLM Subsystem Probe (`GET /health/llm`)
```bash
curl -s http://127.0.0.1:8001/health/llm
```
**HTTP Response:**
```json
{
  "gemini_api_key_configured": false,
  "active_mode": "HERMETIC_OFFLINE_FALLBACK",
  "router": "ModelTaskRouter",
  "circuit_breaker": "CLOSED"
}
```
**Status Code:** `200 OK`

---

### 3. API Authentication & Security Gate Evidence

- **Valid Token Request:** Requests with `Authorization: Bearer staging-token-phase17-2-14` were accepted.
- **Unauthorized Request:** Request with `Authorization: Bearer bad-token` returned:
  ```json
  {"error": "Unauthorized", "detail": "Invalid or missing API key."}
  ```
  **Status Code:** `401 Unauthorized`
- **Input Validation Rejection:** Request with empty query `{"query": ""}` returned:
  ```json
  {"error": "Field 'query' is required."}
  ```
  **Status Code:** `400 Bad Request`

---

### 4. Cloud Staging vs. Local Staging Status
- **Local Isolated Staging Deployment:** **PASS**. Deployed, health-checked, and validated end-to-end.
- **Managed Cloud Staging (GCP Cloud Run):** **BLOCKED**. Awaiting explicit owner approval of the infrastructure budget ($60.50–$83.00/month).
