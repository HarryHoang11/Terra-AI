# Phase 17.2.17.1 — Remediation & Code Modification Log

## 1. Executive Summary

This log chronicles all code modifications, contract alignments, and security patches executed during Phase 17.2.17.1.

---

## 2. Itemized Remediation Details

### Remediation Item 1: In-Memory Repository Scope Alignment
- **Target File:** `services/retrieval/repository_contract.py` (`InMemoryEvidenceRepository._is_accessible`)
- **Finding:** In Phase 17.2.17, `_is_accessible` in `InMemoryEvidenceRepository` allowed private tenants (e.g. `tenant_alpha`) to view records where `tenant_id = 'default'`, whereas `PostgresEvidenceRepository` strictly excluded `default` from private tenant queries.
- **Fix:** Updated `_is_accessible`:
  ```python
  if clean_tenant in ("default", "public"):
      return rec_tenant in (None, "", "public", "default")
  return rec_tenant in (clean_tenant, "public")
  ```
- **Verification:** Verified via `tests/phase17_2_17/test_tenant_scope_semantics.py::TestInMemoryTenantScopeSemantics::test_get_records_by_ids_semantics`.

---

### Remediation Item 2: Null-Byte Injection Protection Across All Methods
- **Target File:** `services/retrieval/repository_contract.py` (`PostgresEvidenceRepository` & `InMemoryEvidenceRepository`)
- **Finding:** Supplying a tenant ID with embedded NUL characters (e.g. `tenant\x00malicious`) caused PostgreSQL to crash the transaction with `psycopg.DataError: PostgreSQL text fields cannot contain NUL (0x00) bytes`.
- **Fix:** Added fail-closed input sanitization across all query and mutation methods:
  ```python
  if not clean_tenant or "\x00" in clean_tenant:
      return None  # or [] / raise EvidenceRepositoryError
  ```
- **Verification:** Verified via `tests/phase17_2_17/test_tenant_scope_semantics.py::TestPostgresTenantScopeSemantics::test_pg_malicious_tenant_identifier_rejection`.

---

### Remediation Item 3: Phase 17.2.17 Documentation Corrections
- **Target Files:**
  - `reports/phase17_2_17/cloud_sql_readiness.md`
  - `reports/phase17_2_17/postgresql_compatibility.md`
  - `reports/phase17_2_17/pgvector_compatibility.md`
  - `reports/phase17_2_17/risk_register.md`
  - `reports/phase17_2_17/phase17_2_17_master_report.md`
- **Correction:** Replaced outdated statement that Cloud SQL PostgreSQL 18 is in Preview with verified official documentation confirming **General Availability (GA)**.
- **Verification:** Web search and official Google Cloud documentation citations added with exact URLs and retrieval timestamps.
