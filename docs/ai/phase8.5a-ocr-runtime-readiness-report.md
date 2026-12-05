# TERRA AI — PHASE 8.5A: OCR RUNTIME READINESS REPORT

**Date:** 2026-10-24  
**Author:** Antigravity AI Engineering & Verification Team  
**Repository:** `D:\Terra_ai\terra-trace`  
**Git Baseline Commit:** `363e99b27102d5a142a8241d2dc8033d59778b60` (`master`)  
**Official Status:** `BLOCKED_RUNTIME_NOT_INSTALLED`

---

## 1. Executive Summary

Phase 8.5A audited the host environment to establish whether an operational OCR runtime capable of genuine Vietnamese text recognition is present on the machine, and hardened the runtime integration layer to support automatic discovery, custom language model paths, and timeout protections.

### Official Classification
**`BLOCKED_RUNTIME_NOT_INSTALLED`**

**Grounds:**
1. **Zero OCR Engine Binaries:** Neither Tesseract (`tesseract.exe`), PaddleOCR, EasyOCR, nor OpenCV is installed on the host system.
2. **Missing Vietnamese Language Assets:** Exactly zero copies of `vie.traineddata` exist across the entire host filesystem.
3. **Strict Compliance Policy:** Per project safety guidelines, no third-party binaries or model weights were installed without prior explicit user consent.
4. **Integration Readiness Certified:** Code hardening in [`services/vision/extraction.py`](file:///d:/Terra_ai/terra-trace/services/vision/extraction.py), [`services/vision/ocr_harness.py`](file:///d:/Terra_ai/terra-trace/services/vision/ocr_harness.py), and [`scripts/evaluate_ocr.py`](file:///d:/Terra_ai/terra-trace/scripts/evaluate_ocr.py) is complete and verified with **258/258 passing tests**. As soon as the user approves installing Tesseract via `winget`, the system will auto-discover the engine with zero additional code modifications.

---

## 2. Empirical Host Environment Audit

The following measurements were collected empirically from the host machine:

### System & Architecture
- **Operating System:** Windows 10 Pro (10.0.19045), AMD64
- **Processor:** Intel64 Family 6 Model 158 Stepping 10 (8 logical cores)
- **Python Runtime:** Python 3.14.8 64-bit (`C:\Users\Admin\AppData\Local\Python\pythoncore-3.14-64\python.exe`)

### Vision & OCR Packages Inventory
| Component | Status | Details |
| :--- | :--- | :--- |
| **Pillow (`PIL`)** | Installed | Version 13.0.0 |
| **Tesseract Binary** | **Missing** | Not found in PATH or standard Program Files locations |
| **`vie.traineddata`** | **Missing** | 0 files found on host |
| **`pytesseract`** | Not installed | `ModuleNotFoundError` |
| **`paddleocr`** | Not installed | `ModuleNotFoundError` |
| **`easyocr`** | Not installed | `ModuleNotFoundError` |
| **`cv2` (OpenCV)** | Not installed | `ModuleNotFoundError` |
| **`torch` (PyTorch)** | Not installed | `ModuleNotFoundError` |
| **`onnxruntime`** | Not installed | `ModuleNotFoundError` |
| **Windows Package Manager (`winget`)** | **Available** | Version 1.29.380 |

### Package Manager Query
Running `winget search tesseract` confirmed the availability of official packages in the Windows Package Manager repository:
- `UB-Mannheim.TesseractOCR` (Version 5.4.0) — Source: `winget`
- `tesseract-ocr.tesseract` (Version 5.5.3) — Source: `winget`

---

## 3. Code Hardening & Runtime Improvements

To prepare the repository for instant activation upon runtime installation, the following components were hardened:

### 3.1. Standard Path Auto-Discovery & Language Configuration
In [`services/vision/extraction.py`](file:///d:/Terra_ai/terra-trace/services/vision/extraction.py):
- **Windows Path Auto-Discovery:** `TesseractOCREngine._resolve_tesseract_cmd()` now probes `PATH`, followed by standard Windows installation directories:
  - `C:\Program Files\Tesseract-OCR\tesseract.exe`
  - `C:\Program Files (x86)\Tesseract-OCR\tesseract.exe`
  - `%LOCALAPPDATA%\Programs\Tesseract-OCR\tesseract.exe`
  - `%LOCALAPPDATA%\Tesseract-OCR\tesseract.exe`
  When installed to the default UB-Mannheim path, Tesseract will be detected immediately without requiring manual `PATH` manipulation or environment variables.
- **Custom Tessdata Support:** Added `tessdata_dir` configuration support. When specified (or when `TESSDATA_PREFIX` is set), Tesseract is invoked with `--tessdata-dir <path>`, allowing language models to reside outside the Program Files hierarchy if needed.
- **Fail-Closed Language Pack Validation:** If Vietnamese (`vie`) is requested but not installed or fails to load, `TesseractOCREngine` raises `OCREngineUnavailableError` with clear diagnostics, preventing deceptive fallbacks or unhandled subprocess crashes.

### 3.2. Evaluation Harness Timeout Protection
In [`services/vision/ocr_harness.py`](file:///d:/Terra_ai/terra-trace/services/vision/ocr_harness.py):
- Added `timeout_seconds: float = 10.0` parameter to `PhysicalOCREvaluationHarness.evaluate_directory()`.
- Forwarded the timeout parameter to `ocr_engine.process_image()`, preventing rogue or high-resolution images from hanging automated CI/CD evaluation pipelines indefinitely.

### 3.3. Evaluation CLI Flags
In [`scripts/evaluate_ocr.py`](file:///d:/Terra_ai/terra-trace/scripts/evaluate_ocr.py):
- Added `--tessdata-dir` argument for specifying custom language pack directories.
- Added `--timeout` argument (default: 10.0 seconds) for setting per-sample processing deadlines.
- Ensured fail-closed reporting when Tesseract is missing (`Tesseract OCR [NOT INSTALLED: 'tesseract' not found in PATH]`).

### 3.4. Regression Test Suite Expansion
In [`tests/test_ocr_evaluation_workflow.py`](file:///d:/Terra_ai/terra-trace/tests/test_ocr_evaluation_workflow.py):
- Added `test_tesseract_engine_cmd_resolution_and_env()`: Validates custom path override and `TESSERACT_CMD` environment variable resolution.
- Added `test_tesseract_engine_tessdata_dir_configuration()`: Validates `tessdata_dir` and `TESSDATA_PREFIX` handling.
- Added `test_harness_forwards_timeout_to_ocr_engine()`: Validates that timeout configurations reach the low-level OCR engine.
- Added `test_cli_accepts_timeout_and_tessdata_dir_args()`: Validates CLI help text and argument contract.

---

## 4. Verification & Gate Execution

### 4.1. Focused Vision & Ingestion Tests
Command:
```bash
python -m pytest tests/test_ocr_evaluation_workflow.py tests/test_ocr_harness.py tests/test_vision_extraction.py tests/test_vision_ingestion.py tests/test_ingestion_security_audit.py -v
```
**Result:** **59 passed in 2.53s** (100% PASS).

### 4.2. Full Repository Test Suite
Command:
```bash
python -m pytest tests/ -q
```
**Result:** **258 passed in 12.09s** (0 failures, 0 errors).

### 4.3. Reasoning Benchmark
Command:
```bash
python scripts/run_reasoning_benchmark.py --mode deterministic_offline
```
**Result:** **20/20 PASS** (100% task success rate, 0% unwarranted conclusion rate).

### 4.4. Enterprise Deterministic Release Gate
Command:
```bash
python scripts/release_gate.py
```
**Result:**
- Stage 1: Prompt Registry — **PASS**
- Stage 2: Schema Contracts — **PASS**
- Stage 3: SSRF & Security Guards — **PASS**
- Stage 4: Audit Ledger — **PASS**
- Stage 5: Database Integration (`terra_ai_test`, pgvector v0.8.6) — **PASS**
- Stage 6: Physical Packaging Image OCR Dataset — **`[BLOCKED] [NO_IMAGES]`**
- Stage 7: Automated Pytest Suite — **PASS** (258/258 passed in 13.08s)
- **Final Release Gate Status:** **`[CONDITIONAL]` (Exit Code: 0)**

---

## 5. Least-Risk Installation Proposal for Phase 8.5B

To enable real-world packaging OCR evaluation without risking system stability, the following zero-impact, reversible installation plan is recommended:

### Step 1: Install Tesseract OCR Engine via Windows Package Manager
```powershell
winget install --id UB-Mannheim.TesseractOCR -e --source winget
```
- **Target Path:** `C:\Program Files\Tesseract-OCR\tesseract.exe`
- **Impact:** Standalone executable only. No changes to Python environments or databases.

### Step 2: Download Official Vietnamese Language Data (`vie.traineddata`)
Download the official `tessdata_fast` Vietnamese trained model and place it in the Tesseract data directory:
```powershell
Invoke-WebRequest -Uri "https://github.com/tesseract-ocr/tessdata_fast/raw/main/vie.traineddata" -OutFile "C:\Program Files\Tesseract-OCR\tessdata\vie.traineddata"
```

### Step 3: Verify Installation
```powershell
& "C:\Program Files\Tesseract-OCR\tesseract.exe" --list-langs
```
Expected output:
```text
List of available languages (2):
eng
vie
```

### Rollback Plan
If uninstallation is needed:
```powershell
winget uninstall --id UB-Mannheim.TesseractOCR
```
Zero residual artifacts in PostgreSQL, Python site-packages, or application data.

---

## 6. Recommendations & Next Steps

1. **Phase 8.5B User Approval:** Await explicit user authorization before executing the `winget` installation command.
2. **Real Physical Images Onboarding:** Once the engine is installed, place 10–20 real physical photographs in `tests/fixtures/images/` conforming to the Phase 8 schema to unblock Stage 6 of the enterprise release gate.

