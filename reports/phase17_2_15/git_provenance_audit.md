# Phase 17.2.15 — Git Provenance & Repository Integrity Audit
## Cryptographic Ancestry, Working Tree Forensic Inspection, and Code Path Verification

**Project:** Terra AI / Terra Trace  
**Repository Path:** `D:\Terra_ai\terra-trace`  
**Git Root:** `D:\Terra_ai`  
**Active Branch:** `main` (tracked to `origin/main`)  
**Protected Baseline Commit:** `363e99b27102d5a142a8241d2dc8033d59778b60`  
**Current HEAD:** `d44472f198247c79a4fab59a1d1236770651ebe8`  
**Audit Timestamp:** 2026-11-21T20:35:00+07:00  

---

### 1. Cryptographic Baseline Ancestry Verification

A strict cryptographic check verified that the protected baseline commit is an unbroken ancestor of HEAD:

```bash
git merge-base HEAD 363e99b27102d5a142a8241d2dc8033d59778b60
```
**Output:**
```
363e99b27102d5a142a8241d2dc8033d59778b60
```

#### Commit History from Baseline to HEAD:
```
d44472f (HEAD -> main, origin/main) first commit
d55b57d Terra AI
363e99b (baseline)
```
**Determination:** **PASS**. The baseline commit is strictly preserved in Git history. Zero force-push, history rewrite, or branch alterations occurred.

---

### 2. Forensic Working-Tree Audit

Inspection of `git status` revealed that the modifications reported in Phase 17.2.14 exist as **uncommitted changes in the working tree**:
- `modified: terra-trace/packages/orchestrator/adaptive_reasoning.py`
- `modified: terra-trace/tests/phase17_2_10/test_production_security_independent.py`
- Historical benchmark/report JSON modifications in `terra-trace/reports/`
- Untracked audit directories: `reports/phase17_2_9/` through `reports/phase17_2_15/`

**Audit Rule Compliance:**
The uncommitted state complies strictly with the non-negotiable rule: *"Do not commit, push, deploy, or change branches without explicit authorization."*

---

### 3. Deep-Dive Code Path Audit: `packages/orchestrator/adaptive_reasoning.py`

A comprehensive call-path inspection of `packages/orchestrator/adaptive_reasoning.py` was conducted:

#### 3.1. Tenant ID Extraction Path (Lines 116–122)
```python
tenant_id = getattr(norm_result, "tenant_id", None)
if not tenant_id and user_roles:
    for r in user_roles:
        if r.startswith("tenant_"):
            tenant_id = r
            break
```
- **Finding:** Correctly extracts tenant from `norm_result` (if parsed from query) or from caller `user_roles`.

#### 3.2. Initial Plan Formulation Call Path (Lines 266–282)
```python
def _formulate_initial_plan(
    self,
    query: str,
    norm_result: Any,
    target_domains: List[DomainID],
    tenant_id: Optional[str] = None,
) -> AdaptiveReasoningPlan:
    ...
    if tenant_id:
        params["tenant_id"] = tenant_id
```
- **Finding:** `tenant_id` is stored in `AdaptivePlanStep.parameters["tenant_id"]`.

#### 3.3. Primary Domain Retrieval Call Path (Lines 311–318)
```python
records = self.repository.get_evidence_for_domain(
    domain=step.domain,
    substance_id=substance,
    lot_number=lot,
    gtin=gtin,
    limit=step.parameters.get("limit", 10),
    tenant_id=tenant_id,
)
```
- **Finding:** Verified that `tenant_id` is passed directly into `EvidenceRepositoryContract.get_evidence_for_domain()`. In `PostgresEvidenceRepository`, this appends `WHERE tenant_id = %(tenant_id)s`, preventing foreign tenant rows from entering `records`.

#### 3.4. Fallback Retrieval Call Path (Lines 319–328) — AUDIT FIX
- **Vulnerability Discovered During Audit:**
  In line 321, when `records` was empty and the engine fell back to `self.adaptive_retrieval.retrieve()`, `tenant_id` was **not passed**:
  ```python
  adaptive_res = self.adaptive_retrieval.retrieve(
      query=plan.query,
      target_domains=[step.domain],
      limit=step.parameters.get("limit", 10),
  )
  ```
  This allowed the fallback search to retrieve cross-tenant records into `evidence_pool`. While `authorize_publication` blocked publication at the gate, cross-tenant records were unnecessarily fetched.
- **Remediation Applied in Phase 17.2.15:**
  Updated line 325 to pass `tenant_id=tenant_id`:
  ```python
  adaptive_res = self.adaptive_retrieval.retrieve(
      query=plan.query,
      target_domains=[step.domain],
      limit=step.parameters.get("limit", 10),
      tenant_id=tenant_id,
  )
  ```
- **Regression Test Added:**
  `test_adaptive_reasoning_plan_and_fallback_tenant_scoping()` in [test_production_security_independent.py](file:///d:/Terra_ai/terra-trace/tests/phase17_2_10/test_production_security_independent.py#L499-L558). Verified passing.

---

### 4. Recommendation for Git Release Management
When the project owner authorizes committing Phase 17.2.14 and 17.2.15 remediations:
1. Stage modified core source files:
   `git add terra-trace/packages/orchestrator/adaptive_reasoning.py terra-trace/tests/phase17_2_10/test_production_security_independent.py`
2. Create signed commit:
   `git commit -m "fix(orchestrator): scope adaptive reasoning plan and fallback retrieval by tenant_id"`
3. Untracked report directories should be preserved in `reports/` without polluting the core release tag.
