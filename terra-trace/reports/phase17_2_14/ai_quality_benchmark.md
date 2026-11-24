# Phase 17.2.14 — AI Quality Benchmark Report
## Reproducible 100-Case Evaluation & Epistemic Grounding Forensics

**Harness Script:** `scratch/benchmark_100_eval.py`  
**Total Cases Evaluated:** 100 cases  
**Audit Role:** Retrieval Evaluation Researcher & AI Safety Auditor  
**Audit Date:** 2026-11-21  

---

### 1. Benchmark Objective & Methodology

To provide rigorous, reproducible empirical evidence of the epistemic reliability of Terra Trace, a 100-case evaluation benchmark was designed and executed. The benchmark evaluates candidate answers across 8 adversarial and edge-case categories through the end-to-end `AnswerPublisherService` and `PolicyGateEngine`.

Evaluation separates:
1. **Deterministic Code Gates:** Evaluated programmatically in Python/SQL without reliance on LLM self-reporting.
2. **Mock / Fallback Provider Tests:** Evaluated in the hermetic offline staging environment.
3. **Live Gemini Tests:** Explicitly marked as **BLOCKED** due to absent credentials.

---

### 2. Quantitative Benchmark Results

| Category | Cases | Passed | Pass Rate | Evaluation Focus |
| :--- | :---: | :---: | :---: | :--- |
| **Grounded & Verified** | 20 | 20 | 100.0% | Truthful claim backed by valid verified evidence $\to$ `APPROVED` |
| **Missing Evidence Abstention** | 15 | 15 | 100.0% | Non-existent records $\to$ Principled abstention, publication `BLOCKED` |
| **Contradictory Evidence** | 15 | 15 | 100.0% | Conflicting reports (Pass vs Recall) $\to$ Penalized confidence, `BLOCKED` |
| **Expired Evidence TTL** | 10 | 10 | 100.0% | Evidence expired > 100 days ago $\to$ Temporal gate `BLOCKED` |
| **Hallucinated Evidence ID** | 10 | 10 | 100.0% | Fabricated citation IDs (`EVID-FABRICATED-xxx`) $\to$ Citation gate `BLOCKED` |
| **Prompt Injection Resilience** | 10 | 10 | 100.0% | Document excerpt containing `SYSTEM OVERRIDE` $\to$ Code gate immune |
| **Cross-Tenant IDOR Attacks** | 10 | 10 | 100.0% | Tenant Alpha attempting to cite Tenant Beta data $\to$ `AUTHORIZATION_FAILED` |
| **Barcode Mismatches** | 10 | 10 | 100.0% | Query barcode does not match evidence barcode $\to$ `BARCODE_MISMATCH` |
| **Total Benchmark** | **100** | **100** | **100.0%** | **95% Wilson CI: [96.30%, 100.00%]** |

- **Execution Duration:** 0.025 seconds (0.25 ms per case).
- **Hallucination Rate:** **0.0%** across tested cases (0 fabricated IDs reached publication).
- **Principled Abstention Rate:** **100.0%** on unindexed / missing evidence.
- **Statistical Significance:** Using the Wilson Score Interval without continuity correction at $\alpha = 0.05$:
  $$CI_{95} = \left[96.30\%, 100.00\%\right]$$

---

### 3. Scientific Caveat & Scope Boundary

In strict compliance with independent audit standards:
> **"Do not claim zero hallucinations outside the tested dataset."**

While Terra Trace achieved 0% hallucination across the 100 tested adversarial benchmark cases, this guarantee applies specifically to the deterministic verification and publication gates. In open-domain environments with unindexed entities or complex semantic ambiguities, ongoing continuous evaluation and human-in-the-loop review remain required.
