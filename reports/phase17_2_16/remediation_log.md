# REMEDIATION LOG & CODE MODIFICATIONS
**Phase:** 17.2.16  
**Project:** Terra AI / Terra Trace  
**Repository:** `D:\Terra_ai\terra-trace`

---

## 1. Inventory of Remediations

| ID | Component | File & Lines | Root Cause | Remediation & Fix | Verification |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **REM-17.2.16-01** | Orchestrator Retrieval | `packages/orchestrator/adaptive_reasoning.py` (L318–335) | `try ... except TypeError` caught all internal errors and called repository without `tenant_id`. | Excised unsafe fallback completely. Calls are strictly tenant-scoped. | `test_repository_raising_internal_type_error_fails_closed` PASSED |
| **REM-17.2.16-02** | Repository Protocol | `packages/orchestrator/adaptive_reasoning.py` (L325–345) | No verification that repository supported tenant scoping. | Added `inspect.signature` check. If `tenant_id` is missing, fails closed immediately. | `test_repository_lacking_tenant_scoped_interface_fails_closed` PASSED |
| **REM-17.2.16-03** | Defense-in-Depth Filter | `packages/orchestrator/adaptive_reasoning.py` (L380–395) | No post-retrieval validation of gathered records against query tenant. | Added post-retrieval tenant check discarding mismatched records. | `test_post_retrieval_defense_in_depth_catches_rogue_repo` PASSED |
| **REM-17.2.16-04** | Empty Tenant ID Trap | `packages/orchestrator/adaptive_reasoning.py` (L117–125) | Empty string `tenant_id=""` was falsy, falling back to None. | Explicitly flagged empty/whitespace strings as `__INVALID_EMPTY_TENANT__` (fail-closed). | `test_empty_tenant_id_fails_closed` PASSED |
| **REM-17.2.16-05** | Legacy Test Mocks | `runner.py`, `runner_200.py`, `test_advanced_reasoning.py`, `test_security_audit.py`, `test_adversarial_multi_agent.py` | Mock repositories lacked `tenant_id` in `get_evidence_for_domain`. | Upgraded all mocks to declare and filter by `tenant_id`. | Full regression suite (1,002 tests) PASSED |
| **REM-17.2.16-06** | Cloud SQL PG18 Support | `reports/phase17_2_15/` assumptions | Incorrect assumption that Cloud SQL only supported PG16/17. | Audited official GCP docs: Cloud SQL supports PG18 with pgvector 0.8.5. | Live PG18 script & Architecture Decision A |
| **REM-17.2.16-07** | Request Body Limit | `scratch/staging_server_instrumented.py` (L55–60) | Unbounded request body size vulnerability. | Added 10 MB payload limit check (HTTP 413). | Verified via benchmark |
