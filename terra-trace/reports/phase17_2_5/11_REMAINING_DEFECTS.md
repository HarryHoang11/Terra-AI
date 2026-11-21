# BÁO CÁO 11 — TỔNG KẾT KHUYẾT TẬT ĐÃ KHẮC PHỤC VÀ TỒN ĐỌNG (PHASE 17.2.5)

**Dự án:** Terra AI / Terra Trace  
**Trạng thái kiểm toán:** Hoàn tất toàn bộ khắc phục khuyết tật Phase 17.2.4 và Phase 17.2.5  

---

## 1. DANH SÁCH KHUYẾT TẬT ĐÃ ĐƯỢC KHẮC PHỤC TRIỆT ĐỂ

| Mã Khuyết tật | Mức độ Nghiêm trọng | Mô tả Vấn đề Trước khi Sửa | Giải pháp Khắc phục Triệt để | Trạng thái |
| :---: | :---: | :--- | :--- | :---: |
| **FINDING-PG-04** | **HIGH** | Policy Gate từ chối sai (False Rejection) các claim kiểm tra thành phần hóa chất trong sản phẩm thực phẩm (ví dụ: Natri Benzoat, Formaldehyde). | Bổ sung cờ `is_explicit_other_substance_domain` và `is_explicit_other_env_domain` trong `PolicyGateEngine`. | **RESOLVED** |
| **FINDING-QN-05** | **MEDIUM** | `QueryNormalizer` tự động gắn nhãn tiền tố `LOT-` cho các chuỗi bắt đầu bằng `BATCH-` dẫn đến sai lệch số lô (`LOT-BATCH-VNM...`). | Cập nhật logic trích xuất `extract_lots_from_text` giữ nguyên tiền tố `BATCH-`. | **RESOLVED** |
| **FINDING-QN-06** | **MEDIUM** | Câu hỏi hỏi về quy chuẩn chất phụ gia thực phẩm (`E171 Titan Dioxit`) bị gắn nhãn nhầm là câu hỏi mơ hồ thiếu số lô sản phẩm. | Bổ sung danh sách `is_domain_topic` để phân biệt câu hỏi tra cứu khoa học với câu hỏi truy xuất lô hàng. | **RESOLVED** |
| **DEFECT-GS1-01** | **MEDIUM** | Dữ liệu benchmark cũ chứa các mã vạch giả lập không tuân thủ thuật toán GS1 Mod-10 Check Digit khiến bộ chuẩn hóa từ chối hợp lệ. | Hiệu chỉnh toàn bộ mã vạch kiểm thử sang mã GS1 hợp lệ theo chuẩn quốc tế. | **RESOLVED** |
| **DEFECT-REPO-01** | **MEDIUM** | `PostgresEvidenceRepository` thiếu phương thức `list_all()` được định nghĩa trong giao ước trừu tượng `EvidenceRepositoryContract`. | Triển khai phương thức `list_all(limit=1000)` chuẩn xác trên PostgreSQL với phân trang an toàn. | **RESOLVED** |
| **DEFECT-GEM-02** | **LOW** | Mock unit test trong `test_gemini_resilience.py` chưa cập nhật địa chỉ endpoint cho mô hình di chuyển tự động `gemini-2.5-flash`. | Cập nhật mock route hỗ trợ cả mô hình cũ và mô hình mới di chuyển tự động. | **RESOLVED** |

---

## 2. CÁC TỒN ĐỌNG KHÔNG CHẶN PHÁT HÀNH (NON-BLOCKING DEFERRED ITEMS)

Không có bất kỳ khuyết tật Critical hoặc High nào tồn tại.
Một số cải tiến khuyến nghị cho giai đoạn tiếp theo (Phase 18):
1. **Phân tích Cụm Phơi nhiễm Độc chất Không gian (GIS Clustering):** Mở rộng tính toán phơi nhiễm từ bán kính hình học đơn giản sang mô hình phân tán khí quyển Gaussian Plume Model khi tích hợp dữ liệu trạm quan trắc gió thời gian thực.
2. **Cơ chế Cache Cấp độ Phân tán (Redis Vector Cache):** Bổ sung lớp cache phân tán cho các embedding phổ biến nhằm giảm thêm độ trễ P99 xuống dưới 0.5ms khi tải cao.
