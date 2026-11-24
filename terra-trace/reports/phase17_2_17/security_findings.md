# SECURITY FINDINGS & REMEDIATION LOG
**Phase:** 17.2.17  
**Project:** Terra AI / Terra Trace  
**Repository:** `D:\Terra_ai\terra-trace`

---

## 1. Inventory of Discovered Findings

| Finding ID | Severity | Component | Root Cause | Status |
| :--- | :---: | :--- | :--- | :---: |
| **SEC-17.2.17-01** | **HIGH** | `services/retrieval/repository_contract.py` (`sanitize_error_message`) | Error message sanitizer only scrubbed URL passwords (`:pass@`), leaving Google / Gemini API keys (`AIzaSy...`) and Bearer tokens exposed in exception logs. | **REMEDIATED** |
| **SEC-17.2.17-02** | **MEDIUM** | `services/retrieval/repository_contract.py` (`PostgresEvidenceRepository`) | If `tenant_id` was passed as `None`, `PostgresEvidenceRepository` omitted the `WHERE tenant_id` clause, returning records across all tenants. | **REMEDIATED** |
| **SEC-17.2.17-03** | **MEDIUM** | `services/retrieval/repository_contract.py` (`PostgresEvidenceRepository`) | Empty string `""` or whitespace `"   "` tenant IDs were treated as falsy, bypassing tenant predicate. | **REMEDIATED** |
| **SEC-17.2.17-04** | **LOW** | `scratch/staging_server_instrumented.py` (`SecurityMiddleware`) | Lacked request payload body size ceiling, leaving server vulnerable to memory exhaustion DoS from oversized uploads. | **REMEDIATED** |

---

## 2. Detailed Remediation Evidence

### Finding SEC-17.2.17-01: API Key & Secret Disclosure in Error Sanitizer
- **Affected File:** `services/retrieval/repository_contract.py` (Line 179)
- **Remediation:** Upgraded `sanitize_error_message` with regular expressions redacting Google API keys (`AIza[0-9A-Za-z-_]{35}`), `key=...`, `token=...`, `secret=...`, and `Bearer ...` tokens.
- **Verification:** Verified by `tests/phase17_2_17/test_security_regression_independent.py::test_secret_scrubbing_sanitizes_credentials` (PASSED).

### Finding SEC-17.2.17-02 & 03: PostgreSQL Repository Tenant Scoping Gaps
- **Affected File:** `services/retrieval/repository_contract.py` (Lines 1107–1300)
- **Remediation:** 
  1. If `tenant_id is None`: Restrict query strictly to public/default records:
     `WHERE (tenant_id = 'public' OR tenant_id = 'default' OR tenant_id IS NULL)`.
  2. If `tenant_id` is empty string or whitespace: Return empty list / `None` immediately (fail-closed).
  3. `delete`: Disallow deleting private tenant records if `tenant_id` context is missing or mismatched.
- **Verification:** Verified by `tests/phase17_2_17/test_tenant_isolation_independent.py::test_pagination_and_vector_scoping_on_postgres` (PASSED).
