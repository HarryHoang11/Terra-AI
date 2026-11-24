# Phase 17.2.17 — Remediation & Hardening Log

## 1. Executive Summary

This log chronicles all engineering remediations, security patches, and architectural enhancements implemented during Phase 17.2.17 in `services/retrieval/repository_contract.py` and associated test harnesses.

---

## 2. Chronological Remediation Log

### Item 1: Error Message Sanitization Enhancement
- **Finding ID:** `SEC-17.2.17-01`
- **Target File:** `services/retrieval/repository_contract.py` (`sanitize_error_message`)
- **Vulnerability:** The error sanitizer previously only scrubbed database connection password strings (`:password@`), leaving Google Gemini API keys (`AIzaSy...`), Bearer tokens, and key-value secret pairs exposed in exception messages and database logs.
- **Remediation:**
  Integrated multi-pattern regex scrubbing:
  ```python
  # Redact Google / Gemini API keys
  msg = re.sub(r'AIza[0-9A-Za-z\-_]{35}', 'AIza[REDACTED_API_KEY]', msg)
  # Redact key-value secrets
  msg = re.sub(r'(?i)(api[_-]?key|token|secret|password)\s*[:=]\s*["\']?([^"\'\s]+)["\']?', r'\1=[REDACTED]', msg)
  # Redact Bearer tokens
  msg = re.sub(r'(?i)Bearer\s+[A-Za-z0-9\-\._~\+\/]+=*', 'Bearer [REDACTED_TOKEN]', msg)
  ```
- **Verification:** Verified via `tests/phase17_2_17/test_security_regression_independent.py::test_error_message_secret_scrubbing`.

---

### Item 2: Strict Tenant Scoping on Null Tenant Context
- **Finding ID:** `SEC-17.2.17-02`
- **Target File:** `services/retrieval/repository_contract.py` (`PostgresEvidenceRepository`, `InMemoryEvidenceRepository`)
- **Vulnerability:** When a query method (`get_by_id`, `get_records_by_ids`, `list_all`, `find_by_lot_or_barcode`, `find_by_entity_id`, `search_by_vector`) was invoked with `tenant_id=None`, it previously omitted the tenant filter entirely, returning all records across private tenant boundaries.
- **Remediation:**
  Standardized default scoping across all methods:
  ```python
  if tenant_id is None:
      # Query strictly restricted to public or default shared records
      clauses.append("(tenant_id = 'public' OR tenant_id = 'default' OR tenant_id IS NULL)")
  ```
- **Verification:** Verified via `tests/phase17_2_17/test_tenant_isolation_independent.py::test_null_tenant_id_defaults_to_public_only`.

---

### Item 3: Fail-Closed Enforcement on Empty or Blank Tenant IDs
- **Finding ID:** `SEC-17.2.17-03`
- **Target File:** `services/retrieval/repository_contract.py`
- **Vulnerability:** If an attacker supplied an empty string `""` or whitespace `"   "` as the `tenant_id`, Python truthiness evaluation (`if tenant_id:`) evaluated it as falsy, unintentionally triggering the unconstrained query path.
- **Remediation:**
  Added explicit fail-closed guard:
  ```python
  if tenant_id is not None and not tenant_id.strip():
      # Empty or whitespace tenant string -> fail-closed immediately
      return []
  ```
- **Verification:** Verified via `tests/phase17_2_17/test_tenant_isolation_independent.py::test_empty_or_whitespace_tenant_id_fails_closed`.

---

### Item 4: Tenant Protection on Delete Operations
- **Finding ID:** `SEC-17.2.17-04`
- **Target File:** `services/retrieval/repository_contract.py` (`delete` method)
- **Vulnerability:** Deleting an evidence record by ID did not verify that the record belonged to the invoking tenant before deletion.
- **Remediation:**
  Enforced tenant ownership check on delete: attempting to delete a private tenant's record without providing matching tenant context raises `EvidenceRepositoryError("Unauthorized: record belongs to a different tenant")`.
- **Verification:** Verified via `tests/phase17_2_17/test_tenant_isolation_independent.py::test_delete_cross_tenant_rejected`.
