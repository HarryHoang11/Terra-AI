# Phase 17.2.10 Defect Remediation Log

**Audit Target:** Terra AI / Terra Trace  
**Auditor:** Principal Software Architect & Application Security Auditor  
**Date:** November 21, 2026  
**Status:** **6 DEFECTS IDENTIFIED & FULLY REMEDIATED**

---

## 1. Summary of Remediated Findings

| Defect ID | Severity | Component | Issue Description | Remediation Status |
| :--- | :--- | :--- | :--- | :--- |
| **FINDING-PUB-TENANT-01** | HIGH | `packages/orchestrator/publisher.py` | `publish_answer()` omitted `tenant_id` during evidence lookup and failed to populate `evidence_tenants` | **VERIFIED FIXED** |
| **FINDING-RAG-TENANT-01** | MEDIUM | `services/retrieval/` | `SemanticRetrievalService.search()` and `AdaptiveRetrievalEngine.retrieve()` lacked tenant scoping | **VERIFIED FIXED** |
| **FINDING-PUB-VERDICT-01**| MEDIUM | `packages/orchestrator/publisher.py` | `VerifierDecision.REVISE` was mapped to `BLOCKED` instead of `REQUIRES_REVIEW` in `authorize_publication()` | **VERIFIED FIXED** |
| **FINDING-ROUTER-01** | LOW | `packages/providers/llm.py` | `ModelTaskRouter.route()` classmethod was missing, breaking automated model task selection | **VERIFIED FIXED** |
| **FINDING-CRITIC-01** | LOW | `packages/agents/critic.py` | `CritiqueIssue.remediation_suggestion` required without default, raising Pydantic validation errors | **VERIFIED FIXED** |
| **FINDING-UNCERTAINTY-01**| LOW | `packages/orchestrator/adaptive_reasoning.py` | Uncertainty notes omitted explicit `(Contradiction penalty -0.30 applied)` string | **VERIFIED FIXED** |

---

## 2. Detailed Technical Remediations

### 2.1 FINDING-PUB-TENANT-01: Multi-Tenant Publication Scoping
- **Code Change in `packages/orchestrator/publisher.py`:**
  ```python
  # Extracted request tenant
  req_tenant = request.tenant_context.get("tenant_id") if request.tenant_context else None
  
  # Scoped evidence lookup
  needed_records = self.evidence_repository.get_records_by_ids(needed_ids, tenant_id=req_tenant)
  
  # Populated evidence_tenants in tenant context for centralized authorization
  rec_tenants = list({getattr(r, "tenant_id", None) for r in evidence_registry.values() if getattr(r, "tenant_id", None)})
  if rec_tenants and "evidence_tenants" not in tenant_ctx:
      tenant_ctx["evidence_tenants"] = rec_tenants
  ```
- **Regression Test:** `tests/phase17_2_10/test_production_security_independent.py::test_tenant_own_evidence_publication_succeeds` and `test_cross_tenant_evidence_publication_blocked_with_no_leakage`.

### 2.2 FINDING-RAG-TENANT-01: RAG Multi-Tenant Filtering
- **Code Change in `services/retrieval/semantic_retrieval.py` & `adaptive_selector.py`:**
  - Added `tenant_id: Optional[str] = None` to `SemanticRetrievalService.search()`.
  - Added `tenant_id: Optional[str] = None` to `AdaptiveRetrievalEngine.retrieve()` and passed to `_retrieve_exact_identifier()`, `_retrieve_domain_aware()`, and `_retrieve_hybrid_semantic()`.
- **Regression Test:** `test_semantic_retrieval_tenant_filtering` and `test_adaptive_retrieval_tenant_scoping`.

### 2.3 FINDING-PUB-VERDICT-01: Revise Decision Mapping
- **Code Change in `packages/orchestrator/publisher.py`:**
  ```python
  v_verdict = (
      PublicationVerdict.REQUIRES_REVIEW
      if gate_result.decision == VerifierDecision.REVISE
      else PublicationVerdict.BLOCKED
  )
  ```
- **Regression Test:** `test_authorize_publication_revise_maps_to_requires_review`.

### 2.4 FINDING-ROUTER-01: Model Task Router Route Method
- **Code Change in `packages/providers/llm.py`:**
  ```python
  @classmethod
  def route(cls, task_type: TaskType | str) -> str:
      """Route a TaskType enum or string to its configured model name."""
      if isinstance(task_type, str):
          try:
              task_type = TaskType(task_type.lower())
          except ValueError:
              return "gemini-2.5-flash"
      mapping = {
          TaskType.CRITIQUE: "gemini-2.5-pro",
          TaskType.SYNTHESIS: "gemini-2.5-pro",
          TaskType.VERIFICATION: "gemini-2.5-pro",
          TaskType.ROUTING: "gemini-2.5-flash",
          TaskType.FAST_EXTRACT: "gemini-2.5-flash",
      }
      return mapping.get(task_type, "gemini-2.5-flash")
  ```
- **Regression Test:** `test_model_task_router_route_all_task_types`.

### 2.5 FINDING-CRITIC-01: CritiqueIssue Default Value
- **Code Change in `packages/agents/critic.py`:**
  ```python
  remediation_suggestion: str = Field(default="", description="Optional suggestion to fix the issue.")
  ```
- **Regression Test:** `test_critique_issue_optional_remediation_suggestion`.

### 2.6 FINDING-UNCERTAINTY-01: Contradiction Penalty Note Formatting
- **Code Change in `packages/orchestrator/adaptive_reasoning.py`:**
  Appended `" (Contradiction penalty -0.30 applied)"` to `uncertainty_notes` when conflicting evidence records are identified.
- **Regression Test:** `test_contradiction_uncertainty_penalty_deterministic`.
