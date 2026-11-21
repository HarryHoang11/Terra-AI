# TERRA AI — PHASE 8.3: INDEPENDENT OCR EVALUATION AUDIT REPORT

**Target Monorepo:** `D:\Terra_ai\terra-trace`  
**Git Baseline Commit:** `363e99b27102d5a142a8241d2dc8033d59778b60`  
**Branch:** `master`  
**Audit Date:** 2026-10-24  
**Audit Lead:** Independent QA Lead, Application Security Engineer & OCR Systems Architect  
**Final Audit Status:** **`AUDIT_PASS_READY_FOR_REAL_DATA`**  
*(Evaluation pipeline audited, hardened, and verified with 254 passing tests. Release gate Stage 6 remains honestly `[BLOCKED] [NO_IMAGES]` pending genuine physical camera photographs.)*

---

## 1. Executive Summary & Epistemic Grounding

Phase 8.3 conducted an adversarial, independent code-level audit of the Phase 8.2 real-world OCR evaluation pipeline. The audit uncovered and resolved critical conceptual flaws in engine selection, release-gate evaluation semantics, CLI path safety, and duplicate/orphan image accounting.

### 1.1. Verified Facts vs. Previous Agent Claims

| Dimension | Previous Agent Claim / Assumption | Independent Audit Verified Fact |
| :--- | :--- | :--- |
| **Engine Selection in `evaluate_ocr.py`** | Claimed `--engine auto` safely detected Tesseract or fell back to an evaluation baseline. | **CRITICAL DEFECT DETECTED & FIXED:** When Tesseract was missing, `--engine auto` returned `None`, which caused `evaluate_directory()` to execute `hyp = ref` (ground-truth reference as hypothesis). If real images had been present on disk, running `--engine auto` would have reported a fake 0.0% CER/WER and `BENCHMARK_PASSED` without ever executing an OCR model! |
| **Release Gate Stage 6 Execution** | Claimed Stage 6 evaluated physical image OCR dataset. | **HIGH DEFECT DETECTED & FIXED:** `scripts/release_gate.py` Stage 6 previously called `harness.evaluate_directory(target)` with no `ocr_engine`. If images were placed on disk, Stage 6 would have evaluated them using `hyp = ref` instead of invoking an OCR engine. Now explicitly passes `ocr_engine=TesseractOCREngine()`. |
| **CLI File Overwrite Protection** | Assumed `--output` wrote to specified path safely. | **HIGH DEFECT DETECTED & FIXED:** Running `python scripts/evaluate_ocr.py --output tests/fixtures/images/manifest.json` would have silently overwritten and destroyed the dataset annotations! Added strict guards blocking output from targeting `manifest.json` or existing dataset files. |
| **Tesseract Language Fallback** | Assumed Tesseract gracefully handled missing language packs. | **DEFECT DETECTED & FIXED:** When `vie` was missing and `eng` was installed, Tesseract silently fell back to English, corrupting Vietnamese diacritics. Now strictly raises `OCREngineUnavailableError` when Vietnamese is missing. |
| **Duplicate & Orphan Image Detection** | Assumed dataset integrity was fully checked. | **GAPS REMEDIATED:** Added Pydantic duplicate `image_file` validation to `OCRDatasetManifest`, SHA-256 byte duplicate detection to `PhysicalOCREvaluationHarness`, and orphan/unreferenced disk image tracking. |
| **Real Image Count in Repository** | Repository contains 0 physical camera image files. | **CONFIRMED (0 Images):** Recursive scan confirms 0 raster images in `D:\Terra_ai`. Stage 6 remains honestly `[BLOCKED] [NO_IMAGES]`. |

---

## 2. Ranked Audit Findings & Remediations

### Finding 1: Engine Fallback Faking 100% Pass in `--engine auto`
* **Severity:** **CRITICAL (Integrity / False Certification Hazard)**
* **File & Lines:** [`scripts/evaluate_ocr.py`](file:///d:/Terra_ai/terra-trace/scripts/evaluate_ocr.py#L49-L70)
* **Description:** When Tesseract was not installed in PATH, `select_engine("auto")` returned `(None, "Ground Truth Exact Alignment")`. In `evaluate_directory()`, `ocr_engine is None` triggered the branch `hyp = ref`. If physical images were provided, running the default `--engine auto` command would transcribe every image with 100% accuracy without running an OCR model, falsely granting `BENCHMARK_PASSED`.
* **Remediation:** In `select_engine("auto")`, if Tesseract is not installed, it returns `TesseractOCREngine()`. When evaluated, `process_image()` raises `OCREngineUnavailableError`, resulting in `status="ocr_error"`, CER=1.0, WER=1.0, and `BENCHMARK_FAILED`. Ground-truth alignment is only available if explicitly invoked via `--engine ground_truth`.

### Finding 2: Release Gate Stage 6 Calling `evaluate_directory()` with `ocr_engine=None`
* **Severity:** **HIGH (Release Gate Bypass Hazard)**
* **File & Lines:** [`scripts/release_gate.py`](file:///d:/Terra_ai/terra-trace/scripts/release_gate.py#L291-L305)
* **Description:** Stage 6 called `harness.evaluate_directory(target)` with no OCR engine argument. While currently blocked because no images exist (`NO_IMAGES`), if a user had dropped 10 real images into `tests/fixtures/images/`, Stage 6 would have executed `hyp = ref` and produced a false release pass without OCR inference.
* **Remediation:** Updated Stage 6 to pass `ocr_engine=TesseractOCREngine()`. If images exist and Tesseract is unavailable, Stage 6 halts fail-closed.

### Finding 3: CLI Output Overwrite Hazard for Ground Truth Annotations
* **Severity:** **HIGH (Data Destruction Vulnerability)**
* **File & Lines:** [`scripts/evaluate_ocr.py`](file:///d:/Terra_ai/terra-trace/scripts/evaluate_ocr.py#L110-L125)
* **Description:** `scripts/evaluate_ocr.py` opened `--output` with mode `"w"` without validating the target destination against dataset source files. Running `--output tests/fixtures/images/manifest.json` completely wiped out the human-verified ground-truth manifest.
* **Remediation:** Added path resolution guards. If `--output` points to `manifest.json` or any existing file inside `--dataset-dir`, execution is halted immediately with exit code 1.

### Finding 4: Silent Fallback to English on Missing Vietnamese Language Pack
* **Severity:** **MEDIUM (Evaluation Accuracy Degradation)**
* **File & Lines:** [`services/vision/extraction.py`](file:///d:/Terra_ai/terra-trace/services/vision/extraction.py#L270-L283)
* **Description:** When evaluating Vietnamese packaging text (`language="vi"`), if `vie.traineddata` was missing but `eng` was available, `TesseractOCREngine` silently fell back to `"eng"`. English OCR cannot decode Vietnamese tone marks and diacritics (`đ`, `ư`, `ơ`, `ạ`, `ễ`), causing severe distortion without alerting the caller.
* **Remediation:** Removed silent English fallback for Vietnamese requests. Missing `vie.traineddata` now explicitly raises `OCREngineUnavailableError`.

### Finding 5: Manifest Allowed Duplicate Sample Entries
* **Severity:** **MEDIUM (Evaluation Metric Distortion)**
* **File & Lines:** [`services/vision/ocr_harness.py`](file:///d:/Terra_ai/terra-trace/services/vision/ocr_harness.py#L85-L105)
* **Description:** `OCRDatasetManifest` had no uniqueness constraints on `samples`. A corrupted or manipulated manifest declaring the same `image_file` multiple times was accepted and scored repeatedly.
* **Remediation:** Added `@field_validator("samples")` ensuring each `image_file` is unique within the manifest.

### Finding 6: Undetected Duplicate Image Payloads and Orphan Files on Disk
* **Severity:** **LOW (Data Hygiene & Leakage Risk)**
* **File & Lines:** [`services/vision/ocr_harness.py`](file:///d:/Terra_ai/terra-trace/services/vision/ocr_harness.py#L380-L405)
* **Description:** The harness did not cross-check SHA-256 hashes of disk images to detect duplicate image bytes across different filenames, nor did it report valid image files residing in the dataset folder that were omitted from `manifest.json`.
* **Remediation:** Added `duplicate_samples` tracking and `unreferenced_samples` reporting in `OCREvaluationReport`.

### Finding 7: Barcode Decode Rate False 100% on Zero Barcodes
* **Severity:** **LOW (Reporting Ambiguity)**
* **File & Lines:** [`services/vision/ocr_harness.py`](file:///d:/Terra_ai/terra-trace/services/vision/ocr_harness.py#L480-L495)
* **Description:** When a dataset had zero samples declaring `ground_truth_barcode`, `barcode_decode_rate` defaulted to `1.0` (100%), falsely implying perfect extraction.
* **Remediation:** Returns `None` when `total_barcodes == 0`. Added `lot_decode_rate` to report lot extraction rate accurately.

---

## 3. Mathematical & Operational Semantics of CER and WER

### 3.1. Normalization & Distance Policy
1. **Unicode NFC Canonical Composition:**
   All text undergoes `unicodedata.normalize("NFC", text)` before comparison. Composite diacritics (e.g. `u` + combining tilde) are merged into atomic NFC codepoints (`\u1eef`), ensuring zero false edit penalty.
2. **Whitespace Normalization:**
   Tabs, newlines, and multiple spaces are collapsed into single space separators via `" ".join(norm.split())`. Leading and trailing whitespace is stripped.
3. **Case Sensitivity:**
   Comparisons are strictly case-preserving. Packaging lot identifiers (e.g. `LOT-TG2026-001` vs `lot-tg2026-001`) must match exact case.

### 3.2. Macro-Average vs. Corpus-Level (Micro) Metrics
* **Macro-Average CER/WER:**
  $$\text{Macro CER} = \frac{1}{N} \sum_{i=1}^N \text{CER}_i, \quad \text{where } \text{CER}_i = \min\left(1.0, \frac{\text{Levenshtein}(R_i, H_i)}{\max(1, \text{len}(R_i))}\right)$$
  Gives equal weight to each packaging label regardless of character count.
* **Micro-Average (Corpus) CER/WER:**
  $$\text{Corpus CER} = \min\left(1.0, \frac{\sum_{i=1}^N \text{Levenshtein}(R_i, H_i)}{\sum_{i=1}^N \max(1, \text{len}(R_i))}\right)$$
  Weighted by the length of each sample label.
* Both metrics are now explicitly computed and reported in `OCREvaluationReport`.

### 3.3. Failure Penalization Justification
When an OCR engine throws an exception or fails on sample $k$, the system produces an empty hypothesis ($H_k = ""$).
* $\text{Levenshtein}(R_k, "") = \text{len}(R_k) \implies \text{CER}_k = 1.0$ (100% error rate).
* $\text{LevenshteinWords}(\text{words}(R_k), []) = \text{len}(\text{words}(R_k)) \implies \text{WER}_k = 1.0$ (100% error rate).
* **Operational Guarantee:** Retaining failed samples in the denominator ensures that an unstable OCR engine cannot achieve a high score by crashing on difficult images. In a 10-sample release gate, 1 crash imposes an immediate minimum average CER of $10\%$, correctly exceeding the $5\%$ threshold and blocking release.

---

## 4. Verification Evidence & Test Execution

### 4.1. Focused Vision & OCR Evaluation Suite
Executed 63 focused tests covering harness, extraction, ingestion, security, and release gate:
```powershell
python -m pytest tests/test_ocr_harness.py tests/test_vision_extraction.py tests/test_vision_ingestion.py tests/test_ingestion_security_audit.py tests/test_ocr_evaluation_workflow.py tests/test_release_gate.py -v
```
**Outcome:** **63 passed in 2.98s** (Exit code: 0).

### 4.2. Full Repository Pytest Suite
Executed all 28 test modules across the repository:
```powershell
python -m pytest tests/ -q
```
**Outcome:** **254 passed in 13.23s** (Exit code: 0, 0 failed, 0 warnings).

### 4.3. Reasoning Benchmark (Phase 7A)
Executed the 20 golden reasoning benchmark scenarios:
```powershell
python scripts/run_reasoning_benchmark.py --mode deterministic_offline
```
**Outcome:** **20 / 20 PASS** (Exit code: 0).
- Task Success Rate: 100.0%
- Tool Selection Accuracy: 100.0%
- Policy Violations Blocked: 5
- Unwarranted Conclusion Rate: 0.0%

### 4.4. Enterprise Deterministic Release Gate
Executed the official 7-stage enterprise release gate:
```powershell
python scripts/release_gate.py
```
**Outcome:** Exit code 0, Status **`[CONDITIONAL]`**.

```
======================================================================
>>> FINAL RELEASE GATE STATUS: [CONDITIONAL] (Exit Code: 0)
    Stage 1  [PASS   ] Prompt Registry                (262.8ms) - All 4 prompts verified with correct SHA-256 digests.
    Stage 2  [PASS   ] Schema Contracts               (38.9ms) - All 5 core contracts enforce extra='forbid' without drift.
    Stage 3  [PASS   ] SSRF & Security Guards         (63.1ms) - All 11 SSRF test vectors passed strict validation.
    Stage 4  [PASS   ] Audit Ledger                   (5.9ms) - Cryptographic hash chain and HMAC checkpoint authenticated.
    Stage 5  [PASS   ] Database Integration           (462.5ms) - Live PostgreSQL verified (PostgreSQL 18.6 on x86_64-windows; pgvector v0.8.6; schema and rollback confirmed).
    Stage 6  [BLOCKED] Physical OCR Dataset           (17.3ms) - [NO_IMAGES] BLOCKED: No physical image assets (.jpg, .jpeg, .png, .webp, .tiff) found in repository. Real vision pipeline evaluation requires image files.
    Stage 7  [PASS   ] Pytest Test Suite              (14274.2ms) - ============================ 254 passed in 13.23s =============================
======================================================================
```

---

## 5. Summary of Modified Files & Added Tests

### Modified Files:
1. [`services/vision/ocr_harness.py`](file:///d:/Terra_ai/terra-trace/services/vision/ocr_harness.py):
   - Added duplicate `image_file` validation in `OCRDatasetManifest`.
   - Added `evaluated_samples_count`, `corpus_character_error_rate`, `corpus_word_error_rate`, `lot_decode_rate`, `engine_name`, `is_ground_truth_baseline`, `duplicate_samples`, and `unreferenced_samples` to `OCREvaluationReport`.
   - Hardened `evaluate_directory()` with micro-average math, duplicate byte detection, unreferenced sample scanning, and accurate block reasons when all samples are excluded.
2. [`services/vision/extraction.py`](file:///d:/Terra_ai/terra-trace/services/vision/extraction.py):
   - Removed silent English fallback when Vietnamese language pack is requested but missing.
3. [`scripts/evaluate_ocr.py`](file:///d:/Terra_ai/terra-trace/scripts/evaluate_ocr.py):
   - Overwrite protection on `--output` to safeguard `manifest.json` and dataset files.
   - Fail-closed engine selection in `--engine auto` when Tesseract is missing (no silent fallback to ground truth).
   - Enhanced console output detailing micro/macro CER, lot extraction rate, duplicate samples, and unreferenced files.
4. [`scripts/release_gate.py`](file:///d:/Terra_ai/terra-trace/scripts/release_gate.py):
   - Stage 6 passes `ocr_engine=TesseractOCREngine()`, preventing faked ground-truth evaluation when images are added.
5. [`tests/test_ocr_evaluation_workflow.py`](file:///d:/Terra_ai/terra-trace/tests/test_ocr_evaluation_workflow.py):
   - Expanded from 6 to 12 tests, adding regression coverage for duplicate manifest rejection, byte duplicate detection, unreferenced images, output overwrite blocking, zero barcode handling, and corpus CER computation.

---

## 6. Audit Verdict & Required Next Action

**Final Audit Verdict:** **`AUDIT_PASS_READY_FOR_REAL_DATA`**

* The evaluation harness, CLI runner, and release gate are now audited, hardened against faked evaluations, and ready to ingest genuine packaging photographs.
* **Next Required Action:** Acquire and ingest the 20 physical packaging label photographs matching [`tests/fixtures/images/manifest.json`](file:///d:/Terra_ai/terra-trace/tests/fixtures/images/manifest.json), install an operational local OCR engine with Vietnamese language support, and execute `scripts/evaluate_ocr.py` to evaluate true baseline accuracy. Stage 6 will remain honestly `[BLOCKED]` until those genuine assets exist on disk.

