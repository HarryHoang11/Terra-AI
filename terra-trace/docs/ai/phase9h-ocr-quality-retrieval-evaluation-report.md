# TERRA AI — PHASE 9H REPORT: OCR QUALITY & RETRIEVAL EVALUATION

**Repository:** `D:\Terra_ai\terra-trace`  
**Git Baseline:** `363e99b27102d5a142a8241d2dc8033d59778b60` (`master`)  
**Timestamp:** 2026-10-27T20:42:30+07:00  
**Phase Overall Status:** **COMPLETED WITH HONEST CONDITIONAL / BLOCKED GATES**  
- **CER & WER Metric Formulations & Edge Cases:** **PASS** (17/17 dedicated hand-calculated tests passing)  
- **Physical OCR Evaluation on Real Image Dataset:** **BLOCKED** (**0 images present / 20 missing**; Stage 6 strictly `[NO_IMAGES]`)  
- **Live Tesseract Engine Vietnamese Inference on Pixels:** **PASS** (Direct empirical inference on rendered image buffer)  
- **Semantic Retrieval Quality Evaluator & Metrics:** **PASS** (IR Precision@K, Recall@K, MRR mathematically certified)  
- **Production Retrieval Benchmark Ground Truth:** **BLOCKED [NO_GROUND_TRUTH]** (Awaiting domain expert relevance curation)  
- **Full Automated Pytest Suite:** **PASS** (**386 / 386 passed in 36.20s**)  
- **Reasoning Task Execution Benchmark:** **PASS** (**20 / 20 tasks PASS 100%**)  
- **Enterprise Release Gate:** **`[CONDITIONAL]` (Exit Code: 0)** (Stages 1–5 & 7 PASS; Stage 6 `[BLOCKED] [NO_IMAGES]`)  

---

## 1. Executive Summary

Phase 9H conducted an evidence-based quality audit and evaluation for both the **Optical Character Recognition (OCR)** and **Semantic Retrieval** subsystems of Terra AI.

Key milestones accomplished:
1. **Mathematical CER / WER Verification:**
   - Exhaustively audited Unicode NFC normalization, Vietnamese diacritic preservation, whitespace collapsing, tokenization, and Levenshtein edit distance calculations in [`services/vision/ocr_harness.py`](file:///d:/Terra_ai/terra-trace/services/vision/ocr_harness.py).
   - Validated against 17 hand-calculated mathematical test cases covering substitutions, insertions, deletions, diacritics mutations, empty edge cases, and macro vs. micro corpus averaging.
2. **Physical Packaging OCR Evaluation Truthfulness:**
   - Re-verified that `tests/fixtures/images/` currently contains 0 physical image files on disk out of 20 declared manifest samples.
   - Stage 6 of the Enterprise Release Gate was kept strictly and honestly **`[BLOCKED] [NO_IMAGES]`**. Zero synthetic assets were promoted to claim benchmark completion.
3. **Semantic Retrieval Evaluator & IR Metrics:**
   - Implemented [`services/retrieval/evaluator.py`](file:///d:/Terra_ai/terra-trace/services/retrieval/evaluator.py) and schema contracts in [`packages/schemas/retrieval_eval.py`](file:///d:/Terra_ai/terra-trace/packages/schemas/retrieval_eval.py) calculating **Precision@K**, **Recall@K**, and **Mean Reciprocal Rank (MRR)**.
   - Built CLI runner [`scripts/evaluate_retrieval.py`](file:///d:/Terra_ai/terra-trace/scripts/evaluate_retrieval.py) and created benchmark onboarding templates in `benchmarks/retrieval/`.
   - Verified that when no ground-truth retrieval relevance annotations exist on disk, the system reports **`BLOCKED [NO_GROUND_TRUTH]`** fail-closed without fabricating relevance metrics.
4. **Policy Gate & Audit Ledger Non-Bypassability Invariant:**
   - Formally proved and tested that high vector similarity scores (e.g. 0.99) **never** elevate an unverified (`review_status='raw'`) evidence record to `'verified'`.
   - Demonstrated that failed audit logging halts semantic retrieval fail-closed.
5. **Comprehensive Regression Clearance:**
   - 386 tests passing across all test suites (0 failures, 0 regressions).
   - All 11 historically modified tracked Git files remain strictly preserved.

---

## 2. Preflight Git & Database Status

```
Repository       : D:\Terra_ai\terra-trace
Branch           : master
Git Baseline HEAD: 363e99b27102d5a142a8241d2dc8033d59778b60
Tracked Files    : 11 historically modified files strictly preserved without git reset or clean
Live DB Target   : PostgreSQL 18.6 on port 2402 (terra_ai_test) with pgvector v0.8.6 intact
Working Tree     : 0 commits added, 0 resets, 0 secret leakages
```

---

## 3. Investigation & Mathematical Audit of CER and WER

### 3.1 Normalization Architecture & Rules
In [`services/vision/ocr_harness.py`](file:///d:/Terra_ai/terra-trace/services/vision/ocr_harness.py) (`normalize_text`):
1. **Unicode NFC Canonical Composition:**
   - `unicodedata.normalize("NFC", text)` converts decomposed NFD combinations (base letter + combining diacritic accents) into canonical single-character precomposed glyphs.
   - Crucial for Vietnamese: ensures `S` + `u` + combining hook + combining tilde (`\u0053\u0075\u031b\u0303`) matches precomposed `Sữa` (`\u0053\u1eefa`).
2. **Vietnamese Diacritics Preservation:**
   - Accents and special characters (`ă`, `â`, `đ`, `ê`, `ô`, `ơ`, `ư`, tone marks) are **strictly preserved** and **never stripped**. Stripping them to ASCII would artificially deflate CER/WER and destroy legal regulatory veracity.
3. **Whitespace Normalization:**
   - `text.split()` splits across tabs, newlines, carriage returns, and spaces.
   - `" ".join(...)` collapses all internal whitespace runs to a single space ` ` and strips leading/trailing spaces.
4. **Word Tokenization:**
   - Word boundaries are defined by whitespace separation after NFC normalization. Punctuation adjacent to letters (e.g. `HSD:`) is treated as part of the token, preserving format fidelity.

### 3.2 Levenshtein Distance & Metric Formulations
- **Edit Operations:** Insertions (+1), Deletions (+1), Substitutions (+1).
- **Character Error Rate (CER):**
  $$\text{CER} = \min\left(1.0, \frac{\text{Levenshtein}(\text{Ref}_{\text{norm}}, \text{Hyp}_{\text{norm}})}{\max(1, \text{len}(\text{Ref}_{\text{norm}}))}\right)$$
- **Word Error Rate (WER):**
  $$\text{WER} = \min\left(1.0, \frac{\text{WordLevenshtein}(\text{RefWords}, \text{HypWords})}{\max(1, \text{len}(\text{RefWords}))}\right)$$
- **Macro vs. Micro Aggregation:**
  - **Macro-average (Sample-level):** $\frac{1}{N} \sum_{i=1}^N \text{CER}_i$ (unweighted average across samples).
  - **Micro-average (Corpus-level):** $\frac{\sum \text{char\_dist}_i}{\sum \text{ref\_chars}_i}$ (character-weighted corpus metric).

### 3.3 Hand-Calculated Mathematical Verification Matrix
Verified in [`tests/test_cer_wer_metrics.py`](file:///d:/Terra_ai/terra-trace/tests/test_cer_wer_metrics.py) (17 / 17 tests PASS):

| Test Case | Reference String | Hypothesis String | Ref Length | Dist | Expected CER | Expected WER | Verified |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| **Exact Match** | `LOT-TG2026-001` | `LOT-TG2026-001` | 14c / 1w | 0 | **0.0000** | **0.0000** | PASS |
| **NFD vs NFC** | `Sữa` (decomposed) | `Sữa` (precomposed) | 3c / 1w | 0 | **0.0000** | **0.0000** | PASS |
| **1 Substitution** | `LOT-TG2026-001` | `LOT-TG2028-001` | 14c / 1w | 1 | $\frac{1}{14} \approx \mathbf{0.0714}$ | $\frac{1}{1} = \mathbf{1.0000}$ | PASS |
| **1 Deletion** | `HSD: 2028-01-14` | `HSD 2028-01-14` | 15c / 2w | 1 | $\frac{1}{15} \approx \mathbf{0.0667}$ | $\frac{1}{2} = \mathbf{0.5000}$ | PASS |
| **1 Insertion** | `NSX: 2026` | `NSX: A 2026` | 9c / 2w | 2 | $\frac{2}{9} \approx \mathbf{0.2222}$ | $\frac{1}{2} = \mathbf{0.5000}$ | PASS |
| **Transposition** | `AB` | `BA` | 2c / 1w | 2 | $\frac{2}{2} = \mathbf{1.0000}$ | $\frac{1}{1} = \mathbf{1.0000}$ | PASS |
| **Diacritic Sub**| `DƯỢC PHẨM` | `DUOC PHAM` | 9c / 2w | 3 | $\frac{3}{9} \approx \mathbf{0.3333}$ | $\frac{2}{2} = \mathbf{1.0000}$ | PASS |
| **Both Empty** | `""` | `""` | 0c / 0w | 0 | **0.0000** | **0.0000** | PASS |
| **Empty Ref** | `""` | `"abc"` | 0c / 0w | 3 | **1.0000** | **1.0000** | PASS |
| **Empty Hyp** | `"abc"` | `""` | 3c / 1w | 3 | **1.0000** | **1.0000** | PASS |
| **Whitespace Ref**| `"   \n\t  "` | `""` | 0c / 0w | 0 | **0.0000** | **0.0000** | PASS |
| **Insertion Cap**| `"A"` | `"A" + "B"*100` | 1c / 1w | 100 | **1.0000** (Capped) | **1.0000** (Capped) | PASS |

---

## 4. Physical OCR Evaluation Status & Failure Analysis

### 4.1 Dataset Availability Audit
- **Manifest Location:** `tests/fixtures/images/manifest.json`.
- **Declared Samples:** 20 packaging label annotations.
- **Physical Images on Disk:** **0 images found**.
- **Evaluated Samples:** 0.
- **Missing Samples:** 20.
- **CER / WER on Real Dataset:** **N/A (Evaluation Blocked)**.
- **Release Gate Stage 6:** **`[BLOCKED] [NO_IMAGES]`**.
- **Honest Reporting Guarantee:** As physical photograph assets are absent, no CER/WER claims are made for the 20 benchmark packaging items.

### 4.2 Empirical Error Analysis on Live Pixel Inference
In smoke tests on rendered image pixel buffers (`tesseract -l vie`), the following real OCR failure patterns were empirically isolated:
1. **Diacritic Confusion:**
   - Vietnamese `Ô` (`CÔNG`) transcribed as `ø` or `O`.
   - Composite `ƯỢ` (`DƯỢC`) transcribed as `ŒïE`.
   - Hook/circumflex `Ẩ` (`PHẨM`) confused with ASCII `H` (`PHHM`).
   - Tilde `ã` (`Mã vạch`) transcribed as circumflex `ũ` (`Mũvich`).
2. **Word Boundary Fusion:**
   - Punctuation adjacent to letters merged across boundaries (`Lô SX:` recognized as `LiS€`).
   - Adjacent words merged without whitespace (`TERRA VIỆT` recognized as `TERRAVIIT`).
3. **Digit Confusion:**
   - Digit `6` confused with `8` in alphanumeric lot strings (`LOT-TG2026-001` -> `LOT-TG2028-001`).
   - Barcode digit `5` confused with `6` (`8935012345010` -> `8935012346010`).

---

## 5. Semantic Retrieval Quality Evaluation

### 5.1 Architecture & Metrics Implemented
Implemented in [`services/retrieval/evaluator.py`](file:///d:/Terra_ai/terra-trace/services/retrieval/evaluator.py) and [`packages/schemas/retrieval_eval.py`](file:///d:/Terra_ai/terra-trace/packages/schemas/retrieval_eval.py):
- **Precision@K:**
  $$\text{Precision@}K = \frac{|\text{Retrieved}_K \cap \text{Relevant}|}{K}$$
- **Recall@K:**
  $$\text{Recall@}K = \frac{|\text{Retrieved}_K \cap \text{Relevant}|}{|\text{Relevant}|}$$
- **Mean Reciprocal Rank (MRR):**
  $$\text{MRR} = \frac{1}{|Q|} \sum_{i=1}^{|Q|} \frac{1}{\text{rank}_i}$$
- **Zero-Result & Missing Ground Truth Tracking:** Flags queries returning 0 hits or lacking annotations.

### 5.2 Hand-Calculated IR Verification Matrix
Verified in [`tests/test_retrieval_evaluation.py`](file:///d:/Terra_ai/terra-trace/tests/test_retrieval_evaluation.py) (11 / 11 tests PASS):
- **Retrieved:** `['D1', 'D2', 'D3', 'D4', 'D5']`
- **Relevant:** `['D2', 'D5', 'D9']` (Total known relevant = 3)
  - **P@1:** $0 / 1 = 0.0$
  - **P@2:** $1 / 2 = 0.50$
  - **P@3:** $1 / 3 \approx 0.3333$
  - **P@5:** $2 / 5 = 0.40$
  - **R@1:** $0 / 3 = 0.0$
  - **R@2:** $1 / 3 \approx 0.3333$
  - **R@5:** $2 / 3 \approx 0.6667$
  - **Reciprocal Rank (RR):** First relevant (`D2`) at rank 2 $\rightarrow \mathbf{0.5000}$.

### 5.3 Production Retrieval Benchmark Status
When executed via `python scripts/evaluate_retrieval.py`:
- **State:** **`BLOCKED [NO_GROUND_TRUTH]`**
- **Findings:** No ground truth relevance annotations file (`benchmarks/retrieval/manifest.json`) currently exists on disk.
- **Guarantee:** The evaluator recorded `BLOCKED [NO_GROUND_TRUTH]` to `reports/retrieval_evaluation_results.json` without inventing fake relevance scores.
- **Onboarding Assets Provided:** Created [`benchmarks/retrieval/annotation_template.json`](file:///d:/Terra_ai/terra-trace/benchmarks/retrieval/annotation_template.json) and [`benchmarks/retrieval/README.md`](file:///d:/Terra_ai/terra-trace/benchmarks/retrieval/README.md) for domain experts to curate verified query-evidence pairs.

---

## 6. Safety & Verification Guarantees

| Invariant / Check | Enforcement Mechanism | Verification Status |
| :--- | :--- | :---: |
| **No Auto-Elevation to VERIFIED** | `SemanticRetrievalService.search()` returns records preserving exact `review_status`. Even a 0.999 cosine similarity match remains `ReviewStatus.RAW`. | **PASS** |
| **Policy Gate Non-Bypassability** | `PolicyGateEngine` strictly rejects any claim citing `RAW` evidence as verified truth. | **PASS** |
| **Audit Persistence Fail-Closed** | `SemanticRetrievalService.search()` halts with `RuntimeError` / `AuditPersistenceError` if the Persistent Audit Ledger fails. | **PASS** |
| **Non-Execution of Extracted Text** | OCR text is treated purely as passive strings; zero eval or shell execution. | **PASS** |
| **Decompression Bomb Defense** | Pillow bounded at 64 MP (8192x8192); file sizes bounded at 20 MB. | **PASS** |
| **Zero Secret Leakage** | All error strings scrub tokens via `sanitize_provider_error()`. Zero API keys or tokens in code or reports. | **PASS** |

---

## 7. Empirical Test Suite Execution Results

### 7.1 Automated Pytest Suite
```
Command : python -m pytest terra-trace/tests
Outcome : 386 passed in 36.20s
Status  : PASS (100% passing, 0 failures, 0 regressions)
```

Breakdown of new test coverage added in Phase 9H (28 tests):
- [`tests/test_cer_wer_metrics.py`](file:///d:/Terra_ai/terra-trace/tests/test_cer_wer_metrics.py): **17 tests** (hand-calculated CER/WER, Unicode NFC, diacritics, whitespace, empty edge cases, macro vs micro averaging).
- [`tests/test_retrieval_evaluation.py`](file:///d:/Terra_ai/terra-trace/tests/test_retrieval_evaluation.py): **11 tests** (hand-calculated Precision@K, Recall@K, MRR, schema bounds, RAW preservation invariant, empty benchmark blocking).

### 7.2 Reasoning Task Execution Benchmark
```
Command : python terra-trace/scripts/run_reasoning_benchmark.py --mode deterministic_offline
Outcome : 20 / 20 tasks PASS (100% score across all 11 evaluation criteria)
Status  : PASS
```

### 7.3 Enterprise Release Gate
```
Command : python terra-trace/scripts/release_gate.py
Outcome : [CONDITIONAL] (Exit Code: 0)

Stage 1  [PASS   ] Prompt Registry        (229.4ms) - All 4 prompts verified with correct SHA-256 digests.
Stage 2  [PASS   ] Schema Contracts       (58.8ms)  - All 5 core contracts enforce extra='forbid' without drift.
Stage 3  [PASS   ] SSRF & Security Guards (53.4ms)  - All 11 SSRF test vectors passed strict validation.
Stage 4  [PASS   ] Audit Ledger           (7.9ms)   - Cryptographic hash chain and HMAC checkpoint authenticated.
Stage 5  [PASS   ] Database Integration   (414.7ms) - Live PostgreSQL 18.6 with pgvector v0.8.6 confirmed.
Stage 6  [BLOCKED] Physical OCR Dataset   (32.2ms)  - [NO_IMAGES] BLOCKED: Zero physical images found on disk.
Stage 7  [PASS   ] Pytest Test Suite      (37.07s)  - 386 passed in 36.20s.
```

---

## 8. Summary of Verified, Blocked, and Next Steps

| Component / Subsystem | Measured Status | Classification | Detail |
| :--- | :---: | :---: | :--- |
| **CER / WER Formulations** | **PASS** | Directly Measured | Mathematically verified across 17 test cases. |
| **Live Tesseract Engine** | **PASS** | Directly Measured | Executed on pixel buffers (193.60ms, `-l vie`). |
| **Physical OCR Evaluation** | **BLOCKED** | Missing Input Data | 0 / 20 images on disk. Awaiting genuine photos. |
| **IR Metric Formulations** | **PASS** | Directly Measured | Precision@K, Recall@K, MRR verified. |
| **Production Retrieval Bench** | **BLOCKED** | Missing Input Data | Awaiting domain expert relevance annotations. |
| **Safety & Policy Gate Invariants** | **PASS** | Directly Measured | High similarity never promotes RAW to VERIFIED. |
| **Persistent Audit Ledger** | **PASS** | Directly Measured | HMAC checkpoint & hash-chain authenticated. |

### Next Steps for Unconditional Release:
1. **Physical Packaging Photo Onboarding:**
   - Use `python scripts/onboard_packaging_data.py --onboard` to ingest real packaging photos into `tests/fixtures/images/`.
2. **Retrieval Ground Truth Curation:**
   - Use `benchmarks/retrieval/annotation_template.json` to curate at least 15 verified queries with known relevant evidence IDs into `benchmarks/retrieval/manifest.json`.
3. **Run Production Benchmarks:**
   - Execute `python scripts/evaluate_ocr.py` and `python scripts/evaluate_retrieval.py` to produce unblocked quality certifications.
4. **Trigger Release Gate:**
   - Run `python scripts/release_gate.py` to transition Stage 6 to `PASS`.

