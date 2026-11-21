# BÁO CÁO 08 — ĐỘ TIN CẬY CƠ SỞ DỮ LIỆU VÀ BỘ NHỚ TRI THỨC CÓ CĂN CỨ (PHASE 17.2.5)

**Dự án:** Terra AI / Terra Trace  
**Tập tin triển khai:** `packages/memory/grounded_memory.py`, `services/retrieval/repository_contract.py`  
**Bộ kiểm thử xác thực:** `tests/phase17_2_5/test_memory_reliability.py` (4/4 PASSED), `tests/test_postgres_integration.py` (8/8 PASSED)  

---

## 1. MỤC TIÊU VÀ BỐI CẢNH

Hệ thống AI không thể duy trì độ tin cậy sản xuất nếu:
1. **Ô nhiễm bộ nhớ dài hạn (Memory Poisoning):** Dữ liệu giả thuyết tạm thời trong lúc suy luận (transient hypotheses) hoặc kết quả OCR chưa kiểm định bị ghi đè vào cơ sở dữ liệu vĩnh viễn.
2. **Nghẽn cổ chai kết nối (Connection Bottleneck):** Mỗi yêu cầu mở một TCP socket mới tới PostgreSQL mà không có connection pooling.
3. **Mất an toàn giao dịch:** Lỗi giao dịch làm rò rỉ dữ liệu thử nghiệm vào môi trường cơ sở dữ liệu thật.

---

## 2. KIẾN TRÚC VÀ CÁC ĐỘT PHÁ TRIỂN KHAI

### 2.1. Kiến trúc Bộ nhớ Tri thức Phân tầng Nhận thức (`GroundedKnowledgeMemory`)

Thiết lập 3 vùng không gian bộ nhớ phân tách nghiêm ngặt:
1. **Working Memory (`MemoryScope.WORKING`):**
   - Lưu trữ các giả thuyết suy luận trung gian, ngữ cảnh hội thoại hiện tại.
   - Trạng thái mặc định: `ReviewStatus.RAW`.
   - Có thể dọn dẹp sạch sẽ (`clear_working_memory()`) vào cuối mỗi phiên làm việc.
2. **Quarantine Buffer (`MemoryScope.QUARANTINE`):**
   - Vùng đệm cách ly dành cho các dữ liệu ứng viên mới trích xuất.
   - Bắt buộc phải có danh sách bằng chứng nguồn (`source_evidence_ids`).
3. **Long-Term Verified Knowledge Ledger (`MemoryScope.LONG_TERM`):**
   - Sổ cái tri thức dài hạn bất biến.
   - **Cổng ghi kiểm soát (Quarantine Write-Gate):** Chỉ cho phép thăng cấp (`promote_to_verified`) khi và chỉ khi:
     - Trạng thái là `ReviewStatus.VERIFIED` hoặc `ReviewStatus.PUBLISHED`.
     - Danh sách `source_evidence_ids` không được rỗng.
     - Cung cấp mã ủy quyền kiểm duyệt (`verifier_token`).
   - Mọi vi phạm đều nâng ngoại lệ `MemoryQuarantineViolationError` và chặn ghi lập tức.

### 2.2. Hồ chứa Kết nối PostgreSQL & pgvector (`PostgresConnectionPoolManager`)

- Kế thừa và mở rộng từ Phase 17.2.4:
  - Khởi tạo lười (`lazy-initialization`): Không chiếm giữ socket khi import module.
  - Tái sử dụng kết nối an toàn với `psycopg_pool.ConnectionPool`.
  - Tự động đăng ký vector type (`register_vector`) trên mọi kết nối được checkout.
  - Hỗ trợ giám sát trạng thái pool (`get_pool_status()`): `min_size=2`, `max_size=10`, `timeout=5.0s`.
  - Hỗ trợ giải phóng sạch sẽ khi tắt hệ thống (`close_pool()`, `close_all()`).

---

## 3. KẾT QUẢ KIỂM THỬ XÁC MINH

- **`test_memory_reliability.py` (4/4 PASSED):**
  1. `test_working_memory_lifecycle`: Vòng đời bộ nhớ tạm và xóa an toàn.
  2. `test_quarantine_write_gate_rejects_unverified`: Chặn thăng cấp bản ghi có trạng thái RAW hoặc NORMALIZED.
  3. `test_quarantine_rejects_missing_evidence`: Chặn thăng cấp bản ghi không có ID chứng cứ đính kèm.
  4. `test_successful_promotion_to_long_term_ledger`: Thăng cấp thành công khi có đủ điều kiện xác thực.
- **`test_postgres_integration.py` (8/8 PASSED):**
  - Kết nối thực tế tới PostgreSQL 18 trên cổng 2402: PASSED.
  - Tính toán khoảng cách cosine vector `<=>` pgvector 1536 chiều: PASSED.
  - Khởi tạo schema và trigger bảo vệ bản ghi bất biến (`protect_verified_evidence`): PASSED.
  - Rollback giao dịch sạch sẽ và xử lý ngắt kết nối an toàn (fail-closed): PASSED.
