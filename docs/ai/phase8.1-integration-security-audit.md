# TERRA AI — PHASE 8.1: INGESTION–OCR INTEGRATION & SECURITY AUDIT REPORT

**Target Monorepo:** `D:\Terra_ai\terra-trace`  
**Git Baseline Commit:** `363e99b27102d5a142a8241d2dc8033d59778b60`  
**Branch:** `master`  
**Verification Date:** 2026-10-24  
**Audit Author:** Senior Application Security Engineer, Computer Vision Engineer & Independent QA Lead  
**Overall Phase 8.1 Verdict:**  
- **Unit & Security Invariants:** **PASS (18 / 18 Ingestion & Security Tests Passed)**  
- **End-to-End Integration Trace:** **PASS (Complete Chain Exercised from Bytes to CER/WER)**  
- **Real Physical Packaging Data:** **UNVALIDATED (0 Physical Image Files in Repository)**  
- **Enterprise Release Gate:** **CONDITIONAL (Stage 6 Honestly BLOCKED [NO_IMAGES], Exit Code 0)**  
- **Full Pytest Regression Suite:** **242 / 242 Passed (11.39s)**  

---

## 1. Executive Summary & Epistemic Separation

Phase 8.1 conducted an independent integration and security audit of the Phase 8 physical packaging label ingestion pipeline, resolving disconnected interfaces, eliminating duplicated validation code, hardening file format verification, and validating the end-to-end trace from raw image bytes to CER/WER evaluation.

### Epistemic Grounding: Verified Facts vs. Remediated Defects vs. Real-World Limitations

| Dimension | Empirical Status / Audit Finding |
| :--- | :--- |
| **VERIFIED FACTS** | 1. `pytest terra-trace/tests/ -v` executes **242 passing tests** (224 baseline + 10 Phase 8 + 8 Phase 8.1 tests) in 11.39s with exit code 0.<br>2. Complete end-to-end trace is tested and verified: `raw image bytes → ingestion validation → metadata & ground truth → EvidenceRecord → OCR/extraction → export to directory → evaluation harness → CER/WER`.<br>3. `scripts/release_gate.py` runs with exit code 0 and status `[CONDITIONAL]` (Stage 6 honestly `[BLOCKED] [NO_IMAGES]`).<br>4. Cryptographic provenance anchors raw image SHA-256 to `EvidenceRecord.raw_artifact_hash`, strictly retaining `ReviewStatus.RAW`. |
| **REMEDIATED DEFECTS** | 1. **Component Disconnection:** `PackagingLabelIngestionService` lacked `export_to_directory()`, leaving it disconnected from `PhysicalOCREvaluationHarness`. Remediated by implementing safe atomic export with path traversal guards.<br>2. **MIME/Extension Spoofing:** A file named `.png` containing JPEG magic bytes was accepted without checking if declared extension matches detected format. Remediated by adding `FORMAT_EXTENSION_MAP` enforcement.<br>3. **Empty Ground Truth Vulnerability:** `PhysicalOCREvaluationHarness` awarded CER=0.0 / WER=0.0 (100% pass) when ground-truth text was empty. Remediated with schema validation and non-empty guards.<br>4. **Duplicated Magic Byte Logic:** `ocr_harness.py` duplicated header checking from `SafeImageValidator`. Refactored to delegate directly.<br>5. **PII Scanner Evasion:** Formatted phone numbers with spaces/dashes (`098-765-4321`) and spaced Citizen IDs bypassed regex checks. Remediated with delimiter-tolerant regex. |
| **UNVALIDATED REAL DATA** | The repository contains **0 physical packaging image files**. Unit tests verify system logic using synthetic in-memory buffers; **no real-world OCR accuracy (CER/WER) is claimed or certified for actual camera images**. |

---

## 2. Actual Integration Call Graph & Trace Analysis

The end-to-end dataflow was traced through all 7 transitions, verifying schemas, types, error behaviors, and operational status:

```mermaid
flowchart TD
    subgraph E2EPipeline["End-to-End Ingestion & Evaluation Trace (Phase 8.1 Verified)"]
        T1["Transition 1: Raw Image Bytes<br>(bytes, file_name)"] --> V1["SafeImageValidator.validate_bytes() & PIL<br>• Magic bytes verified<br>• Size <= 20MB<br>• 200x200 <= Resolution <= 8192x8192<br>• Ext matches magic bytes"]
        
        V1 --> T2["Transition 2: Ingestion Package<br>(SampleMetadata + PackagingGroundTruth)"]
        T2 --> V2["PackagingLabelIngestionService.ingest_sample()<br>• PII scanner (email, phone, CCCD)<br>• Deduplication (SHA-256)<br>• Anti-leakage (cross-split guard)"]
        
        V2 --> T3["Transition 3: EvidenceRecord Construction"]
        T3 --> V3["VisionExtractionService.build_evidence_record()<br>• raw_artifact_hash = SHA-256(bytes)<br>• review_status = ReviewStatus.RAW<br>• extraction_method = VLM_EXTRACTOR"]
        
        V3 --> T4["Transition 4: OCR Inference & Schema Extraction"]
        T4 --> V4["VisionExtractionService.extract_from_image()<br>• Pluggable BaseOCREngine<br>• Decoupled token confidence vs field match"]
        
        V4 --> T5["Transition 5: Directory Export Bridge"]
        T5 --> V5["PackagingLabelIngestionService.export_to_directory()<br>• Symlink & path traversal escape check<br>• Writes image bytes & manifest.json"]
        
        V5 --> T6["Transition 6: Evaluation Harness Ingestion"]
        T6 --> V6["PhysicalOCREvaluationHarness.evaluate_directory()<br>• Scans folder & validates manifest schema<br>• Rejects empty ground truth"]
        
        V6 --> T7["Transition 7: Error Metric Computation"]
        T7 --> V7["compute_cer() & compute_wer()<br>• Symmetrical Unicode NFC normalization<br>• Character & Word Levenshtein alignment<br>• CER <= 0.05, WER <= 0.15 thresholds"]
    end
```

### Detailed Transition Verification Table

| Transition | Source Artifact → Target Artifact | Exact Method & Function | Contract Schema | Implementation & Test Status |
| :--- | :--- | :--- | :--- | :--- |
| **1. Ingestion Validation** | `bytes` → `(fmt, dims)` | `PackagingLabelIngestionService.validate_image_payload()` | `SafeImageValidator.FORMAT_EXTENSION_MAP` | **Implemented & Tested.** Validates magic bytes, file size, min/max dimensions, and extension match. |
| **2. Metadata & Ground Truth** | Ingestion Payload → Validated Package | `SampleMetadata` & `PackagingGroundTruth` | Pydantic (`extra="forbid"`) | **Implemented & Tested.** Rejects extra fields, enforces sample ID regex, and scans for personal data (PII). |
| **3. Evidence Construction** | Package → `EvidenceRecord` | `VisionExtractionService.build_evidence_record()` | `packages.schemas.evidence.EvidenceRecord` | **Implemented & Tested.** Sets `raw_artifact_hash = SHA-256`, `review_status = ReviewStatus.RAW`. |
| **4. OCR / Extraction** | Raw Bytes → Extracted Fields | `VisionExtractionService.extract_from_image()` | `packages.schemas.extraction.OCRExtractionResult` | **Implemented & Tested.** Extracts lots, barcodes, dates; decouples OCR confidence from field accuracy. |
| **5. Directory Export** | Memory Store → Filesystem Directory | `PackagingLabelIngestionService.export_to_directory()` | `services.vision.ocr_harness.OCRDatasetManifest` | **Implemented & Tested in Phase 8.1.** Safely exports images and `manifest.json` preventing path traversal. |
| **6. Dataset Ingestion** | Target Directory → Evaluator | `PhysicalOCREvaluationHarness.evaluate_directory()` | `services.vision.ocr_harness.OCREvaluationReport` | **Implemented & Tested.** Scans image files, validates manifest against schema, rejects empty annotations. |
| **7. Metric Computation** | Hypothesis vs Ground Truth → Metrics | `PhysicalOCREvaluationHarness.compute_cer()` & `compute_wer()` | Float rates ($[0.0, 1.0]$) | **Implemented & Tested.** Symmetrical Unicode NFC normalization; Levenshtein distance on characters and word tokens. |

---

## 3. Security Audit Findings & Reproducible Evidence

### Finding 1: File Signature vs. Declared Extension Mismatch (MIME Spoofing)
- **Severity:** Medium (Input Validation / Spoofing)
- **Vulnerability:** `SafeImageValidator.validate_file()` and `PackagingLabelIngestionService.validate_image_payload()` checked that the file extension was in `SUPPORTED_EXTENSIONS` and that header magic bytes were valid, but **did not check whether the extension matched the detected format**. A JPEG payload named `sample.png` was accepted without error.
- **Remediation:** Added `FORMAT_EXTENSION_MAP` to `SafeImageValidator`:
  ```python
  FORMAT_EXTENSION_MAP = {
      "jpeg": {".jpg", ".jpeg"},
      "png": {".png"},
      "webp": {".webp"},
      "bmp": {".bmp"},
      "tiff": {".tiff", ".tif"},
  }
  ```
  Both `validate_file()` and `validate_image_payload()` now raise `ImageValidationError` if declared extension does not match magic bytes. Tested in `test_file_signature_extension_mismatch_rejected()`.

### Finding 2: PII Scanner False Negatives on Formatted Phone Numbers and Citizen IDs
- **Severity:** Low (Privacy Defense Hardening)
- **Vulnerability:** The initial PII regex `(?:\+84|0)(?:3...)\d{7}\b` required 10 consecutive digits. Formatted numbers like `098-765-4321`, `098 765 4321`, or `+84-987-654-321` bypassed the check. Spaced 12-digit Citizen IDs (`001 202 012345`) also bypassed `\b\d{12}\b`. Furthermore, `batch_id` was unvalidated.
- **Remediation:** Hardened regex to tolerate optional delimiters (`[-.\s]?`) and added `batch_id` to the validation target list:
  ```python
  PII_PHONE_VN_PATTERN = re.compile(r"(?:\+84|0)[-.\s]?(?:3[2-9]|5[6|8|9]|7[0|6-9]|8[1-5]|9[0-9])(?:[-.\s]?\d){7}\b")
  PII_CCCD_VN_PATTERN = re.compile(r"\b(?:\d[-.\s]?){11}\d\b")
  ```
  Tested in `test_enhanced_pii_detection_catches_formatted_numbers()`.

### Finding 3: Inherent Limitations of Regex-Based PII Scanners
- **Severity:** Informational (Documentation Integrity)
- **Audit Clarification:** Regex checks alone **cannot provide a 100% zero-PII guarantee**:
  - **False Positives:** A 12-digit numeric UPC/GTIN barcode or internal SKU (e.g. `893501234501`) will trigger the CCCD pattern if placed in provenance metadata.
  - **False Negatives:** Obfuscated contact details (e.g. `john [at] company [dot] com`, spelled-out numbers `"không chín tám..."`, or unstructured personal names) bypass regular expressions.
  - **Operational Policy:** Regex scanning serves as a defense-in-depth gate. It must be paired with human reviewer sign-off prior to dataset publication.

### Finding 4: Empty Ground Truth Awarding CER=0.0 / WER=0.0
- **Severity:** Low (Evaluation Integrity)
- **Vulnerability:** When `sample.ground_truth_text` was `""` or whitespace, `compute_cer("", "")` returned `0.0`, counting a sample with missing annotations as a perfect 100% pass.
- **Remediation:** Added `validate_ground_truth_text` to `OCRSampleAnnotation` requiring non-empty text, and added a non-empty guard in `evaluate_directory()`:
  ```python
  @field_validator("ground_truth_text")
  @classmethod
  def validate_ground_truth_text(cls, v: str) -> str:
      if not v or not v.strip():
          raise ValueError("ground_truth_text cannot be empty or whitespace only.")
      return v
  ```
  Tested in `test_empty_ground_truth_rejected_by_annotation_schema()`.

### Finding 5: Elimination of Duplicated Header Parsing Logic
- **Severity:** Code Quality / Maintenance
- **Remediation:** `PhysicalOCREvaluationHarness.validate_image_file()` previously implemented its own 35-line header parser. It was refactored to delegate directly to `SafeImageValidator.validate_file()`, ensuring single-source-of-truth format validation across the entire vision subsystem.

### Finding 6: Fail-Closed Evidence Lifecycle Invariant
- **Severity:** Verified Invariant
- **Finding:** Every accepted ingestion sample constructs an `EvidenceRecord` with `review_status = ReviewStatus.RAW`. If ingestion or OCR extraction crashes, `evidence_record` is strictly `None`. There is zero code path where unreviewed OCR text can be automatically promoted to `PUBLISHED` or `VERIFIED`. Tested in `test_evidence_record_lifecycle_guaranteed_raw()`.

---

## 4. Metric Correctness: CER & WER Verification

| Test Scenario | Reference Text | Hypothesis Text | Expected CER | Expected WER | Verification Result |
| :--- | :--- | :--- | :---: | :---: | :---: |
| **Exact Match** | `LOT-2026-01` | `LOT-2026-01` | 0.000 | 0.000 | **PASS (0.0)** |
| **Vietnamese NFC vs NFD** | `Sữa bột dinh dưỡng` (NFC) | `Sữa bột dinh dưỡng` (NFD) | 0.000 | 0.000 | **PASS (0.0)** |
| **Empty Prediction** | `TERRA PRODUCT` | `""` | 1.000 | 1.000 | **PASS (1.0)** |
| **Punctuation & Whitespace** | `Lô: LOT-100` | `Lô:    LOT-100` | 0.000 | 0.000 | **PASS (0.0, collapsed)** |
| **Massive Hallucination** | `A` | `ABCDEFGHIJ` (10 chars) | 1.000 (capped) | 1.000 (capped) | **PASS (1.0, bounded)** |
| **Single Word Deletion** | `TERRA BABY SHAMPOO LOT 100` | `TERRA BABY SHAMPOO 100` | 0.148 (4/27) | 0.200 (1/5) | **PASS (CER=0.15, WER=0.20)** |

- **Deterministic Denominators:** Sample-level CER uses $\max(1, \text{len}(\text{Ref}))$; WER uses $\max(1, \text{len}(\text{RefWords}))$. Aggregate metrics divide solely by `valid_evaluated_samples`, skipping any samples marked `exclude_from_scoring=True`.

---

## 5. Verification Commands & Test Results

### 5.1. Focused Integration & Security Test Suite
```
pytest terra-trace/tests/test_vision_ingestion.py terra-trace/tests/test_ingestion_security_audit.py -v
============================= test session starts =============================
platform win32 -- Python 3.14.8, pytest-9.1.1, pluggy-1.7.0
rootdir: D:\Terra_ai\terra-trace
configfile: pyproject.toml
collected 18 items

tests/test_vision_ingestion.py::test_ingestion_valid_sample_success PASSED          [  5%]
tests/test_vision_ingestion.py::test_ingestion_rejects_path_traversal PASSED        [ 11%]
tests/test_vision_ingestion.py::test_ingestion_rejects_empty_and_corrupt_buffers PASSED [ 16%]
tests/test_vision_ingestion.py::test_ingestion_rejects_sub_minimum_resolution PASSED [ 22%]
tests/test_vision_ingestion.py::test_metadata_rejects_personal_data_pii PASSED      [ 27%]
tests/test_vision_ingestion.py::test_ingestion_detects_duplicate_samples PASSED     [ 33%]
tests/test_vision_ingestion.py::test_ingestion_prevents_train_test_split_leakage PASSED [ 38%]
tests/test_vision_ingestion.py::test_decoupled_ocr_confidence_vs_field_accuracy PASSED [ 44%]
tests/test_vision_ingestion.py::test_ingestion_handles_crashing_ocr_fail_closed PASSED [ 50%]
tests/test_vision_ingestion.py::test_ingestion_manifest_export_and_summary PASSED  [ 55%]
tests/test_ingestion_security_audit.py::test_complete_end_to_end_ingestion_to_cer_wer_trace PASSED [ 61%]
tests/test_ingestion_security_audit.py::test_file_signature_extension_mismatch_rejected PASSED [ 66%]
tests/test_ingestion_security_audit.py::test_decompression_bomb_dimension_boundary_rejected PASSED [ 72%]
tests/test_ingestion_security_audit.py::test_export_to_directory_rejects_escaping_paths PASSED [ 77%]
tests/test_ingestion_security_audit.py::test_enhanced_pii_detection_catches_formatted_numbers PASSED [ 83%]
tests/test_ingestion_security_audit.py::test_empty_ground_truth_rejected_by_annotation_schema PASSED [ 88%]
tests/test_ingestion_security_audit.py::test_cer_wer_metric_bounds_and_symmetry PASSED [ 94%]
tests/test_ingestion_security_audit.py::test_evidence_record_lifecycle_guaranteed_raw PASSED [100%]

============================= 18 passed in 0.41s ==============================
```

### 5.2. Full Pytest Regression Suite
```
pytest terra-trace/tests/ -v
============================ 242 passed in 11.39s =============================
```
- **Total Test Count:** 242 (234 baseline + 8 new security audit tests).
- **Passed:** 242 (100.0%).
- **Failures / Errors / Warnings:** 0.

### 5.3. Enterprise Deterministic Release Gate
```
python terra-trace/scripts/release_gate.py
######################################################################
TERRA AI — ENTERPRISE DETERMINISTIC RELEASE GATE (PHASE 3)
######################################################################
>>> FINAL RELEASE GATE STATUS: [CONDITIONAL] (Exit Code: 0)
    Stage 1  [PASS   ] Prompt Registry                (176.9ms) - All 4 prompts verified with correct SHA-256 digests.
    Stage 2  [PASS   ] Schema Contracts               (30.5ms)  - All 5 core contracts enforce extra='forbid' without drift.
    Stage 3  [PASS   ] SSRF & Security Guards         (45.2ms)  - All 11 SSRF test vectors passed strict validation.
    Stage 4  [PASS   ] Audit Ledger                   (4.8ms)   - Cryptographic hash chain and HMAC checkpoint authenticated.
    Stage 5  [PASS   ] Database Integration           (382.0ms) - Live PostgreSQL verified (PostgreSQL 18.6 on x86_64-windows; pgvector v0.8.6; schema and rollback confirmed).
    Stage 6  [BLOCKED] Physical OCR Dataset           (8.3ms)   - [NO_IMAGES] BLOCKED: No physical image assets (.jpg, .jpeg, .png, .webp, .tiff) found in repository. Real vision pipeline evaluation requires image files.
    Stage 7  [PASS   ] Pytest Test Suite              (12211.4ms) - ============================ 242 passed in 11.39s =============================
======================================================================
```

---

## 6. Exact Files Changed in Phase 8.1

1. [`terra-trace/services/vision/extraction.py`](file:///d:/Terra_ai/terra-trace/services/vision/extraction.py):
   - Added `FORMAT_EXTENSION_MAP` to `SafeImageValidator`.
   - Enforced file signature vs. declared extension check in `validate_file()`.
2. [`terra-trace/services/vision/ocr_harness.py`](file:///d:/Terra_ai/terra-trace/services/vision/ocr_harness.py):
   - Added `validate_ground_truth_text` to `OCRSampleAnnotation` rejecting empty/whitespace annotations.
   - Refactored `PhysicalOCREvaluationHarness.validate_image_file()` to delegate to `SafeImageValidator.validate_file()`, eliminating duplicate code.
   - Added non-empty check in `evaluate_directory()` evaluation loop.
3. [`terra-trace/services/vision/ingestion.py`](file:///d:/Terra_ai/terra-trace/services/vision/ingestion.py):
   - Enhanced regex patterns `PII_PHONE_VN_PATTERN` and `PII_CCCD_VN_PATTERN` to support formatted numbers with spaces, dashes, or dots.
   - Added `batch_id` to PII validation targets in `SampleMetadata`.
   - Enforced declared extension matching against magic bytes in `validate_image_payload()`.
   - Implemented `export_to_directory()` bridging the ingestion service with `PhysicalOCREvaluationHarness`.
4. [`terra-trace/tests/test_ingestion_security_audit.py`](file:///d:/Terra_ai/terra-trace/tests/test_ingestion_security_audit.py):
   - Authored 8 comprehensive security and integration tests.
5. [`terra-trace/docs/ai/phase8.1-integration-security-audit.md`](file:///d:/Terra_ai/terra-trace/docs/ai/phase8.1-integration-security-audit.md):
   - Authored deliverable audit report.

---

## 7. Remaining Limitations & Blockers

1. **Physical Image Ingestion (Stage 6 Release Blocker):**
   - The Stage 6 release gate honestly remains `[BLOCKED] [NO_IMAGES]`. Genuine physical camera photographs of commercial packaging labels matching `manifest.json` have not yet been placed on disk.
   - Once acquired, physical images will be ingested through `PackagingLabelIngestionService.ingest_sample()` and evaluated via `PhysicalOCREvaluationHarness`.
2. **Local Neural OCR Engine Availability:**
   - On hosts performing real packaging evaluation, a local OCR binary (Tesseract with `vie.traineddata` or PaddleOCR) must be installed to evaluate raw character recognition on physical images.

---

## 8. Final Phase 8.1 Certification Sign-Off

- **Ingestion–Harness Integration:** **PASS** (Full 7-stage trace tested and verified)
- **Security & Vulnerability Hardening:** **PASS** (MIME spoofing, empty ground truth, and PII bypasses remediated)
- **Real-Data OCR Certification:** **UNVALIDATED** (Pending physical camera assets)
- **Release Gate Status:** **CONDITIONAL** (Exit Code 0 maintained)

