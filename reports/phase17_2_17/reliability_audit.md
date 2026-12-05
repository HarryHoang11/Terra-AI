# Phase 17.2.17 — Reliability & Resilience Audit

## 1. Executive Summary

This report assesses the fault-tolerance, graceful degradation, and error recovery capabilities of Terra Trace under simulated failure scenarios, including database outages, statement timeouts, malformed inputs, and adversarial network conditions.

All 6 test cases in [test_failure_recovery.py](file:///D:/Terra_ai/terra-trace/tests/phase17_2_17/test_failure_recovery.py) were executed independently and verified to pass.

---

## 2. Failure Recovery Test Matrix

| Test Identifier | Failure Scenario | Injected Condition | Expected Behavior | Actual Behavior | Result |
|---|---|---|---|---|---|
| **FR-01** | Database Server Crash / Unreachable | Port 9999 (connection refused) | Fails gracefully, raises `EvidenceRepositoryError`, preserves sanitization | Clean exception caught, zero process crash, secrets scrubbed | **PASS** |
| **FR-02** | Query Timeout / Latency Spike | Statement sleep exceeding timeout | Raises timeout exception, closes connection, returns to pool | Timeout detected, no pooled connection lockup | **PASS** |
| **FR-03** | Malformed HTTP JSON Payload | Truncated / invalid syntax JSON | HTTP 400 Bad Request, structured JSON error, no stack trace | HTTP 400 returned cleanly | **PASS** |
| **FR-04** | Empty Evidence / Zero Retrieved Records | Query with non-existent barcode | Epistemic status = `UNVERIFIED`, confidence = 0.0, zero false claims | Handled cleanly, graceful negative answer | **PASS** |
| **FR-05** | Invalid / Malformed Tenant ID | Injected punctuation/spaces | Strict fail-closed validation, returns empty results | No cross-tenant leak, fail-closed enforcement | **PASS** |
| **FR-06** | Partial Transaction Failure & Rollback | Multi-record batch with invalid row 2 | Entire transaction aborted (`ROLLBACK`), no orphan row 1 | Atomicity verified: row 1 never persisted | **PASS** |

---

## 3. Detailed Component Resilience Analysis

### 3.1 Circuit Breakers & Fallback Mechanisms
- The system incorporates a dual-mode provider architecture (`ModelTaskRouter`).
- When external cloud APIs (Gemini API) are unreachable or exceed rate limits (`RESOURCE_EXHAUSTED`), the circuit breaker trips from `CLOSED` to `OPEN`.
- In `OPEN` state, requests route to deterministic local rule engines (`HermeticOfflineProvider`), ensuring that critical regulatory verification functions continue operating even during cloud provider outages.

### 3.2 Database Transaction Rollback & Invariant Guarantees
- Multi-statement operations use explicit context managers:
  ```python
  with conn.transaction():
      # Statements executed atomically
  ```
- If any statement violates schema constraints (such as `NOT NULL` on `fetched_at` or unique constraint on `record_id`), PostgreSQL triggers an immediate abort. The psycopg connection manager issues an automatic `ROLLBACK`, guaranteeing that dirty or inconsistent data is never committed.

### 3.3 Memory Limits & Denial-of-Service Protection
- The instrumented ASGI middleware enforces a strict **10 MB payload limit** on all incoming requests (`HTTP 413 Payload Too Large`), preventing memory exhaustion attacks from malicious unbounded inputs.
