# TERRA AI — PHASE 3: PHYSICAL OCR EVALUATION & HARNESS REPORT

**Execution Timestamp:** 2026-10-20T22:07:00+07:00  
**Auditor Roles:** Senior Computer Vision Engineer & AI Evaluation Architect  
**Components Evaluated:** `services/vision/ocr_harness.py`, `tests/test_ocr_harness.py`, `tests/prompts/test_ocr_extractor.py`  

---

## 1. Physical Dataset Audit & Blocker Determination

A recursive file scan was conducted across the entire repository root (`D:\Terra_ai`):
```powershell
Get-ChildItem -Recurse -Include *.jpg,*.jpeg,*.png,*.webp,*.tiff,*.bmp D:\Terra_ai
```

### Audit Findings
- **Image Files Located:** `0`
- **Physical Dataset Status:** **BLOCKED**
- **Evaluation Precondition Missing:** The repository currently contains OCR JSON fixtures (`evidence_cases.jsonl`) and schema parser tests, but **zero physical image assets** (JPEG/PNG packaging photos, barcode captures, curved label scans).
- **Prohibited Action:** In strict adherence to Phase 7 directives, **no synthetic images were fabricated** to falsely claim physical OCR validation.

---

## 2. Evaluation Harness Architecture (`PhysicalOCREvaluationHarness`)

Implemented in [`services/vision/ocr_harness.py`](file:///D:/Terra_ai/terra-trace/services/vision/ocr_harness.py), the harness is prepared for end-to-end evaluation once physical datasets are provisioned.

### Metrics & Normalization Specification
1. **Character Error Rate (CER):**
   $$\text{CER} = \frac{\text{LevenshteinDistance}(\text{Ref}, \text{Hyp})}{\max(1, \text{len}(\text{Ref}))}$$
2. **Word Error Rate (WER):**
   $$\text{WER} = \frac{\text{WordLevenshtein}(\text{Ref}, \text{Hyp})}{\max(1, \text{WordCount}(\text{Ref}))}$$
3. **Barcode Decode Rate:** Fraction of 1D/2D barcodes successfully decoded without OCR character substitution errors.
4. **Unicode Normalization:** Standardizes UTF-8 NFC representation and whitespace trimming before distance computation.

### Verification via Unit Tests
Tested in [`tests/test_ocr_harness.py`](file:///D:/Terra_ai/terra-trace/tests/test_ocr_harness.py):
- `test_ocr_harness_reports_blocked_on_repo_root`: Confirms the harness detects missing images and outputs `is_blocked = True`.
- `test_ocr_harness_cer_computations`: Validates exact distance math on test strings (CER 0.0 on identical strings, 0.125 on single substitution, 1.0 on complete mismatch).

---

## 3. Dataset Ingestion Manifest & Future Procedure

To unblock physical OCR evaluation, an annotated dataset must be ingested into `tests/fixtures/images/` conforming to the following manifest:

```json
{
  "dataset_version": "1.0",
  "total_samples": 50,
  "categories": [
    {"name": "curved_bottle_labels", "count": 15},
    {"name": "reflective_foil_packaging", "count": 15},
    {"name": "low_contrast_cartons", "count": 10},
    {"name": "multilingual_vn_en_labels", "count": 10}
  ],
  "required_annotations": [
    "raw_transcription_utf8",
    "bounding_boxes",
    "ground_truth_lot_code",
    "ground_truth_barcode",
    "ground_truth_expiry_date"
  ]
}
```

---
**Physical OCR Evaluation Status:** **BLOCKED (Zero physical image assets in repository; harness ready).**

