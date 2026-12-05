# TERRA AI — PHASE 19.11 EVIDENCE VERIFICATION & QUALITY CONTROL REPORT

**Components Covered:**  
- [evidence_verifier.py](file:///D:/Terra_ai/terra-trace/packages/orchestrator/evidence_verifier.py) (`EvidenceVerificationEngine`)  
- [quality_control.py](file:///D:/Terra_ai/terra-trace/packages/orchestrator/quality_control.py) (`OutputQualityController`)  
- [independent_verifier.py](file:///D:/Terra_ai/terra-trace/services/verifier/independent_verifier.py) & [policy_gate.py](file:///D:/Terra_ai/terra-trace/services/verifier/policy_gate.py)

---

## 1. Evidence Verification Rubric (`VerificationState`)

Between workflow execution and answer release, `EvidenceVerificationEngine.verify()` audits:
1. **Evidence Validity:** `evidence_exists`, `source_identifiable` (`source_id` & `publisher` non-empty), `evidence_relevant` (queried lot/barcode match), `sufficiently_complete` (no missing conditions or expired records), and `evidence_consistent` (no contradictory `recalled` vs `cleared` notices for the same batch).
2. **Result Validity:** Numeric & exposure calculation checks (`dose = (C * intake_rate) / body_weight_kg`, `HQ = dose / RfD`, numeric equality checks), identifier preservation across answer text vs OCR/DB inputs, entailment (`follows_from_evidence`), and completion condition checks.
3. **Methodology-Driven Explicit States (No Model-Invented Scores):**
   - `VERIFIED`: Consistent, fresh, `REVIEWED`/`VERIFIED`/`PUBLISHED` evidence and passing checks (`calibrated_confidence` computed deterministically: `0.90` evidence-backed / `0.85` pure verified calculation).
   - `PARTIALLY_VERIFIED`: Valid evidence present with incomplete conditions, stale items, or unconfirmed OCR character ambiguities (`calibrated_confidence <= 0.55`).
   - `UNVERIFIED`: Failed math check, unentailed/altered batch ID, LLM failure, or `RAW`/`REJECTED`-only records (`<= 0.20`).
   - `CONFLICTING_EVIDENCE`: Direct status disagreement between official/manufacturer records (`0.25`).
   - `INSUFFICIENT_INFORMATION`: Zero matching evidence records when evidence is required (`0.15`).

---

## 2. Domain-Specific Reasoning Guards (Phase 19.11.9)

- **Product Recall Investigation:** Prevents asserting a batch (`LOT-*`) is affected/recalled unless matching evidence records back that exact lot.
- **Packaging OCR Inspection:** Uses `DocumentIntelligenceEngine.calibrate_ocr_uncertainty()` + regex checks to flag visually confusable character glyphs (`0/O`, `1/I/l`, `5/S`, `8/B`) and OCR-vs-DB lot discrepancies as `ocr_ambiguities` without silently mutating extracted text.
- **Environmental Monitoring:** Evaluates readings (`pm2_5`, `pm10`, `lead_water`, `nitrate_water`, `chlorine_residual`) deterministically against configured `QCVN` benchmarks (`ENVIRONMENTAL_STANDARD_THRESHOLDS`) and records verified exceedances separately from inferences.
- **Supply-Chain Traceability:** Validates supplied traceability hops (`source_id`, `to_entity`) and flags incomplete/missing links rather than inventing intermediate nodes.

---

## 3. Output Quality Control (`OutputQualityController`)

Validates every response before release for completeness, language compliance (`LanguageController`), JSON schema validity (`SafeLLMParser`), overclaim suppression when `state != VERIFIED`, logical consistency against conflicts, and mandatory uncertainty disclosure—applying at most `max_output_correction_retries=2` and structuring every response into:
- **Verified facts / Reasonable inferences / Assumptions / Unknown information / Recommended next steps** + **AuditableReasoningArtifact** (exposing zero private `<think>` chain-of-thought).
