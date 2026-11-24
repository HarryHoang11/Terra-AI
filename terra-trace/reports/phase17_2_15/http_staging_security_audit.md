# Phase 17.2.15 — HTTP Staging Service Security Audit
## Application Security Review, Middleware Analysis, and API Hardening

**Target Component:** `scratch/staging_server.py` & `scratch/test_e2e_http.py`  
**Host Binding:** `127.0.0.1:8001` (Localhost loopback)  
**Audit Role:** Application Security Engineer & Production Auditor  
**Audit Date:** 2026-11-21  

---

### 1. Network Binding & Exposure Audit

- **Bind Address:** `host="127.0.0.1"`, `port=8001`
- **Assessment:** **PASS**. The staging daemon binds strictly to the loopback interface (`127.0.0.1`), physically preventing external network ingress from the local area network or Internet.
- **TLS Configuration:** Running HTTP/1.1 locally. In cloud staging, TLS 1.3 termination will be handled by the Cloud Run managed ingress proxy.

---

### 2. Authentication, Authorization & Tenant Isolation Audit

#### 2.1. Authentication Middleware (`AuthMiddleware`)
- **Mechanism:** Inspects `Authorization: Bearer <token>` or header `X-API-Key`.
- **Validation:** Compares against authorized token sets (`staging-token-phase17-2-14`).
- **Rejection Behavior:** Unauthorized requests fail fast with `401 Unauthorized` and `{"error": "Unauthorized"}` without executing internal query pipelines.
- **Health Exemption:** Path prefix `/health` is exempted from bearer authentication to support load-balancer health probes.

#### 2.2. Tenant Boundary Isolation (IDOR Defense)
- **Header Propagation:** `X-Tenant-ID` is extracted and attached to `request.state.tenant_id`.
- **Call-Path Enforcement:** `tenant_id` is propagated through `AdaptiveReasoningEngine` plan formulation down to `PostgresEvidenceRepository`.
- **Centralized Publication Interception:** In live HTTP test Scenario SC-08, an adversarial cross-tenant request from `tenant_attacker_x` targeting `tenant_e2e` evidence was halted with:
  ```json
  {
    "published": false,
    "verdict": "AUTHORIZATION_FAILED",
    "reasons": ["Cross-tenant data exposure prevented: requested 'tenant_attacker_x', found 'tenant_e2e'."]
  }
  ```

---

### 3. Health Probe Dependency Verification

- **`/health/live`:** Returns `200 OK` indicating ASGI process vitality.
- **`/health/ready`:** Connects directly to PostgreSQL 18.6 via `psycopg`, executes `SELECT 1`, and queries `pg_extension` for `vector` version (`0.8.6`). Returns `503 Service Unavailable` if database connectivity is severed.
- **`/health/llm`:** Accurately distinguishes between `CLOUD` and `HERMETIC_OFFLINE_FALLBACK`.

---

### 4. Identified Security Gaps & Staging Remediation Recommendations

| Vulnerability ID | Security Finding | Severity | Remediation Requirement |
| :---: | :--- | :---: | :--- |
| **SEC-17-15-01** | Missing Request Rate-Limiting Middleware | MEDIUM | Implement token-bucket or sliding-window rate limiting (e.g. 100 req/min per tenant) to prevent API denial-of-service. |
| **SEC-17-15-02** | Unbounded Request Payload Size | LOW | Configure an explicit ASGI request body size limit (e.g. 2 MB max) to prevent memory exhaustion from oversized JSON payloads. |
| **SEC-17-15-03** | Static In-Memory API Key Set | MEDIUM | Replace hardcoded token set in `staging_server.py` with dynamic secret lookup from Google Secret Manager or environment variables prior to public deployment. |
