# TASK F — GROUNDED LLM SYNTHESIS REPORT
**System:** Terra Trace Multi-Agent Subsystem  
**Module:** `packages/agents/synthesizer.py`  
**Phase:** 16 (Multi-Agent Foundation & Grounded LLM Synthesis)  
**Date:** 2026-11-18  

---

## 1. EVIDENCE GROUNDING ARCHITECTURE

Task F implements `GroundedSynthesizer` to replace hardcoded template strings with structured, evidence-grounded answer generation while upholding the non-bypassable `PolicyGateEngine` invariant.

```
+---------------------------------------------------------------------------------------------------+
|                                  GROUNDED SYNTHESIS PIPELINE                                      |
|                                                                                                   |
|  [Agent Findings & Evidence References]                                                           |
|        |                                                                                          |
|        v                                                                                          |
|  [Extract Atomic Claims & Match Against Evidence IDs]                                             |
|        |                                                                                          |
|        +--> VERIFIED: Claim strictly backed by published EvidenceRecord ID in ledger.             |
|        +--> PARTIALLY_SUPPORTED: Backed by single source or minor missing parameters.             |
|        +--> CONTRADICTED: Disagreement between agents (flags abstention).                         |
|        +--> UNSUPPORTED: Lacks grounding citation -> Excluded from final published claims.        |
|        +--> INSUFFICIENT_EVIDENCE: No matching records -> Explicit uncertainty disclosure.        |
|        |                                                                                          |
|        v                                                                                          |
|  [Construct Candidate GroundedAnswer (Summary, SynthesizedClaims, GroundedCitations)]             |
|        |                                                                                          |
|        v                                                                                          |
|  [PolicyGateEngine Independent Deterministic Verification]                                        |
|        |                                                                                          |
|        +--> can_publish = True  --> Release Grounded Answer                                       |
|        +--> can_publish = False --> Block Fail-Closed & Release Sanitized Fallback                |
+---------------------------------------------------------------------------------------------------+
```

---

## 2. STRUCTURED CLAIM SPECIFICATION

Every factual assertion is modeled as an atomic `Claim` or `SynthesizedClaim`:

```python
class SynthesizedClaim(BaseModel):
    claim_id: str
    claim_type: ClaimType = ClaimType.FACT
    text: str
    evidence_ids: List[str]  # Non-empty list of verified ledger IDs
```

### Publication Rules:
1. **Zero Hallucinated Citations:** If a citation references an `evidence_id` absent from the ledger, `PolicyGateEngine` halts publication immediately (`IssueCode.UNKNOWN_EVIDENCE_ID`).
2. **Honest Negative Finding:** When a query yields no records, the system reports `MatchStatus.NO_MATCH` without fabricating claims.
3. **Contradiction Abstention:** When conflicting evidence exists between domains, `abstention=True` and `MatchStatus.INSUFFICIENT_EVIDENCE` are enforced.
4. **Clinical Boundary:** No medical diagnosis or prescription claim can be published.
