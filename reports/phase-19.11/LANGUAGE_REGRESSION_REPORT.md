# TERRA AI — PHASE 19.11 LANGUAGE REGRESSION REPORT

**Component Audited:** [language_controller.py](file:///D:/Terra_ai/terra-trace/packages/orchestrator/language_controller.py)  
**Test Evidence:**  
- [05_full_offline_and_security_regression.log](file:///D:/Terra_ai/terra-trace/reports/phase-19.11/evidence/05_full_offline_and_security_regression.log)  
- [06_live_ollama_phase_19_11.log](file:///D:/Terra_ai/terra-trace/reports/phase-19.11/evidence/06_live_ollama_phase_19_11.log)  

---

## 1. Mixed-Language & Default Policy Verification

| Scenario | Test Case / Verification | Outcome |
|---|---|---|
| Vietnamese default & mixed technical input (`"Hãy giải thích timeout error khi gọi API local bằng tiếng Việt"`) | `test_mixed_language_dominant_selection_and_resource_telemetry` | Detected `vi` cleanly; Vietnamese response enforced. |
| English query with Vietnamese domain term (`"Please analyze the thu hồi recall notice for product batch LOT-2026 in English"`) | `test_mixed_language_dominant_selection_and_resource_telemetry` | Weighted score selected `en`; English response enforced without translating `LOT-2026`. |
| Unrequested Chinese/CJK character rejection & technical-span preservation (`SafeLLMParser.strip_thinking_blocks` + `validate_output`) | `test_language_controller_detection_switching_and_chinese_suppression`, `EVAL-01..EVAL-06` | Passed (`0` unrequested CJK leakage; code spans, lot IDs, and URLs preserved). |
| Explicit language override in live Ollama E2E (`explicit_language="vi"` and `explicit_language="en"`) | `test_live_phase_19_11_complex_recall_decomposition_and_verification`, `test_live_phase_19_11_english_grounded_cache_and_anti_fabrication` | Both passed (`language == "vi"` and `language == "en"`, `<think>` never leaked). |
| Post-generation QC & bounded language rewrite (`max_output_correction_retries=2`) | `test_output_quality_controller_bounded_retry_and_json_repair` | Retried cleanly once (`retries_used == 1`), stripped `<think>`, passed schema + language checks. |
