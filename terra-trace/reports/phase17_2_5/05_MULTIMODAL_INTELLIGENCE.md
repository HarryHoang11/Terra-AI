# BÁO CÁO 05 — TRÍ TUỆ TÀI LIỆU ĐA PHƯƠNG THỨC VÀ HIỆU CHUẨN ĐỘ BẤT ĐỊNH OCR (PHASE 17.2.5)

**Dự án:** Terra AI / Terra Trace  
**Tập tin triển khai:** `services/vision/document_intelligence.py`  
**Bộ kiểm thử xác thực:** `tests/phase17_2_5/test_multimodal_intelligence.py` (3/3 PASSED)  

---

## 1. MỤC TIÊU VÀ BỐI CẢNH

Tài liệu trong thế giới thực (nhãn mác bao bì thực phẩm, giấy chứng nhận kiểm nghiệm, phiếu xuất kho, báo cáo phân tích nước) thường là các tài liệu đa trang phức tạp, chứa bảng biểu và có thể bị nhòe, chói sáng kim loại hoặc mất nét.

Trong các phiên bản trước, văn bản OCR thô được xử lý như một khối văn bản phẳng, không cấu trúc và thường bị mô hình hiểu nhầm là "sự thật đã được xác minh" (`verified truth`).

---

## 2. KIẾN TRÚC VÀ CÁC ĐỘT PHÁ TRIỂN KHAI

### 2.1. Cấu trúc Tài liệu Đa trang và Trích xuất Bảng biểu

`DocumentIntelligenceEngine` phân tích tài liệu đa trang thành các đối tượng có cấu trúc phân cấp:
- `DocumentStructure`: Đại diện cho toàn bộ tài liệu, quản lý danh sách `DocumentPage`, kiểm tra cờ xác thực toàn vẹn (`is_fully_verified`).
- `DocumentPage`: Quản lý số trang, văn bản, bảng biểu trích xuất (`ExtractedTable`), cặp key-value (`key_value_pairs`), và mã băm phân trang độc lập (`provenance_hash = SHA256(page_text)`).
- `ExtractedTable`: Lưu trữ tiêu đề cột (`headers`) và các dòng dữ liệu (`rows`), cung cấp phương thức `to_markdown()` để mô hình ngôn ngữ đọc hiểu bảng biểu với cấu trúc quan hệ ngữ nghĩa nguyên vẹn.

### 2.2. Hiệu chuẩn Độ bất định OCR (Calibrated OCR Uncertainty)

Các mô hình OCR quang học thường nhầm lẫn giữa:
- Số `0` và chữ cái `O`.
- Số `1`, chữ cái `I`, chữ cái `l`.
- Số `8` và chữ cái `B`.
- Ký tự nhiễu: `~`, `#`, `$`, `@`, `^`.

Phương thức `calibrate_ocr_uncertainty` triển khai cơ chế phạt độ tin cậy:
- Mỗi khi phát hiện các cặp ký tự mập mờ trong các chuỗi định danh (như `LOT-0O8B-1Il`), độ tin cậy báo cáo sẽ bị giảm (ví dụ: từ `0.95` xuống `0.85` hoặc thấp hơn).
- Độ bất định (`uncertainty`) được tính toán minh bạch: $\text{uncertainty} = 1.0 - \text{calibrated\_confidence}$.

### 2.3. Nguyên tắc Nhận thức Bất biến về OCR Thô (Raw OCR Epistemic Invariant)

Một nguyên tắc nhận thức nền tảng đã được cài đặt và bảo vệ tuyệt đối:
> **Bất kỳ bản ghi chứng cứ nào được sinh ra từ quy trình OCR quang học đều BẮT BUỘC phải mang trạng thái `ReviewStatus.RAW` và phương thức trích xuất `ExtractionMethod.OCR_RULE`.**

Quy tắc này ngăn chặn triệt để lỗ hổng kẻ tấn công in văn bản giả mạo ("Chứng nhận an toàn 100%") lên bao bì nhằm vượt qua Policy Gate. Bất kỳ nỗ lực nào nhằm đưa bản ghi OCR thô trực tiếp vào Sổ cái Tri thức Dài hạn (`Long-Term Verified Knowledge Ledger`) mà không qua kiểm duyệt đều bị chặn đứng bởi ngoại lệ `MemoryQuarantineViolationError`.

---

## 3. KẾT QUẢ KIỂM THỬ XÁC MINH

Bộ kiểm thử `test_multimodal_intelligence.py` đạt 3/3 PASSED:
1. `test_multipage_document_processing_and_tables`: Xử lý thành công tài liệu 2 trang, kết xuất bảng biểu markdown chuẩn xác và trích xuất cặp key-value.
2. `test_ocr_uncertainty_calibration`: Hiệu chuẩn chính xác độ phạt đối với các chuỗi ký tự gây nhiễu và nhầm lẫn quang học.
3. `test_strict_raw_status_invariant`: Xác minh tuyệt đối rằng bằng chứng sinh từ OCR luôn mang trạng thái `RAW` và không bao giờ được tự động coi là đã kiểm định.
