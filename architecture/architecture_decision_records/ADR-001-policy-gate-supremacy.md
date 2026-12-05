# ADR-001: Deterministic Policy Gate Supremacy

- **Status:** Accepted (Active)
- **Context:** Multi-agent LLM ensembles and RAG retrievers can hallucinate lot safety verdicts, cite fabricated evidence IDs, or confuse lack of recall records with safety clearance.
- **Decision:** Publication authority resides exclusively in deterministic Python code inside `services/verifier/policy_gate.py`. LLM outputs and Critic votes act strictly as advisory signals and cannot override blocked `VerificationChecks`.
- **Consequences:** Increases safety and auditability under 21 CFR Part 11 / EU GMP Annex 11; requires maintaining deterministic rules alongside AI prompt evolutions.
