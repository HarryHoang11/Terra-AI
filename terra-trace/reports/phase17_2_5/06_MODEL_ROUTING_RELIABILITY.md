# BÁO CÁO 06 — ĐIỀU PHỐI MÔ HÌNH, TỰ PHỤC HỒI VÀ HẠCH TOÁN CHI PHÍ (PHASE 17.2.5)

**Dự án:** Terra AI / Terra Trace  
**Tập tin triển khai:** `packages/providers/llm.py`, `packages/schemas/llm.py`  
**Bộ kiểm thử xác thực:** `tests/phase17_2_5/test_model_routing.py` (6/6 PASSED)  

---

## 1. MỤC TIÊU VÀ ĐỘNG LỰC

Các hệ thống AI trong môi trường sản xuất thường đối mặt với:
1. **Mô hình bị ngừng hoạt động (Model Deprecation):** Nhà cung cấp dịch vụ (Google Cloud / Gemini API) định kỳ ngừng hỗ trợ các phiên bản cũ (ví dụ: `gemini-1.5-flash`, `gemini-1.5-pro`), dẫn đến lỗi HTTP 404 nếu hệ thống không tự động di chuyển.
2. **Sự cố nghẽn mạng và sập chùm (Cascading Failures):** Lỗi HTTP 429 hoặc 503 nếu không có Circuit Breaker sẽ khiến hệ thống liên tục retry làm nghẽn toàn bộ socket và cạn kiệt connection pool.
3. **Mất kiểm soát ngân sách:** Thiếu cơ chế giám sát số lượng token và chi phí API theo thời gian thực.

---

## 2. CÁC TÍNH NĂNG VÀ KIẾN TRÚC TRIỂN KHAI

### 2.1. Tự động Di chuyển Mô hình Bị ngừng hỗ trợ (`resolve_active_model`)

Bảng tra cứu mô hình ngừng hỗ trợ và ánh xạ tự động:
- `gemini-1.5-flash` $\rightarrow$ `gemini-2.5-flash`
- `gemini-1.5-pro` $\rightarrow$ `gemini-2.5-pro`
- `gemini-1.0-pro` $\rightarrow$ `gemini-2.5-flash`

Phương thức `resolve_active_model(model_name)` trả về bộ giá trị `(resolved_model, was_migrated)`. Khi phát hiện mô hình cũ, hệ thống ghi log cảnh báo di chuyển minh bạch (`[MODEL_DEPRECATION_MIGRATION]`) mà không làm đứt gãy luồng xử lý của ứng dụng.

### 2.2. Điều phối Mô hình theo Tác vụ (`ModelTaskRouter`)

Để tối ưu hóa giữa tốc độ, độ thông minh và chi phí, hệ thống phân phối mô hình dựa trên loại tác vụ (`TaskType`):
- `TaskType.ROUTING`: `gemini-2.0-flash-lite` (Tốc độ cao, độ trễ cực thấp cho việc phân loại miền).
- `TaskType.EXTRACTION`: `gemini-2.0-flash-lite` (Trích xuất thực thể có cấu trúc).
- `TaskType.SYNTHESIS`: `gemini-2.5-flash` (Tổng hợp câu trả lời cân bằng và chuẩn xác).
- `TaskType.CRITIC`: `gemini-2.5-pro` (Mô hình suy luận sâu phục vụ phản biện đối kháng).
- `TaskType.GENERAL`: `gemini-2.5-flash` (Mô hình mặc định).

### 2.3. Bộ ngắt mạch Chống sập chùm (`CircuitBreaker`)

Được thiết kế an toàn luồng (`thread-safe` với `threading.Lock`):
- Trạng thái `CLOSED`: Cho phép các yêu cầu thực thi bình thường.
- Chuyển sang `OPEN`: Khi xảy ra 3 lỗi liên tiếp (`failure_threshold = 3`) hoặc gặp lỗi fatal (sai API key), mạch ngắt ngay lập tức, từ chối mọi yêu cầu tiếp theo trong 30 giây (`recovery_timeout_seconds = 30.0`) mà không gửi request ra mạng (fast-fail).
- Chuyển sang `HALF-OPEN`: Sau 30 giây, cho phép 1 yêu cầu canary thử nghiệm. Nếu thành công, mạch phục hồi về `CLOSED`; nếu thất bại, mạch quay lại `OPEN`.

### 2.4. Kế toán Hạch toán Token và Chi phí (`TokenCostAccountant`)

Tính toán chi phí tài chính chuẩn xác theo đơn giá chính thức của Google:
- `gemini-2.5-flash`: \$0.075 / 1 triệu token đầu vào, \$0.30 / 1 triệu token đầu ra.
- `gemini-2.5-pro`: \$1.25 / 1 triệu token đầu vào, \$5.00 / 1 triệu token đầu ra.
- `gemini-2.0-flash-lite`: \$0.0375 / 1 triệu token đầu vào, \$0.15 / 1 triệu token đầu ra.

Phương thức `get_summary()` cung cấp số liệu tổng hợp về tổng số token và tổng chi phí USD phục vụ giám sát và kiểm toán tài chính.

### 2.5. Thuật toán Exponential Backoff kèm Jitter Ngẫu nhiên (`compute_jittered_backoff`)

Ngăn chặn hiện tượng giông bão yêu cầu (thundering herd problem) khi nhiều worker cùng retry:
$$\text{Backoff} = \text{Uniform}(0.5 \times \min(\text{base} \cdot 2^{\text{attempt}}, \text{max\_backoff}), \min(\text{base} \cdot 2^{\text{attempt}}, \text{max\_backoff}))$$

---

## 3. KẾT QUẢ KIỂM THỬ XÁC MINH

Bộ kiểm thử `test_model_routing.py` đạt 6/6 PASSED:
1. `test_gemini_deprecation_resolution`: Xác minh chuyển đổi tự động `gemini-1.5-flash` và `gemini-1.5-pro`.
2. `test_task_based_model_routing`: Xác minh định tuyến chuẩn xác cho 5 loại tác vụ.
3. `test_circuit_breaker_transitions`: Xác minh chuyển trạng thái CLOSED -> OPEN -> HALF-OPEN -> CLOSED.
4. `test_provider_circuit_breaker_fast_fail`: Xác minh ngắt mạch khi gặp lỗi sập mạng.
5. `test_token_cost_accountant`: Xác minh hạch toán token và chi phí chính xác đến từng micro-dollar.
6. `test_jittered_backoff_bounds`: Xác minh biên độ thời gian chờ của backoff có jitter ngẫu nhiên.
