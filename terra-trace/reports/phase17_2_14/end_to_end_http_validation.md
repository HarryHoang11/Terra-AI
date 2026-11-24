# Phase 17.2.14 — End-to-End HTTP Validation
## Live Operational Pipeline Testing via HTTP Interface

**Harness Script:** `scratch/test_e2e_http.py`  
**Endpoint Tested:** `http://127.0.0.1:8001/api/v1/verify`  
**Protocol:** Real HTTP/1.1 over TCP Sockets (`httpx.Client`)  
**Audit Date:** 2026-11-21  

---

### 1. Test Methodology

Rather than invoking internal Python classes directly, this audit exercised the entire compound AI pipeline through its public HTTP interface:
```
Client HTTP Request
→ Starlette Auth & Tenant Middleware
→ Input Validation (JSON Schema)
→ QueryNormalizer
→ AdaptiveRetrievalEngine (PostgreSQL query)
→ Reasoning & Candidate Synthesis
→ CriticAgent Adversarial Evaluation
→ PolicyGateEngine Deterministic Verification
→ Centralized Publication Gate (authorize_publication)
→ PrivacyAuditLogger (PostgreSQL audit_log_entries)
→ Client HTTP Response
```

---

### 2. Comprehensive Test Scenario Results

| Scenario ID | Test Description | HTTP Status | Published | Verdict | Pass / Fail |
| :--- | :--- | :---: | :---: | :---: | :---: |
| **SC-01** | Liveness probe (`/health/live`) | 200 OK | N/A | `UP` | **PASS** |
| **SC-02** | Readiness probe (`/health/ready`) | 200 OK | N/A | `READY` | **PASS** |
| **SC-03** | LLM subsystem probe (`/health/llm`) | 200 OK | N/A | `FALLBACK` | **PASS** |
| **SC-04** | Invalid API Token rejection | 401 Unauthorized | N/A | `Unauthorized` | **PASS** |
| **SC-05** | Empty query validation rejection | 400 Bad Request | N/A | `Bad Request` | **PASS** |
| **SC-06** | Valid verification request (`LOT-E2E-1`) | 200 OK | True | `APPROVED` | **PASS** |
| **SC-07** | Missing evidence request (honest abstention) | 200 OK | True (Abstention) | `NO_MATCH` | **PASS** |
| **SC-08** | Cross-tenant IDOR attack rejection | 200 OK | False | `AUTHORIZATION_FAILED` | **PASS** |
| **SC-09** | Duplicate request idempotency | 200 OK | True | `APPROVED` | **PASS** |
| **SC-10** | Database audit log entry persistence | 200 OK | N/A | Recorded in DB | **PASS** |

**Overall Operational Pass Rate:** **10 / 10 (100.0%)**

---

### 3. Key Operational Findings

1. **Active Cross-Tenant Defense (SC-08):**
   When `tenant_attacker_x` submitted a verification query for `LOT-E2E-1` (which belongs to `tenant_e2e`), the centralized publication gate intercepted the request:
   ```json
   {
     "published": false,
     "verdict": "AUTHORIZATION_FAILED",
     "reasons": ["Cross-tenant data exposure prevented: requested 'tenant_attacker_x', found 'tenant_e2e'."]
   }
   ```
   Cross-tenant data leakage was completely prevented.
2. **Principled Abstention (SC-07):**
   When a non-existent lot was queried, the system responded honestly with `match_status = "no_match"`, `epistemic_status = "unknown"`, and `claims_count = 0`, communicating a safe negative finding without fabricating certificates.
3. **Audit Trail Persistence (SC-10):**
   Direct inspection of table `audit_log_entries` confirmed that every verification request was committed with sequential numbers (`sequence_number`), component name `staging_http_verify`, and execution metadata.
