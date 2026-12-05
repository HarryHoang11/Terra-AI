# PHASE 17.2.7 — REPORT 03: ADVANCED REASONING, DEPENDENCY PLANNING & CONTRADICTION RESOLUTION

## 1. Executive Summary

Phase 17.2.7 upgraded Terra Trace from single-step heuristic matching into a compound reasoning system capable of:
1. Multi-step plan generation with explicit dependency directed acyclic graphs (`depends_on`).
2. Dual-hypothesis generation and contrastive evaluation when evidence sources conflict.
3. Principled contradiction resolution weighting authoritative regulatory oversight over commercial self-attestation.
4. Calibrated epistemic status assignment (`DIRECTLY_VERIFIED`, `STRONGLY_SUPPORTED`, `WEAKLY_SUPPORTED`, `INFERRED`, `CONTRADICTED`, `UNKNOWN`).

---

## 2. Multi-Step Dependency-Aware Planning

In real-world compliance workflows, a single query often spans multiple interdependent domain queries. For example, verifying whether a cosmetic batch is safe requires:
- **Step 1 (Product Traceability):** Extract formula ingredients and lot batch number from packaging.
- **Step 2 (Substance Toxicology):** Check whether extracted preservatives exceed regulatory limits. Depends on Step 1.
- **Step 3 (Regulatory Recalls):** Check national recall lists for active suspension orders. Depends on Step 1.

### Step Definition & Execution DAG:
```python
class AdaptivePlanStep(BaseModel):
    step_id: str
    domain: DomainID
    action: str
    parameters: Dict[str, Any]
    depends_on: List[str] = Field(default_factory=list)
    executed: bool = False
    results_count: int = 0
```
The `AdaptiveReasoningEngine` resolves steps topologically. Steps with unresolved prerequisites are blocked from execution until upstream evidence has been retrieved and verified.

---

## 3. Hypothesis Generation & Contradiction Resolution

A critical failure mode of standard LLM RAG pipelines is hallucinating harmony when given contradicting documents (e.g., combining a positive lab report and a negative recall notice into an ambiguous synthesis).

### The Dual-Hypothesis Protocol:
When evidence contains both compliance claims (e.g. Manufacturer Certificate of Analysis) and adverse notices (e.g. Ministry of Health recall order), the engine automatically constructs competing hypotheses:

1. **Hypothesis $H_1$ (Manufacturer Self-Attestation):**
   - *Description:* Product complies with declared safety specs per initial batch release COA.
   - *Authority Weight:* 0.60
   - *Temporal Status:* Prior testing / Release date
   - *Verdict:* Superseded
2. **Hypothesis $H_2$ (Regulatory Recall & Post-Market Surveillance):**
   - *Description:* Product contaminated / failed post-market inspection; active recall decree issued.
   - *Authority Weight:* 1.00
   - *Temporal Status:* Subsequent enforcement / Post-market finding
   - *Verdict:* Upheld & Active

### Resolution Invariant:
$$\text{Authority}(\text{Ministry of Health}) = 1.00 > \text{Authority}(\text{Commercial Factory}) = 0.60$$
When $H_1$ and $H_2$ conflict:
- $H_2$ is formally upheld.
- $H_1$ is marked superseded.
- The synthesis explicitly documents the discrepancy, sets `epistemic_status = EpistemicStatus.CONTRADICTED`, and attaches an explanatory notice in `uncertainty_notes`.

---

## 4. Epistemic Status Spectrum

| Epistemic Status | Operational Meaning | Policy Gate Prerequisite |
| :--- | :--- | :--- |
| `DIRECTLY_VERIFIED` | 100% exact identifier match against verified database record | Citation & ID verification verified |
| `STRONGLY_SUPPORTED` | Multi-evidence corroboration from high-authority sources | No ungrounded claims permitted |
| `WEAKLY_SUPPORTED` | Inferred from partial or secondary contextual evidence | Confidence bounded $\le 0.65$ |
| `INFERRED` | Multi-hop cross-domain deduction | Explicit reasoning summary required |
| `CONTRADICTED` | Conflicting documents detected; resolved via authority hierarchy | Uncertainty notes mandatory; confidence $\le 0.45$ |
| `UNKNOWN` | No supporting evidence in ledger; principled abstention | Publication blocked or clean abstention returned |
