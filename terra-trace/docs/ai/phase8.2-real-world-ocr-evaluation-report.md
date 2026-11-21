# TERRA AI — PHASE 8.2: REAL-WORLD OCR EVALUATION REPORT

**Target Monorepo:** `D:\Terra_ai\terra-trace`  
**Git Baseline Commit:** `363e99b27102d5a142a8241d2dc8033d59778b60`  
**Branch:** `master`  
**Verification Date:** 2026-10-24  
**Audit Author:** Senior Computer Vision Engineer, Optical Character Recognition Architect & Independent QA Lead  
**Classification Verdict:** **`READY_FOR_REAL_DATA`** / **`BLOCKED [NO_IMAGES]`** (Stage 6 Release Gate honestly blocked pending genuine camera photos)  

---

## 1. Executive Summary & Epistemic Separation

Phase 8.2 established a reproducible, verifiable, and fail-closed evaluation pipeline for Vietnamese packaging-label OCR. All components required to ingest, audit, execute, and score physical camera photographs against human-verified ground truth annotations are implemented, tested, and ready.

In strict adherence to engineering integrity rules:
1. **Zero Fake Images:** No mock, AI-generated, or synthetic raster images were manufactured or placed in `tests/fixtures/images/` to force a false pass.
2. **Honest Gate Status:** Stage 6 of the enterprise release gate remains truthfully **`[BLOCKED] [NO_IMAGES]`**.
3. **Verified Facts vs. Real-World Gaps:** Unit and workflow tests exercise the full pipeline with deterministic in-memory fixtures; no actual physical packaging accuracy ($CER \le 5\%$, $WER \le 15\%$) is certified until physical camera photographs are acquired and evaluated.

### Epistemic Grounding Matrix

| Dimension | Empirical Fact / Verification Outcome | Status |
| :--- | :--- | :--- |
| **Git Baseline & Working Tree** | Branch `master`, HEAD `363e99b27102d5a142a8241d2dc8033d59778b60`. All user files and uncommitted changes preserved. | **VERIFIED** |
| **Real Image Ingestion Assets** | Recursive scan across `D:\Terra_ai` located **0 physical image files**. `tests/fixtures/images/` contains only `manifest.json`, `README.md`, and `annotation_template.json`. | **CONFIRMED 0 IMAGES** |
| **Host OCR Engine Availability** | Local system audit confirms `tesseract` binary is **not installed** in PATH. No Python bindings (`paddleocr`, `pytesseract`, `easyocr`) installed in Python 3.14.8 environment. | **UNAVAILABLE ON HOST** |
| **Evaluation CLI & Reporting** | `scripts/evaluate_ocr.py` implemented; outputs high-visibility console table and machine-readable JSON in `reports/ocr_evaluation_results.json`. | **IMPLEMENTED & VERIFIED** |
| **Per-Sample Audit Accounting** | `PhysicalOCREvaluationHarness` tracks `per_sample_results`, `missing_samples`, `invalid_samples`, `excluded_samples`, and `ocr_errors`. | **HARDENED & VERIFIED** |
| **Fail-Closed OCR Error Penalty** | If OCR engine fails or crashes on a sample, it is recorded in `ocr_errors`, assigned $CER=1.0$ and $WER=1.0$, and penalizes the score (cannot be silently omitted). | **TESTED & VERIFIED** |
| **Pytest Full Regression Suite** | **248 / 248 tests PASS** in 11.28s (0 failed, 0 warnings). | **100% PASS** |
| **Reasoning Benchmark Suite** | **20 / 20 cases PASS** (Task Success Rate: 100%, Unwarranted Conclusions: 0.0%). | **100% PASS** |
| **Enterprise Release Gate** | Exit Code 0, Status **`[CONDITIONAL]`** (Stages 1–5 & 7 PASS; Stage 6 `[BLOCKED] [NO_IMAGES]`). | **HONESTLY BLOCKED** |

---

## 2. Prerequisites & Infrastructure Audit (Step 1)

### 2.1. Manifest Sample Specifications (`manifest.json`)
The specification at [`tests/fixtures/images/manifest.json`](file:///d:/Terra_ai/terra-trace/tests/fixtures/images/manifest.json) declares **20 commercial packaging test cases** with rich ground-truth transcriptions:
- **Packaging Categories:** `carton` (7 samples), `curved_bottle` (5 samples), `reflective_foil` (4 samples), `blister_pack` (4 samples).
- **Language Tags:** Vietnamese `vi` (19 samples), Bilingual Vietnamese/English `mixed` (1 sample).
- **Physical Acquisition Challenges Covered:**
  - Clear flat carton print (`sample_carton_01_clear.jpg`)
  - Cylindrical perspective skew at $15^\circ$ (`sample_bottle_02_skew15.jpg`)
  - Blinding specular reflection on foil (`sample_foil_03_glare.jpg`)
  - Character ambiguities ($0$ vs $O$, $1$ vs $I$, $8$ vs $B$ in lot numbers)
  - Ink-jet dot-matrix expiration stamping (`sample_blister_10_dot_matrix.jpg`)
  - Heavy Vietnamese diacritic compounding (`sample_carton_11_diacritics_heavy.jpg`)
  - Debossed cold-foil stamping without ink (`sample_blister_15_debossed.jpg`)
  - Dense nutritional/compositional tables (`sample_carton_16_dense_table.jpg`)
  - Shadow gradient across fold line (`sample_carton_19_shadow_gradient.jpg`)
- **Statistical Release Threshold:** A minimum of 10 evaluated real packaging samples is required for production certification (`MIN_SAMPLES_FOR_RELEASE = 10`).

### 2.2. Ingestion & Evaluation Bridge
The end-to-end bridge connects through the following dataflow:
1. `PackagingLabelIngestionService.ingest_sample(image_bytes, file_name, package)` validates image magic bytes, size ($\le 20\text{ MB}$), resolution ($200 \times 200$ to $8192 \times 8192$), matches declared extension against magic bytes, scans metadata for PII (phone, email, CCCD), verifies against cross-split contamination, and stores in an internal registry.
2. `PackagingLabelIngestionService.export_to_directory(target_dir)` exports the accepted benchmark package images and paired `manifest.json` with strict path traversal and symlink escape checks.
3. `PhysicalOCREvaluationHarness.evaluate_directory(target_dir, ocr_engine)` ingests the directory, verifies manifest schema integrity, scans disk files, executes OCR inference via `ocr_engine.process_image()`, and calculates error metrics.

### 2.3. OCR Engine & Language Support Audit
Empirical probing of the execution environment revealed:
```powershell
python -c "import subprocess; subprocess.run(['tesseract', '--version'])"
# Output: [WinError 2] The system cannot find the file specified
```
- **Tesseract Binary:** NOT installed in system PATH or standard Windows directories.
- **Vietnamese Language Pack (`vie.traineddata`):** NOT installed.
- **Python Vision Libraries:** `Pillow` (12.1.1) is installed. `paddleocr`, `pytesseract`, `easyocr`, `cv2`, `torch`, `onnxruntime` are NOT installed.
- **Engine Protocol Implementation:** `services/vision/extraction.py` provides:
  - `BaseOCREngine`: Abstract protocol for pluggable engines.
  - `MockOCREngine`: Deterministic in-memory mock engine with canned responses.
  - `TesseractOCREngine`: System Tesseract wrapper with automatic detection, language discovery (`--list-langs`), and graceful fallback.

### 2.4. Metric Computation Formulas
The harness computes CER and WER with symmetrical Unicode NFC normalization and whitespace collapse:
1. **Unicode NFC Normalization:**
   $$\text{norm}(T) = \text{WhitespaceCollapse}(\text{unicodedata.normalize}("NFC", T))$$
   Guarantees that decomposed NFD diacritics (e.g. `u` + combining `tilde` + `horn`) match precomposed NFC glyphs (`\u1eef`) with zero false edit distance.
2. **Character Error Rate (CER):**
   $$\text{CER} = \min\left(1.0, \frac{\text{LevenshteinChars}(\text{norm}(R), \text{norm}(H))}{\max(1, \text{len}(\text{norm}(R)))}\right)$$
   Denominator: Number of NFC Unicode characters in ground-truth reference $R$.
3. **Word Error Rate (WER):**
   $$\text{WER} = \min\left(1.0, \frac{\text{LevenshteinWords}(\text{words}(R), \text{words}(H))}{\max(1, \text{len}(\text{words}(R)))}\right)$$
   Denominator: Number of whitespace-delimited word tokens in ground-truth reference $R$.
4. **Production Certification Thresholds:**
   $$\text{Mean CER} \le 5.0\% \quad (0.05) \quad \text{and} \quad \text{Mean WER} \le 15.0\% \quad (0.15)$$

---

## 3. Real-Data Workflow & Annotation Standards (Step 2)

To enable genuine packaging data collection without privacy or copyright violations, the following workflow is codified in [`tests/fixtures/images/annotation_template.json`](file:///d:/Terra_ai/terra-trace/tests/fixtures/images/annotation_template.json) and [`tests/fixtures/images/README.md`](file:///d:/Terra_ai/terra-trace/tests/fixtures/images/README.md):

```mermaid
flowchart LR
    A["Physical Packaging Label<br>(Commercial Retail Goods)"] --> B["Camera Photography<br>(200x200 to 8192x8192, JPEG/PNG)"]
    B --> C["Annotation & Transcription<br>(UTF-8 Unicode NFC)"]
    C --> D["Privacy & Provenance Audit<br>(Zero-PII Scanner, Public Source)"]
    D --> E["Dataset Partitioning<br>(Train / Validation / Benchmark)"]
    E --> F["evaluate_ocr.py CLI<br>(CER <= 5%, WER <= 15%)"]
```

### 3.1. Acquisition & Image Specifications
- **Lighting:** Diffuse indoor lighting or softbox illumination; avoid harsh direct flash causing specular saturation on glossy carton or foil.
- **Resolution:** Minimum $200 \times 200$ pixels; typical recommended resolution $1920 \times 1080$ to $4000 \times 3000$. Maximum allowable: $8192 \times 8192$ (64 MP).
- **Formats:** Uncompressed or low-compression JPEG (`.jpg`, `.jpeg`) or PNG (`.png`).
- **Naming Convention:** `sample_{category}_{id:02d}_{descriptor}.jpg` (e.g. `sample_carton_01_clear.jpg`).

### 3.2. Privacy & Provenance Isolation
- **Strictly Prohibited:** No consumer face photographs, national IDs (CCCD), passports, credit cards, private phone numbers, personal home addresses, or private individual receipts.
- **Public Commercial Goods:** Only publicly distributed commercial packaging labels or laboratory printouts are permitted.
- **Mandatory Metadata Fields:** Each sample must declare `source_provenance` (e.g. "Commercial supermarket purchase (HCMC, Vietnam)"), `consent_and_rights`, and `license`.

### 3.3. Partitioning & Leakage Prevention
- **`benchmark` Split:** Dedicated solely to the golden evaluation set evaluated by the release gate. Immutable once published.
- **`train` / `validation` Splits:** Development datasets used for prompt optimization, OCR model tuning, or vocabulary expansion.
- **Anti-Leakage Guard:** The ingestion service cross-checks image SHA-256 digests; any attempt to place an image in both `train` and `benchmark` is halted fail-closed with `IngestionStatus.LEAKAGE_DETECTED`.

---

## 4. Evaluation Infrastructure & CLI Implementation (Step 3)

### 4.1. Hardened Audit Accounting in `PhysicalOCREvaluationHarness`
[`services/vision/ocr_harness.py`](file:///d:/Terra_ai/terra-trace/services/vision/ocr_harness.py) was upgraded to provide comprehensive audit trails:
- **`OCRSampleEvaluationResult` Schema:** Stores per-sample `image_file`, `image_sha256`, `category`, `status`, `reference_text`, `hypothesis_text`, `character_error_rate`, `word_error_rate`, `lot_match`, `barcode_match`, and `error_message`.
- **Diagnostic Sample Tracking:** `OCREvaluationReport` now explicitly records:
  - `per_sample_results`: Complete list of evaluated sample metrics.
  - `missing_samples`: Annotated files in `manifest.json` not found on disk.
  - `invalid_samples`: Files failing magic byte validation, corrupted headers, or path traversal attempts.
  - `excluded_samples`: Samples with `exclude_from_scoring = True` (omitted from average metrics).
  - `ocr_errors`: Engine execution failures or timeouts.
- **Fail-Closed OCR Error Penalty:** If low-level OCR crashes on a file, `error_msg` is recorded, and the sample is scored as $CER=1.0$ and $WER=1.0$, raising the aggregate error rate. Failures cannot be silently omitted from the denominator.
- **Barcode Extraction Rate:** Calculates exact match fraction across samples containing ground truth barcodes instead of assuming 100%.

### 4.2. Reproducible CLI Runner: `scripts/evaluate_ocr.py`
A standalone, production CLI tool [`scripts/evaluate_ocr.py`](file:///d:/Terra_ai/terra-trace/scripts/evaluate_ocr.py) was implemented:
```powershell
python scripts/evaluate_ocr.py --dataset-dir tests/fixtures/images --engine auto --output reports/ocr_evaluation_results.json
```
**Capabilities:**
- `--engine`: Supports `auto` (auto-detects Tesseract; falls back safely if unavailable), `tesseract`, `mock`, and `ground_truth`.
- Formatted console output with ASCII table detailing per-sample CER/WER, lot match, and barcode match.
- Diagnostic sections for missing, invalid, and excluded samples.
- Aggregated CER, WER, and barcode decode rates compared against quality thresholds.
- Outputs machine-readable JSON report adhering to `OCREvaluationReport` schema.

---

## 5. Verification & Test Evidence (Step 4)

### 5.1. Focused Vision & Ingestion Test Suite
Executed all 49 focused OCR, extraction, and ingestion tests:
```powershell
python -m pytest tests/test_ocr_harness.py tests/test_vision_extraction.py tests/test_vision_ingestion.py tests/test_ingestion_security_audit.py tests/test_ocr_evaluation_workflow.py -v
```
**Outcome:** **49 passed in 1.13s** (Exit code: 0).
- `test_per_sample_evaluation_results_populated`: PASS
- `test_harness_records_missing_and_invalid_samples`: PASS
- `test_ocr_engine_failure_penalizes_metrics_and_records_error`: PASS
- `test_excluded_samples_omitted_from_scoring_but_recorded`: PASS
- `test_barcode_exact_match_rate_computation`: PASS
- `test_evaluate_ocr_cli_execution`: PASS

### 5.2. Full Pytest Regression Suite
Executed the entire test suite across all 28 test modules:
```powershell
python -m pytest tests/ -v
```
**Outcome:** **248 passed in 11.28s** (Exit code: 0, 0 failed, 0 skipped, 0 warnings).

### 5.3. Reasoning & Multi-Step Task Execution Benchmark
Executed the 20 golden reasoning benchmark scenarios:
```powershell
python scripts/run_reasoning_benchmark.py --mode deterministic_offline
```
**Outcome:** **20 / 20 PASS** (Exit code: 0).
- Task Success Rate: 100.0%
- Plan Validity Rate: 100.0%
- Tool Selection Accuracy: 100.0%
- Policy Violations Blocked: 5
- Unwarranted Conclusion Rate: 0.0%

### 5.4. Enterprise Deterministic Release Gate
Executed the official 7-stage release gate:
```powershell
python scripts/release_gate.py
```
**Outcome:** Exit code 0, Status **`[CONDITIONAL]`**.

```
======================================================================
>>> FINAL RELEASE GATE STATUS: [CONDITIONAL] (Exit Code: 0)
    Stage 1  [PASS   ] Prompt Registry                (188.5ms) - All 4 prompts verified with correct SHA-256 digests.
    Stage 2  [PASS   ] Schema Contracts               (39.0ms) - All 5 core contracts enforce extra='forbid' without drift.
    Stage 3  [PASS   ] SSRF & Security Guards         (52.8ms) - All 11 SSRF test vectors passed strict validation.
    Stage 4  [PASS   ] Audit Ledger                   (6.2ms) - Cryptographic hash chain and HMAC checkpoint authenticated.
    Stage 5  [PASS   ] Database Integration           (379.6ms) - Live PostgreSQL verified (PostgreSQL 18.6 on x86_64-windows; pgvector v0.8.6; schema and rollback confirmed).
    Stage 6  [BLOCKED] Physical OCR Dataset           (9.4ms) - [NO_IMAGES] BLOCKED: No physical image assets (.jpg, .jpeg, .png, .webp, .tiff) found in repository. Real vision pipeline evaluation requires image files.
    Stage 7  [PASS   ] Pytest Test Suite              (11997.2ms) - ============================ 248 passed in 11.39s =============================
======================================================================
```

---

## 6. Evaluation Verdict & Actionable Roadmap

### 6.1. Official Classification Verdict
* **Evaluation State:** **`READY_FOR_REAL_DATA`**
* **Release Gate Stage 6:** **`BLOCKED [NO_IMAGES]`**

### 6.2. Why Model Fine-Tuning is Withheld
In strict compliance with the Phase 8.2 mandate:
> *"Do not begin fine-tuning until baseline performance has been measured and specific model deficiencies have been demonstrated."*

Fine-tuning or adjusting prompt engineering weights at this stage would constitute ungrounded optimization without an empirical baseline. Baseline measurement requires testing genuine packaging images against an operational local OCR engine.

### 6.3. Step-by-Step Path to Full Unconditional Release Gate Certification
1. **Acquire 20 Real Packaging Photographs:**
   Capture the 20 commercial packaging samples specified in `tests/fixtures/images/manifest.json`.
2. **Install Local OCR Engine:**
   Install Tesseract OCR with Vietnamese language pack (`vie.traineddata`) or deploy a local PaddleOCR container.
3. **Execute Evaluation Runner:**
   ```powershell
   python scripts/evaluate_ocr.py --dataset-dir tests/fixtures/images --engine tesseract --output reports/ocr_evaluation_results.json
   ```
4. **Inspect Metrics:**
   Verify that empirical Mean CER $\le 5.0\%$ and Mean WER $\le 15.0\%$.
5. **Certify Stage 6:**
   Run `python scripts/release_gate.py` to achieve unconditional release certification (`[PASS]`).

