# Phase 17.2.10 Policy Gate & Publication Safety Audit

**Audit Target:** Terra AI / Terra Trace  
**Auditor:** Principal Software Architect & Application Security Auditor  
**Date:** November 21, 2026  
**Status:** **PASSED / ZERO BYPASS VULNERABILITIES**

---

## 1. Centralized Publication Authorization Architecture

Prior audits highlighted the risk of distributed publication checks leading to inconsistent policy enforcement. In Phase 17.2.9 and hardened in Phase 17.2.10, publication authorization was strictly consolidated into a single pure function:

```python
def authorize_publication(
    gate_result: Optional[VerificationResult],
    critic_result: Optional[Any] = None,
    candidate_answer: Optional[GroundedAnswer] = None,
    tenant_context: Optional[Dict[str, Any]] = None,
    verifier_result: Optional[Any] = None,
    safe_fallback_text: str = SAFE_FALLBACK_ADVISORY,
) -> PublicationAuthorization:
```

### 1.1 The Six Mandatory Invariants
1. **Invariant 1 (Gate Approval):** `gate_result` must not be `None`, must have `decision == VerifierDecision.PASS`, and `publication_recommendation == PublicationRecommendation.PUBLISH`.
2. **Invariant 2 (Critic Non-Rejection):** If `critic_result` is present, its verdict must not be `REJECTED`.
3. **Invariant 3 (Tier 2 Verifier Pass):** If `verifier_result` is provided, outcome must be `PASS`. Any error or fail outcome returns `authorized=False`.
4. **Invariant 4 (Candidate Answer Integrity):** The candidate answer must not declare `abstention=True`, and `match_status` must not equal `MatchStatus.INSUFFICIENT_EVIDENCE`.
5. **Invariant 5 (Tenant Scoping & Isolation):** `tenant_context` must have `is_authorized=True`, `authorized=True`, and all records cited in `evidence_tenants` must belong to the requesting tenant or be `public`/`default`.
6. **Invariant 6 (Fail-Closed Default):** If any unexpected exception, missing parameter, or ambiguous status occurs, the pipeline defaults to `authorized=False, verdict=PublicationVerdict.BLOCKED` (or `SYSTEM_ERROR`).

---

## 2. Phase 17.2.10 Remediations Applied

### 2.1 Multi-Tenant Own-Evidence Publication & Cross-Tenant Rejection (FINDING-PUB-TENANT-01)
- **Problem:** `AnswerPublisherService.publish_answer()` failed to pass `tenant_id` to `get_records_by_ids()`, causing valid tenant citations to be stripped and rejected as `UNKNOWN_EVIDENCE_ID`.
- **Solution:** 
  - Extracted requesting tenant ID: `req_tenant = request.tenant_context.get("tenant_id")`.
  - Passed `tenant_id=req_tenant` into `get_records_by_ids()`.
  - Populated `evidence_tenants` in `tenant_context` from the loaded records before calling `authorize_publication()`.
- **Result:** Tenants publishing their own private evidence now succeed with `PublicationVerdict.APPROVED`. Tenants attempting to cite foreign tenant evidence are rejected with `PublicationVerdict.AUTHORIZATION_FAILED` and `[SECURITY_ALERT]`.

### 2.2 VerifierDecision.REVISE Mapping
- **Problem:** When PolicyGate returned `VerifierDecision.REVISE`, `authorize_publication()` previously returned `PublicationVerdict.BLOCKED`.
- **Solution:** Correctly mapped `VerifierDecision.REVISE` to `PublicationVerdict.REQUIRES_REVIEW` (with `authorized=False`), allowing downstream review workflows to distinguish between unresolvable hard blocks and recoverable review requests.

---

## 3. Adversarial Policy Gate Bypass Testing

The audit executed adversarial attack scenarios against `AnswerPublisherService`:
- **Uncited Claims:** Prompt syntheses with hallucinated claims lacking citations -> Blocked by PolicyGate.
- **Counterfeit Evidence IDs:** Answer citing fictitious `EVID-FAKE-999` -> Blocked with `UNKNOWN_EVIDENCE_ID`.
- **Critic Veto Override:** Candidate with passing gate but `critic_result.verdict == "REJECTED"` -> Blocked immediately by Invariant 2.
- **Principled Abstention Override:** Candidate answer claiming 0.95 confidence but setting `abstention=True` -> Blocked by Invariant 4.
- **Cross-Tenant Snoop:** Tenant Beta requesting publication citing Tenant Alpha's private evidence -> Blocked by Invariant 5 with `AUTHORIZATION_FAILED`.

In all adversarial test cases, the system emitted the safe fallback advisory `SAFE_FALLBACK_ADVISORY`, and zero unverified or unauthorized text was leaked to the caller.
