# Phase 17.2.4 — Report 03: Claim-to-Evidence Domain Consistency

## Executive Summary

- **Subject:** Cross-Domain Evidence Mapping and Claim Schema Consistency
- **Components:** `packages/schemas/answer.py`, `services/verifier/policy_gate.py`
- **Status:** **VERIFIED COMPLETE & BACKWARD-COMPATIBLE**

---

## 1. Architectural Challenge

In multi-agent multi-domain systems, synthesis often aggregates insights from disparate domains:
- Product Intelligence (batch recall notices, authenticity verification).
- Environmental Intelligence (monitoring station telemetry, AQI, water quality).
- Substance / Chemical Intelligence (CAS Registry, toxicological thresholds, GHS hazards).

Without explicit domain tagging and bidirectional traceability, synthesis claims can easily conflate domains (e.g. stating that a food batch is safe because water quality near the factory was within normal parameters).

---

## 2. Technical Remediation Implementation

Files modified:
- [packages/schemas/answer.py](file:///D:/Terra_ai/terra-trace/packages/schemas/answer.py)
- [services/verifier/policy_gate.py](file:///D:/Terra_ai/terra-trace/services/verifier/policy_gate.py)

### 2.1 Backward-Compatible Schema Extension

In `packages/schemas/answer.py`, `SynthesizedClaim` was extended with an optional domain field:
```python
class SynthesizedClaim(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claim_id: str = Field(..., description="Unique claim identifier within the answer.")
    claim_type: ClaimType = Field(default=ClaimType.FACT, description="Taxonomic type of claim.")
    text: str = Field(..., min_length=5, description="The atomic claim proposition.")
    evidence_ids: List[str] = Field(..., min_length=1, description="Evidence records supporting this claim.")
    confidence: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    domain: Optional[str] = Field(
        default=None,
        description="Optional domain of the claim ('product', 'environmental', 'substance'). Inferred if None.",
    )
```
- Existing callers and serializations omitting `domain` continue to function with zero friction (`default=None`).
- Pydantic's `extra="forbid"` is preserved, maintaining strict schema security.

### 2.2 Bidirectional Domain Verification

In `services/verifier/policy_gate.py`:
1. When `claim.domain` is specified, the policy gate directly verifies that at least one cited evidence record belongs to that specific domain.
2. When `claim.domain` is `None`, the policy gate dynamically runs `_detect_text_domains(claim.text)` to extract semantic domain intent.
3. If a claim asserts propositions from domain $D$, but all backing records in `claim.evidence_ids` belong to an unrelated domain $D'$, publication is vetoed with `IssueCode.UNSUPPORTED_CLAIM`.
4. Contradictory cross-domain claims (e.g., claiming a product is recalled in Claim 1 but safe in Claim 2 based on non-product records) fail closed.
