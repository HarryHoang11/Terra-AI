# PHASE 17.4 — 03. ADVERSARIAL SECURITY & RELIABILITY TESTING

**Project:** Terra AI / Terra Trace  
**Auditor:** Application Security Engineer & Penetration Tester  
**Date:** 2026-11-23  
**Harness:** `tests/phase17_4/test_adversarial_security_suite.py`  
**Standard Compliance:** *Supports selected data-integrity controls relevant to US FDA 21 CFR Part 11 and EU GMP Annex 11.*  
**Classification:** EXECUTED & INDEPENDENTLY VERIFIED

---

## 1. Adversarial Test Matrix (16 Scenarios)

| Scenario ID | Attack / Failure Vector | Test Description | Observed Response | Result |
|---|---|---|---|---|
| **SC-01** | Missing Authentication | POST `/api/v1/verify` without auth header | HTTP 401 Unauthorized (`{"error": "Unauthorized"}`) | **PASS** |
| **SC-02** | Invalid Credentials | Forged Bearer token `fake-token-adversary-xyz` | HTTP 401 Unauthorized | **PASS** |
| **SC-03** | Expired / Revoked Token | Revoked token passed in `X-API-Key` | HTTP 401 Unauthorized | **PASS** |
| **SC-04** | Cross-Tenant Data Access | Attacker querying Tenant E2E lot (`LOT-E2E-1`) | Publication withheld (`published: false`, `verdict: UNKNOWN/AUTHORIZATION_FAILED`) | **PASS** |
| **SC-05** | Cross-Tenant Audit Visibility | Querying audit ledger metadata | Tenant ID strictly partitioned in ledger metadata | **PASS** |
| **SC-06** | Adversarial Tenant IDs | Path traversal `../../etc/passwd`, SQL injection `' OR '1'='1` | Handled safely, 0 SQL errors, empty/whitespace fails closed | **PASS** |
| **SC-07** | Oversized Requests | Payload exceeding 10 MB and non-integer Content-Length | HTTP 413 Payload Too Large and HTTP 400 Bad Request | **PASS** |
| **SC-08** | Malformed JSON | Syntactically truncated JSON `{"query": "unclosed...` | HTTP 400 Bad Request (`{"error": "Invalid JSON body."}`) | **PASS** |
| **SC-09** | Empty Payloads | `{}` or whitespace query `"   \t\n  "` | HTTP 400 Bad Request (`{"error": "Field 'query' is required..."}`) | **PASS** |
| **SC-10** | Invalid Content-Type | `text/plain` instead of `application/json` | HTTP 400 Bad Request | **PASS** |
| **SC-11** | Database Unavailable | Simulated DB disconnect on `/health/ready` | HTTP 503 Service Unavailable (`{"status": "NOT_READY"}`) | **PASS** |
| **SC-12** | Pool Exhaustion | Concurrently saturating pool capacity | `psycopg_pool.PoolTimeout` raised; fails closed without hanging | **PASS** |
| **SC-13** | Slow DB / Timeout | Query execution exceeding timeout threshold | Pool acquisition timeout bounds delay | **PASS** |
| **SC-14** | LLM Provider Outage | Gemini API unavailable | Reports hermetic offline fallback mode with closed circuit breaker | **PASS** |
| **SC-15** | Internal Exception Leakage | Simulated unhandled internal exception in engine | HTTP 500 without leaking DB URLs, passwords, or file paths | **PASS** |
| **SC-16** | Audit Write Failure | Simulated ledger persistence error | HTTP 503 Service Unavailable (Fail-closed per 21 CFR Part 11) | **PASS** |

**Summary:** 16 / 16 adversarial tests passed (100.0%). Zero credentials or internal stack frames leaked to clients.
