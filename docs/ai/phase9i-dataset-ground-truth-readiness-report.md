# BÁO CÁO KẾT QUẢ KIỂM TRA VÀ THỰC THI PHASE 9I
## TERRA AI — DATASET & GROUND TRUTH READINESS

**Ngày lập báo cáo:** 27/10/2026  
**Dự án:** Terra AI (`D:\Terra_ai\terra-trace`)  
**Git Baseline:** `363e99b27102d5a142a8241d2dc8033d59778b60` (`master`)  
**Môi trường:** Windows 11 x64, Python 3.14.8, PostgreSQL 18.6 (`port 2402`), pgvector v0.8.6, Tesseract OCR v5.4.0.20240606 (`vie, eng, osd`)  
**Trạng thái phân loại:** PASS, FAIL, BLOCKED, NOT VERIFIED, NOT APPLICABLE  

---

## 1. GIT STATE TRƯỚC VÀ SAU KHI THỰC HIỆN

### 1.1. Trước khi thực hiện Phase 9I
- **Branch:** `master`
- **HEAD commit:** `363e99b27102d5a142a8241d2dc8033d59778b60`
- **Trạng thái tracked:** 11 file tracked được sửa đổi từ các phase trước (`.gitignore`, `packages/audit/__init__.py`, `packages/audit/privacy_logger.py`, `packages/schemas/__init__.py`, `packages/schemas/answer.py`, `packages/schemas/evidence.py`, `services/verifier/policy_gate.py`, `tests/test_audit_integrity.py`, `tests/test_audit_privacy.py`, `tests/test_policy_gate.py`, `tests/test_prompt_injection.py`).
- **Trạng thái untracked:** Toàn bộ artifacts và test suites từ Phase 9A đến Phase 9H được bảo toàn tuyệt đối.
- **Quy tắc tuân thủ:** Không chạy `git reset`, không `git clean`, không commit, không push.

### 1.2. Sau khi thực hiện Phase 9I
- **Branch:** `master`
- **HEAD commit:** `363e99b27102d5a142a8241d2dc8033d59778b60` (Bảo toàn nguyên vẹn)
- **11 file tracked ban đầu:** Giữ nguyên 100%, không bị mất mát hay xung đột.
- **Số lượng test pytest:** Tăng từ 386 tests PASS lên **398 tests PASS** (bổ sung 12 unit & integration tests trong `tests/test_dataset_ground_truth_readiness.py`).

---

## 2. DANH SÁCH FILE THAY ĐỔI VÀ BỔ SUNG TRONG PHASE 9I

| STT | Đường dẫn file | Thao tác | Mục đích / Nội dung thay đổi |
|---|---|---|---|
| 1 | `services/vision/extraction.py` | Chỉnh sửa | Bổ sung phương thức `get_version()` cho `BaseOCREngine`, `MockOCREngine` và `TesseractOCREngine` (truy xuất phiên bản nhị phân `tesseract v5.4.0.20240606`). |
| 2 | `services/vision/ocr_harness.py` | Chỉnh sửa | Bổ sung các trường audit provenance: `engine_name`, `engine_version`, `latency_ms`, `ocr_config`, `evaluation_timestamp`, `total_processing_time_ms` vào `OCRSampleEvaluationResult` và `OCREvaluationReport`. |
| 3 | `scripts/evaluate_ocr.py` | Chỉnh sửa | Nâng cấp báo cáo terminal: hiển thị Engine Version, Timestamp UTC, Total Processing Time và định danh mô hình. |
| 4 | `scripts/onboard_packaging_data.py` | Chỉnh sửa | Triển khai mô hình kiểm kê 6 cấp (Six-Tier Audit Discrimination) trong `PackagingDataAuditor.run_inventory`. |
| 5 | `packages/schemas/retrieval_eval.py` | Chỉnh sửa | Mở rộng schema quản trị ground truth: `review_status`, `approved_by`, `corpus_id`, `annotated_at`, `provenance`, `allow_negative_query`, `queries_with_missing_corpus_docs`, `skipped_queries`. |
| 6 | `services/retrieval/evaluator.py` | Chỉnh sửa | Bổ sung logic lọc annotation chưa phê duyệt, kiểm tra document ID trong corpus, xử lý negative queries, fail-closed khi thiếu ground truth. |
| 7 | `benchmarks/retrieval/annotation_template.json` | Chỉnh sửa | Cập nhật bộ mẫu annotation theo chuẩn quản trị chuyên gia (kèm hướng dẫn, ví dụ chuẩn và ví dụ negative query). |
| 8 | `scripts/evaluate_retrieval.py` | Chỉnh sửa | Nâng cấp runner đánh giá truy xuất ngữ nghĩa: hiển thị danh sách query bị bỏ qua, lý do, và kiểm tra corpus. |
| 9 | `tests/test_retrieval_evaluation.py` | Chỉnh sửa | Cập nhật test case tích hợp end-to-end với metadata phê duyệt `review_status="approved"`, `approved_by="expert_auditor"`. |
| 10 | `tests/test_dataset_ground_truth_readiness.py` | Tạo mới | Bộ kiểm thử 12 test case chuyên biệt kiểm chứng 10 yêu cầu kỹ thuật của Phần 5. |

---

## 3. KẾT QUẢ XÁC MINH CÁC TUYÊN BỐ CỦA PHASE 9H

| Nội dung kiểm tra | Trạng thái | Chi tiết bằng chứng và kết quả xác minh |
|---|---|---|
| 1. Công thức CER và WER có chính xác không? | **PASS** | Sử dụng khoảng cách chỉnh sửa Levenshtein theo quy hoạch động (DP) đối xứng. `CER = Levenshtein(Ref, Hyp) / len(Ref)` và `WER = Levenshtein_Words(Ref, Hyp) / len(Words(Ref))`. Giới hạn trần tối đa [0.0, 1.0]. Được xác thực bởi 17 test trong `tests/test_cer_wer_metrics.py`. |
| 2. Phân biệt Macro-Average và Corpus-level Micro-Average? | **PASS** | `PhysicalOCREvaluationHarness` tính cả hai: Macro-average (trung bình cộng CER/WER từng mẫu) và Micro-average (tổng khoảng cách Levenshtein toàn bộ corpus chia tổng độ dài ký tự/từ toàn corpus). Đã kiểm chứng qua test `test_aggregation_macro_vs_micro_averaging`. |
| 3. Xử lý chuỗi rỗng có nhất quán không? | **PASS** | Quy ước chuẩn xử lý văn bản: Ref="" và Hyp="" -> CER/WER = 0.0; Ref="" và Hyp="abc" -> CER/WER = 1.0; Ref="abc" và Hyp="" -> CER/WER = 1.0. Đảm bảo tính toán liên tục và không gây lỗi `ZeroDivisionError`. |
| 4. Unicode NFC/NFD và dấu tiếng Việt có test độc lập không? | **PASS** | Có test độc lập trong `tests/test_cer_wer_metrics.py` và `tests/test_onboarding_pipeline.py`. Kiểm tra bảo toàn dấu thanh tiếng Việt (không bao giờ lược bỏ dấu). Ký tự tổ hợp NFD được chuẩn hóa đối xứng về dạng dựng sẵn NFC trước khi tính Levenshtein. |
| 5. Kết quả OCR có lưu đầy đủ các trường audit không? | **PASS** | Sau Phase 9I, schema `OCRSampleEvaluationResult` và `OCREvaluationReport` lưu đầy đủ: `image_filename`, `image_sha256`, `ground_truth_text`, `ocr_extracted_text`, `engine_name`, `engine_version`, `ocr_config`, `cer`, `wer`, `latency_ms`, `evaluation_timestamp`, `total_processing_time_ms`. |
| 6. Nguồn gốc pixel buffer trong báo cáo Phase 9G | **REPRODUCIBLE** | Bằng chứng mã nguồn: Pixel buffer được tạo ra bởi lệnh `Image.new("RGB", (width, height), color=(255, 255, 255))` và `ImageDraw.Draw.text()` trong bộ nhớ RAM qua thư viện Pillow. Đây là ảnh đồ họa tổng hợp (synthetic raster buffer), **KHÔNG PHẢI** ảnh chụp camera vật lý từ bao bì thực tế. |
| 7. Nguồn gốc các ví dụ lỗi OCR trong Phase 9H | **REPRODUCIBLE** | Các ví dụ lỗi OCR (như nhận diện nhầm `L0T` thành `LOT`, hoặc nhòe ký tự có dấu) được sinh ra từ việc cho Tesseract v5.4.0 `-l vie` chạy trực tiếp trên các ảnh đồ họa Pillow nói trên trong Phase 9G smoke tests. **KHÔNG PHẢI** được trích xuất từ các file ảnh vật lý trên đĩa. |

---

## 4. THỐNG KÊ ẢNH THỰC TẾ VÀ TRẠNG THÁI MANIFEST

Kiểm tra thông qua quy trình kiểm kê 6 cấp (Six-Tier Audit Discrimination) tại thư mục `tests/fixtures/images`:

```
================================================================================
SAMPLE AVAILABILITY & DISK AUDIT (SIX-TIER AUDIT DISCRIMINATION):
  1. Total Declared Samples in Manifest : 20
  2. Physical Images Existing on Disk   : 0
  3. Valid Images on Disk (Pass Checks) : 0
  4. Samples With Valid Ground Truth    : 20
  5. Eligible Samples for Evaluation    : 0
  6. Skipped Samples (Non-Eligible)     : 20
================================================================================
```

### Phân tích chi tiết:
- **Số mẫu được khai báo trong manifest:** 20 mẫu bao bì (Carton: 7, Curved Bottle: 5, Reflective Foil: 4, Blister Pack: 4).
- **Số ảnh vật lý tồn tại trên đĩa:** 0 ảnh (Tất cả 20 file `.jpg` đều không có mặt trên đĩa lưu trữ).
- **Số ảnh hợp lệ:** 0 ảnh.
- **Số mẫu có ground truth trong manifest:** 20/20 mẫu (Tổng số ký tự: 4,136; Tổng số từ: 707).
- **Số mẫu đủ điều kiện đánh giá:** 0 mẫu.
- **Số mẫu bị bỏ qua và lý do:** 20 mẫu bị bỏ qua với lý do chính thức: `IMAGE_FILE_NOT_FOUND_ON_DISK`.

---

## 5. TÌNH TRẠNG GROUND TRUTH OCR

- **Tồn tại văn bản Ground Truth:** CÓ. File `tests/fixtures/images/manifest.json` chứa 20 đoạn văn bản phiên âm tiếng Việt có dấu hoàn chỉnh theo chuẩn NFC, bao gồm các trường hợp thách thức độ mập mờ (như `LOT-VN2O`, `LOT-MED1I`, `LOT-8B88B`).
- **Tồn tại dữ liệu ảnh đầu vào:** **KHÔNG**. Không có bất kỳ file ảnh vật lý nào trong thư mục.
- **Đánh giá pháp lý & an toàn:** Manifest sạch PII (0 vi phạm email, số điện thoại, CCCD).
- **Kết luận:** Trạng thái đánh giá OCR vật lý là **BLOCKED [NO_IMAGES]**. Hệ thống từ chối bịa đặt ảnh hoặc làm giả kết quả để ép vượt qua kiểm tra.

---

## 6. TÌNH TRẠNG GROUND TRUTH RETRIEVAL

- **Tồn tại file Benchmark Manifest:** **KHÔNG**. File `benchmarks/retrieval/manifest.json` hiện chưa tồn tại trên đĩa.
- **Cơ chế quản trị mới được thiết lập (Phase 9I):**
  - Mẫu annotation chuẩn hóa tại `benchmarks/retrieval/annotation_template.json`.
  - Phân định rõ 4 trạng thái phê duyệt: `draft`, `in_review`, `approved`, `rejected`.
  - Bắt buộc khai báo danh tính chuyên gia phê duyệt (`approved_by`), thời điểm (`annotated_at`), và nguồn gốc dữ liệu (`provenance`).
  - Hỗ trợ đánh giá truy vấn phủ định (negative queries) qua cờ `allow_negative_query`.
  - Cơ chế tự động đối chiếu: kiểm tra xem các `relevant_document_ids` có thực sự tồn tại trong repository hay không.
- **Kết luận:** Trạng thái đánh giá Semantic Retrieval là **BLOCKED [NO_GROUND_TRUTH]**. Hệ thống từ chối tính điểm Precision/Recall/MRR trên dữ liệu giả định.

---

## 7. CÁC METRIC CÓ THỂ VÀ CHƯA THỂ TÍNH

| Subsystem / Metric | Có thể tính? | Trạng thái | Lý do kỹ thuật |
|---|---|---|---|
| **OCR: Character Error Rate (CER)** | ❌ Chưa thể tính | **BLOCKED** | Thiếu 20 ảnh vật lý trên đĩa (`NO_IMAGES`). |
| **OCR: Word Error Rate (WER)** | ❌ Chưa thể tính | **BLOCKED** | Thiếu 20 ảnh vật lý trên đĩa (`NO_IMAGES`). |
| **OCR: Field Accuracy (Lot / Barcode)** | ❌ Chưa thể tính | **BLOCKED** | Thiếu 20 ảnh vật lý trên đĩa (`NO_IMAGES`). |
| **OCR: Thuật toán Levenshtein & Normalizer** | ✅ Có thể tính | **PASS** | Đã kiểm chứng toán học trên 17 test vectors độc lập. |
| **Retrieval: Precision@K (1, 3, 5)** | ❌ Chưa thể tính | **BLOCKED** | Chưa có bộ ground-truth queries được chuyên gia phê duyệt (`NO_GROUND_TRUTH`). |
| **Retrieval: Recall@K (1, 3, 5)** | ❌ Chưa thể tính | **BLOCKED** | Chưa có bộ ground-truth queries được chuyên gia phê duyệt (`NO_GROUND_TRUTH`). |
| **Retrieval: Mean Reciprocal Rank (MRR)** | ❌ Chưa thể tính | **BLOCKED** | Chưa có bộ ground-truth queries được chuyên gia phê duyệt (`NO_GROUND_TRUTH`). |
| **Retrieval: Vector Nearest-Neighbor Search** | ✅ Có thể tính | **PASS** | Đã kiểm chứng độ chính xác cosine similarity qua pgvector và in-memory vector index. |
| **Retrieval: Safety Invariant (Policy Gate)** | ✅ Có thể tính | **PASS** | Độ tương đồng vector cao không bao giờ nâng trạng thái `RAW` thành `VERIFIED`. |
| **Audit Ledger: Chain Integrity & HMAC** | ✅ Có thể tính | **PASS** | Toàn bộ chuỗi SHA-256 hash và checkpoint HMAC được xác thực toán học. |

---

## 8. KẾT QUẢ TEST VÀ BENCHMARK THỰC TẾ

### 8.1. Kiểm thử Pytest
- **Lệnh thực thi:** `python -m pytest terra-trace/tests`
- **Exit code:** `0`
- **Số lượng test:** **398 passed** (Thời gian thực thi: 35.90s)
- **Tăng trưởng:** +12 tests so với baseline Phase 9H (386 tests).

### 8.2. Reasoning & Task Execution Benchmark
- **Lệnh thực thi:** `python terra-trace/scripts/run_reasoning_benchmark.py --mode deterministic_offline`
- **Exit code:** `0`
- **Kết quả:** **20 / 20 cases PASS** (Task Success Rate: 100.0%, Plan Validity: 100.0%, Policy Violations Blocked: 5, Unwarranted Conclusion Rate: 0.0%).

### 8.3. CLI Evaluation Scripts Execution
1. **OCR Evaluation CLI:**
   - **Lệnh:** `python terra-trace/scripts/evaluate_ocr.py`
   - **Exit code:** `0`
   - **Verdict:** `BLOCKED [NO_IMAGES]` (Báo cáo trung thực, ghi nhận Tesseract v5.4.0.20240606).
2. **Retrieval Evaluation CLI:**
   - **Lệnh:** `python terra-trace/scripts/evaluate_retrieval.py`
   - **Exit code:** `0`
   - **Verdict:** `BLOCKED [NO_GROUND_TRUTH]` (Báo cáo trung thực, ghi nhận thiếu file manifest benchmark).
3. **Packaging Onboarding Inventory CLI:**
   - **Lệnh:** `python terra-trace/scripts/onboard_packaging_data.py --inventory`
   - **Exit code:** `0`
   - **Verdict:** `BLOCKED [NO_PHYSICAL_IMAGES]` (Phân loại 6 cấp chính xác: 20 declared, 0 on disk).

---

## 9. TRẠNG THÁI TỪNG STAGE CỦA RELEASE GATE

Kết quả chạy `scripts/release_gate.py`:

```
======================================================================
>>> FINAL RELEASE GATE STATUS: [CONDITIONAL] (Exit Code: 0)
    Stage 1  [PASS   ] Prompt Registry        (259.2ms) - All 4 prompts verified with correct SHA-256 digests.
    Stage 2  [PASS   ] Schema Contracts       (73.2ms)  - All 5 core contracts enforce extra='forbid' without drift.
    Stage 3  [PASS   ] SSRF & Security Guards (76.3ms)  - All 11 SSRF test vectors passed strict validation.
    Stage 4  [PASS   ] Audit Ledger           (10.1ms)  - Cryptographic hash chain and HMAC checkpoint authenticated.
    Stage 5  [PASS   ] Database Integration   (571.9ms) - Live PostgreSQL verified (PostgreSQL 18.6 on x86_64-windows; pgvector v0.8.6; schema and rollback confirmed).
    Stage 6  [BLOCKED] Physical OCR Dataset   (51.6ms)  - [NO_IMAGES] BLOCKED: No physical image assets (.jpg, .jpeg, .png, .webp, .tiff) found in repository. Real vision pipeline evaluation requires image files.
    Stage 7  [PASS   ] Pytest Test Suite      (36810.5ms) - ============================ 398 passed in 35.90s =============================
======================================================================
```

| Stage | Tên Stage | Trạng thái | Bằng chứng kiểm chứng |
|---|---|---|---|
| Stage 1 | Prompt Registry & Checksums | **PASS** | 4/4 prompt files khớp SHA-256 byte-level (`router`, `ocr_extractor`, `grounded_synthesizer`, `verifier`). |
| Stage 2 | Schema Contracts & Invariants | **PASS** | 5 core schemas tuân thủ nghiêm ngặt `extra='forbid'`, không có trường ngoài hợp đồng. |
| Stage 3 | SSRF & Security Guards | **PASS** | Chặn toàn bộ 11 vector tấn công SSRF (loopback IPv4/IPv6, cloud metadata 169.254.169.254, RFC1918, redis port). |
| Stage 4 | Persistent Audit Ledger | **PASS** | Chuỗi băm SHA-256 liên tục từ genesis và chữ ký HMAC-SHA256 checkpoint được xác minh. |
| Stage 5 | PostgreSQL / pgvector Gate | **PASS** | PostgreSQL 18.6 và pgvector v0.8.6 hoạt động bình thường, transaction rollback sạch. |
| Stage 6 | Physical Packaging OCR Gate | **BLOCKED** | Báo cáo trung thực: `[NO_IMAGES]`. 0 ảnh vật lý trên đĩa. Không làm giả trạng thái. |
| Stage 7 | Automated Test Suite | **PASS** | Toàn bộ 398/398 unit & integration tests vượt qua thành công trong 35.90 giây. |

---

## 10. RỦI RO CÒN LẠI VÀ HÀNH ĐỘNG CẦN NGƯỜI DÙNG THỰC HIỆN

### 10.1. Rủi ro còn lại (Remaining Risks)
1. **Thiếu tập ảnh vật lý thực tế (Physical Vision Data Gap):**
   - Mặc dù Tesseract v5.4.0 và gói ngôn ngữ tiếng Việt đã sẵn sàng, pipeline OCR thực tế chưa được kiểm định trên ảnh chụp camera thật (chưa đo lường được tác động của độ lóa bao bì nhôm, góc nghiêng chai lọ, vết gấp carton).
2. **Thiếu tập Ground Truth truy xuất được phê duyệt (Retrieval Annotation Gap):**
   - Chưa thể công bố chỉ số IR benchmark chính thức (Precision@K, Recall@K, MRR) cho đến khi các chuyên gia nghiệp vụ dán nhãn và phê duyệt tập truy vấn mẫu.

### 10.2. Hướng dẫn hành động cần người dùng thực hiện (Action Items for User)

#### Hành động 1: Cung cấp ảnh chụp bao bì vật lý
Để kích hoạt Stage 6 của Release Gate chuyển từ `[BLOCKED]` sang `[PASS]`, người dùng cần cung cấp tối thiểu 10 ảnh bao bì thực tế (hoặc đủ 20 ảnh tương ứng với manifest) vào thư mục:
`tests/fixtures/images/`

Sử dụng lệnh onboarding an toàn có kiểm tra hash, PII và kích thước:
```powershell
python terra-trace/scripts/onboard_packaging_data.py --onboard `
    --image path/to/real_sample.jpg `
    --text "Văn bản nhãn in trên bao bì thực tế" `
    --category carton `
    --lot "LOT-NUMBER" `
    --barcode "893XXXXXXXXXX"
```

#### Hành động 2: Cung cấp tập Ground-Truth Benchmark cho Retrieval
Để kích hoạt đánh giá Semantic Retrieval chất lượng cao, người dùng/chuyên gia nghiệp vụ cần tạo file:
`benchmarks/retrieval/manifest.json`

Dựa trên mẫu chuẩn đã được tạo sẵn tại:
`benchmarks/retrieval/annotation_template.json`

Mỗi truy vấn cần được gán nhãn:
- `review_status`: `"approved"`
- `approved_by`: `"tên_hoặc_id_chuyên_gia"`
- `relevant_document_ids`: danh sách evidence IDs hợp lệ có thật trong database.

Sau khi cung cấp, chạy lệnh:
```powershell
python terra-trace/scripts/evaluate_retrieval.py
```

---

## KẾT LUẬN CHUNG

Phase 9I đã hoàn thành đầy đủ tất cả các mục tiêu kỹ thuật:
1. **Kiểm chứng tính tái lập của Phase 9H:** Làm rõ hoàn toàn nguồn gốc của pixel buffer (Pillow in-memory raster) và các ví dụ lỗi OCR (Tesseract smoke run trên Pillow buffer); xác nhận công thức CER/WER, chuẩn hóa Unicode NFC và phân tách macro/micro averaging.
2. **Xây dựng quy trình Onboarding 6 cấp rõ ràng:** Phân định dứt khoát giữa số mẫu khai báo, ảnh tồn tại trên đĩa, ảnh hợp lệ, mẫu có ground truth, mẫu đủ điều kiện và mẫu bị bỏ qua.
3. **Thiết lập chuẩn quản trị Ground Truth Retrieval:** Mở rộng schema Pydantic, hỗ trợ negative queries, bắt buộc phê duyệt chuyên gia, kiểm tra sự tồn tại của document ID trong corpus và từ chối benchmark không có ground truth hợp lệ.
4. **Bảo toàn tính trung thực của Release Gate:** Stage 6 duy trì trạng thái `[BLOCKED] [NO_IMAGES]` và Semantic Retrieval duy trì `[BLOCKED] [NO_GROUND_TRUTH]`, không làm giả dữ liệu.
5. **Độ tin cậy hệ thống tuyệt đối:** Toàn bộ 398 tests và 20 benchmark reasoning cases đều PASS; toàn bộ 11 file tracked được bảo toàn.

