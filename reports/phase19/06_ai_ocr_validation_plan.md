# Phase 19.5 — AI & Physical OCR Validation Plan

**Live Gemini Inference Status:** **NOT RUN** (`GEMINI_API_KEY` / `TERRA_GEMINI_API_KEY` unset locally; live paid API calls prohibited without owner authorization).  
**Physical OCR Dataset Accuracy Status:** **BLOCKED (`NO_IMAGES`)** (`0` physical image files on disk inside `tests/fixtures/images/`, verified via `scripts/evaluate_ocr.py` -> [phase19_ocr_eval_probe.json](file:///D:/Terra_ai/terra-trace/reports/phase19/evidence/phase19_ocr_eval_probe.json)).  
**Tesseract Host Binary Status:** Available locally (`tesseract v5.5.3.20260724` with languages `eng`, `osd`, `vie`).

---

## 1. Existing Mocked/Deterministic Coverage vs Real-World Validation Plan

Synthetic or mocked unit tests validate code contracts and fail-closed safety guards, **never** real-world accuracy. Both layers are separated explicitly below:

| Validation Domain | Local Contract / Unit Verification (`PASS`) | External / Real-World Validation Suite & Protocol (`NOT RUN` / `BLOCKED`) |
|---|---|---|
| **Gemini Provider Integration** | `packages/providers/llm.py` (`GeminiRESTProvider`, `ModelTaskRouter`, `resolve_active_model`), `tests/test_llm_provider_adapter.py` (`19/19` passed) | **Status: NOT RUN.** With authorized staging `GEMINI_API_KEY`, execute controlled single-query & multi-task routing probe (`gemini-2.0-flash`, `gemini-2.0-flash-lite`), verifying HTTP `200`, `TokenCostAccountant` cost bounds, and `/health/llm` `active_mode=CLOUD`. |
| **Timeout & Retry Behavior** | `GeminiRESTProvider` bounded retries + `compute_jittered_backoff()` verified via mocked timeouts (`test_timeout_transient_error_is_retried_up_to_max`, `test_retry_exhaustion_halts_fail_closed`) | **Status: NOT RUN.** Against staging API or fault-injecting HTTP proxy, verify request timeout ceiling (`timeout_seconds=15.0`), max retry count (`max_retries=2`), and clean fail-closed fallback without worker starvation. |
| **Circuit Breaker** | `CircuitBreaker` (`CLOSED -> OPEN -> HALF_OPEN -> CLOSED`), isolated per-app telemetry (`app_state["llm_circuit_breaker"]`) verified locally | **Status: NOT RUN.** Simulate 3 consecutive upstream HTTP 5xx faults in staging to verify `/health/llm` transitions `CLOSED -> OPEN` within `30.0s` cooldown and recovers cleanly via `HALF_OPEN` canary. |
| **Rate Limiting (HTTP 429)** | `LLMRateLimitError` & `Retry-After` backoff + automatic transient fallback (`enable_fallback=True`) verified in mocked tests (`test_rate_limit_error_with_retry_after`) | **Status: NOT RUN.** Replay burst quota test against staging API or rate-limit sandbox confirming `Retry-After` respect and fallback to `gemini-2.0-flash-lite` without key leakage. |
| **Invalid API Responses** | `LLMOutputValidationError`, `>64KB` response ceiling (`test_oversized_response_rejected`), `SafeLLMParser` DAG cycle & hallucinated citation blocking (`tests/test_llm_provider_adapter.py`) | **Status: NOT RUN.** Replay malformed/truncated/prompt-injected live model responses through `SafeLLMParser` & `PolicyGateEngine`, confirming deterministic rejection & audit logging. |
| **Evidence Provenance** | `EvidenceRecord` (`SHA-256 raw_artifact_hash`, `ExtractionMethod.VLM_EXTRACTOR`, `ReviewStatus.RAW`), `PolicyGateEngine` independent blocking (`tests/test_audit_integrity.py`) | Verify end-to-end persistence in staging Cloud SQL that unverified extracted fields remain `RAW` and never overwrite `VERIFIED`/`PUBLISHED` evidence. |
| **OCR Extraction Accuracy (CER/WER)** | `PhysicalOCREvaluationHarness` magic-byte validation (`SafeImageValidator`), NFC Unicode normalization, and Levenshtein CER/WER math verified (`tests/test_vision_extraction.py`, `tests/test_vision_ingestion.py`) | **Status: BLOCKED (`NO_IMAGES`).** Capture the `20` physical packaging photographs defined in `tests/fixtures/images/manifest.json` (`is_synthetic: false`, no PII) and run: `python scripts/evaluate_ocr.py --dataset-dir tests/fixtures/images --engine tesseract --output reports/ocr_evaluation_results.json`. Release targets: macro CER `<= 5%`, WER `<= 15%`, >= `10` physical samples. |
| **Packaging Label Extraction** | `VisionExtractionService.extract_from_raw_ocr` parses LOT, Barcode (EAN/GTIN), NSX, HSD, Ingredients, Product, Brand, preserving ambiguous `0/O`, `1/I`, `8/B` characters verbatim | Verify exact-match extraction on real photographs (`carton`, `curved_bottle`, `reflective_foil`, `blister_pack`) via `compute_field_accuracy()` against `manifest.json` (`lot_decode_rate`, `barcode_decode_rate >= 98%`). |
| **Unit Normalization** | `services/exposure/unit_converter.py` (`normalize_concentration`, `normalize_dose`) + NaN/Inf/negative/zero-denominator guards verified (`tests/test_phase12e_exposure_assessment.py` `17/17` + `test_phase18_hardening_and_domain.py`) | Validate extracted real label concentrations/units (`%`, `mg/kg`, `mg/L`, `ppm`, `ppb`) end-to-end against toxic/reference benchmark conversions ensuring incompatible media units fail closed (`None, None`). |
| **Confidence Thresholds** | `FieldConfidence` (`HIGH`, `MEDIUM`, `LOW`) + `build_evidence_record()` assigns `ocr_extraction = 0.90` (clean) vs `0.45` (when review required) | Calibrate optical confidence thresholds on real `tesseract` `eng+vie` outputs across clear vs glare/curved packaging categories without tuning thresholds on synthetic data. |
| **Human Review Escalation** | `needs_human_review = bool(warnings) or (lot_or_barcode is None and barcode is None)` triggers on empty input, missing identifiers, or ambiguity flags (`0/O`, `1/I`) | Verify all real photographs with reflective glare, 2-digit dates, or alphanumeric `O`/`I` ambiguities deterministically set `needs_human_review=True` and remain gated by `PolicyGateEngine`. |

---

## 2. Explicit Non-Fabrication Notice

- **Live Gemini API accuracy / latency:** **NOT RUN** (no invented numbers).
- **Physical packaging OCR CER / WER / barcode decode rate:** **BLOCKED (`NO_IMAGES`)** (existing `0` real photographs in `tests/fixtures/images/`; mocked/synthetic unit tests are explicitly barred from certifying production OCR accuracy via `SYNTHETIC_ONLY` guard in `ocr_harness.py`).
