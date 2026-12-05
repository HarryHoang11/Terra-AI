# PHASE 17.2.7 — REPORT 11: HONEST TECHNICAL DISCLOSURE & OPERATIONAL CONSTRAINTS

## 1. Executive Summary

In adherence to absolute audit transparency, this report documents all operational constraints, environmental limitations, and boundary conditions identified in Phase 17.2.7.

---

## 2. Identified Operational Constraints

### 1. External Live LLM Connectivity
- **Constraint:** Live LLM integration tests require internet access and a valid `GEMINI_API_KEY`.
- **Mitigation:** In air-gapped or sandbox execution environments, the system operates deterministically via rule-engine fallbacks with circuit breaker protection. The system explicitly records live LLM runs as `BLOCKED (Missing GEMINI_API_KEY)` rather than faking success.

### 2. Standalone OCR Binary Dependencies
- **Constraint:** Full end-to-end optical character recognition from raw uncompressed camera images requires external binaries (Tesseract OCR / PaddleOCR).
- **Mitigation:** A mocked OCR harness provides deterministic testing fixtures. Production deployment scripts must include binary provisioning for production vision workers.

### 3. Dense Vector Fallback Precision
- **Constraint:** In environments without neural embedding endpoints, TF-IDF cosine similarity is utilized as a fallback vector service.
- **Mitigation:** The `AdaptiveRetrievalSelector` assigns higher weight to lexical BM25 matching (2.0 vs 0.5), preventing TF-IDF approximation errors from degrading top-ranked results.
