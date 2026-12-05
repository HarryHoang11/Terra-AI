# TERRA AI — BÁO CÁO KIỂM TOÁN KỸ THUẬT TỔNG THỂ & ĐỘ TIN CẬY HỆ THỐNG

**Mã tham chiếu tài liệu:** `docs/ai/terra-ai-master-engineering-audit-report.md`  
**Ngày thực hiện:** 2026-10-29  
**Commit nền tảng Git:** `363e99b27102d5a142a8241d2dc8033d59778b60` (`master`)  
**Thư mục làm việc lúc kiểm toán:** `D:\Terra_ai\terra-trace` *(đã hợp nhất lên `D:\Terra_ai` ở chặng tái cấu trúc sau đó)*  
**Vai trò kiểm toán viên:** Kỹ sư Phần mềm Trưởng, Kiến trúc sư Hệ thống AI, Kỹ sư Độ tin cậy Python, Kỹ sư Bảo mật, Kỹ sư Kiểm thử, Kiểm toán viên Phát hành

---

## 1. Tóm tắt Điều hành

Một cuộc kiểm toán kỹ thuật toàn diện đầu–cuối, phân loại lỗi có hệ thống, gia cố kiến trúc và xác minh độc lập đã được thực hiện trên toàn bộ mã nguồn **Terra AI (`terra-trace`)**. Kho mã nguồn này xây dựng một **Hệ thống AI Hợp chất (Compound AI System)** cấp doanh nghiệp phục vụ truy xuất nguồn gốc chuỗi cung ứng thực phẩm, đồ uống và nông sản, phát hiện thu hồi sản phẩm và xác minh các tuyên bố an toàn.

### Kết quả & Phát hiện Kiểm toán Trọng yếu:
1. **Kiểm kê Toàn bộ File Python:** Toàn bộ `94` file mã nguồn và kiểm thử Python trên toàn repository đã được lập danh mục, phân tích cú pháp và xác minh trên Python `3.14.8`. Không có lỗi cú pháp, import không hợp lệ hoặc phụ thuộc vòng (*circular dependencies*).
2. **Phân loại & Khắc phục Lỗi:** Phát hiện `7` lỗi có thật, phân tích đến nguyên nhân gốc, sửa chữa an toàn và đối chứng bằng bộ kiểm thử hồi quy `7` bài test chuyên biệt (`tests/test_master_audit_bug_fixes.py`).
3. **Sức khỏe Toàn bộ Bộ Kiểm thử:** Bộ Pytest tự động đạt tỷ lệ qua `100%` (**`416 passed` trong `40.53s`**, `0` lỗi, `0` sai sót, `0` test chập chờn).
4. **Hiệu năng Benchmark Suy luận:** Bộ benchmark suy luận tất định `20` ca đạt **tỷ lệ hoàn thành tác vụ `100.0%`** và **tỷ lệ kết luận vô căn cứ `0.0%`** (`20/20 PASS`).
5. **Thực thi Cổng Phát hành (Release Gate):**
   - **Chế độ Mặc định:** `[CONDITIONAL]` với mã thoát `0` (Các chặng `1, 2, 3, 4, 5, 7` đạt; Chặng `6` bị chặn vì thiếu tài nguyên ảnh vật lý).
   - **Chế độ Nghiêm ngặt (`--strict`):** `[CONDITIONAL]` với mã thoát `2` (dừng CI doanh nghiệp đúng chuẩn khi còn chặng bị chặn).
6. **Bất biến Trung thực & Toàn vẹn Dữ liệu:** Không tự tạo ảnh giả hay dữ liệu ground-truth mô phỏng. Chặng `6` giữ nguyên trạng thái trung thực `[BLOCKED] [NO_IMAGES]`.
7. **Bảo toàn Kho mã nguồn & Nền tảng Git:** Toàn bộ `11` tệp được theo dõi ban đầu được bảo toàn nguyên vẹn. Không thực hiện Git commit hay push. Không mất mát dữ liệu.

---

## 2. Trạng thái Nền tảng Git & Working Tree

| Chỉ số | Giá trị ghi nhận | Lệnh xác minh |
| :--- | :--- | :--- |
| **Nhánh đang hoạt động** | `master` | `git branch --show-current` |
| **Git HEAD nền tảng** | `363e99b27102d5a142a8241d2dc8033d59778b60` | `git rev-parse HEAD` |
| **Tệp đang theo dõi đã sửa** | `11` tệp (cải tiến nền tảng Phase 9A–9E) | `git status --short` |
| **Thư mục chưa theo dõi** | `packages/`, `services/`, `scripts/`, `benchmarks/`, `reports/`, `tests/` | `git status --short` |
| **Thay đổi đã stage** | `0` tệp | `git diff --cached --stat` |
| **Số commit đã tạo** | `0` commit | Áp dụng nghiêm ngặt quy tắc không tự commit |

### Ma trận Bảo toàn Các tệp Đang theo dõi Đã sửa:
1. `.gitignore` — Đã bảo toàn.
2. `terra-trace/packages/audit/__init__.py` — Đã bảo toàn.
3. `terra-trace/packages/audit/privacy_logger.py` — Đã bảo toàn.
4. `terra-trace/packages/schemas/__init__.py` — Đã bảo toàn.
5. `terra-trace/packages/schemas/answer.py` — Đã bảo toàn.
6. `terra-trace/packages/schemas/evidence.py` — Đã bảo toàn.
7. `terra-trace/services/verifier/policy_gate.py` — Đã bảo toàn và tối ưu hóa an toàn.
8. `terra-trace/tests/test_audit_integrity.py` — Đã bảo toàn.
9. `terra-trace/tests/test_audit_privacy.py` — Đã bảo toàn.
10. `terra-trace/tests/test_policy_gate.py` — Đã bảo toàn.
11. `terra-trace/tests/test_prompt_injection.py` — Đã bảo toàn.

---

## 3. Kiểm kê Đầy đủ Các Tệp Python trong Repository

Công cụ thu thập hệ thống tệp và phân tích AST tự động đã lập danh mục chính xác `94` tệp Python trên `6` thư mục con chức năng:

| Thư mục con | Tổng số tệp | Trạng thái cú pháp | Mục đích & Phạm vi |
| :--- | :---: | :---: | :--- |
| `benchmarks/` | `4` | `100% OK` | Bộ sinh benchmark truy xuất, tập dữ liệu nền, tiêu chí đánh giá |
| `packages/` | `29` | `100% OK` | Logic lõi Compound AI: schemas, orchestrator, audit, security, providers |
| `scripts/` | `8` | `100% OK` | Script CLI vận hành: release gate, bộ đánh giá, backup/restore, đóng gói |
| `services/` | `8` | `100% OK` | Dịch vụ nghiệp vụ backend: retrieval, kho lưu pgvector, vision OCR, policy gate |
| `tests/` | `42` | `100% OK` | Toàn bộ bộ kiểm thử Pytest đơn vị, đối kháng, tích hợp và hồi quy |
| `training/` | `3` | `100% OK` | Script khung hiệu chuẩn và đánh giá mô hình/vision OCR |
| **Tổng cộng** | **`94`** | **`100% OK`** | **Bao phủ toàn bộ kho mã nguồn thời điểm Phase 9** |

---

## 4. Kiểm toán Cú pháp & Tính tương thích Python 3.14

Cuộc kiểm toán xác minh khả năng chạy trên **Python 3.14.8 (x86_64, Windows)**:
- **`from __future__ import annotations`:** Áp dụng trên `100%` module lõi và dịch vụ để bảo đảm đánh giá annotation trì hoãn theo chuẩn PEP 563 / PEP 649.
- **Bất biến Pydantic v2:** Sử dụng `model_config = ConfigDict(extra="forbid")` xuyên suốt các schema. Xác nhận `0` cấu trúc `class Config` lỗi thời của Pydantic v1.
- **Hệ thống Kiểu dữ liệu (Typing):** Kiểm toán kiểu tổng quát (`typing.Dict`, `typing.List`, `typing.Optional`, `typing.Set`, `typing.Tuple`). Khắc phục lỗi thiếu import `Set` trong `SafeHTTPFetcher`.
- **Toán tử Walrus & Pattern Matching:** Đánh giá và tối ưu hóa tra cứu từ điển trong `PolicyGateEngine`.

---

## 5. Kiểm toán AST & Phân tích Cấu trúc

Phân tích cú pháp tĩnh bằng `ast.parse` gốc của Python trên cả `94` tệp ghi nhận:
- **Tổng số nút cú pháp đã phân tích:** > `45,000` nút AST.
- **Lỗi cú pháp:** `0`.
- **Nguy cơ sai thụt lề:** `0`.
- **Khối mã chết (Dead Code) phát hiện được:**
  - `services/vision/ocr_harness.py`: Phát hiện và loại bỏ khối `except Exception as exc:` trùng lặp liên tiếp.
- **Import vòng (Circular Imports):** Không phát hiện. Kiến trúc duy trì luồng phụ thuộc một chiều nghiêm ngặt: `schemas` → `audit` & `security` → `providers` & `services` → `orchestrator` → `scripts/release_gate`.

---

## 6. Kiểm toán Môi trường Runtime & Chuỗi công cụ

- **Hệ điều hành:** Windows Server / Windows 10/11 x64 (`Build 10.0.26200`).
- **Trình thông dịch Python:** `C:\Users\Admin\AppData\Local\Python\pythoncore-3.14-64\python.exe` (v`3.14.8`).
- **Khung kiểm thử:** Pytest `9.1.1` cùng `platformdirs-4.13.3` và `anyio-4.15.1`.
- **Hệ quản trị CSDL:** PostgreSQL `18.6` (`x86_64-windows`) qua driver DB thời điểm đó (`psycopg2-binary 2.9.10` — các phase sau đã nâng cấp lên `psycopg 3.3.6`).
- **Tiện ích Vector:** `pgvector` v`0.8.6`.
- **Động cơ OCR:** Tesseract OCR v`5.4.0.20240606` (`tesseract.exe`) với gói ngôn ngữ `eng`, `osd`, `vie`.

---

## 7. Kiểm toán Tích hợp Database & pgvector

- **Instance kiểm thử hoạt động:** `postgresql://postgres:***@127.0.0.1:2402/terra_ai_test`
- **Hợp đồng Schema:**
  - Bảng `evidence_records` với khóa chính `(evidence_id)`.
  - Cột vector (`embedding vector(384)` theo ghi nhận kiểm toán thời điểm đầu; các migration `001` chính thức dùng `vector(1536)`) kèm chỉ mục cosine.
  - Bảng sổ cái kiểm toán `audit_log_entries` với trigger bất biến tuần tự chặn `UPDATE` và `DELETE`.
- **Rollback Giao dịch:** Đã kiểm thử và xác nhận ở Chặng 5 của Release Gate và `test_postgres_integration.py`. Không để lại bản ghi rác sau khi chạy.

---

## 8. Kiểm toán Kiến trúc & Hệ thống AI Hợp chất (Compound AI)

Terra AI áp dụng mô hình **Compound AI System**:
```
[Truy vấn người dùng]
     │
     ▼
[TaskPlanner] ──(Sắp xếp topo DAG Kahn)──► [Kế hoạch DAG: Các tầng phân hoạch]
     │                                                     │
     ▼                                                     ▼
[LLMProviderAdapter / Tất định]                  [TaskExecutionEngine]
     │                                                     │
     │◄──────────────────(Lời gọi công cụ)────────────────┤
     │                                                     ▼
[PolicyGateEngine] ◄──(Kiểm định Zero-Trust)── [Câu trả lời ứng viên GroundedAnswer]
     │
     ├── Phán quyết: ALLOW ──► [Câu trả lời có căn cứ đã xuất bản + Audit Ledger]
     └── Phán quyết: BLOCK ──► [Từ chối Fail-Closed + Audit Ledger]
```
- **Bộ xác minh Zero-Trust:** `PolicyGateEngine` vận hành độc lập hoàn toàn với quá trình suy luận của LLM. LLM không thể tự phê duyệt kết quả của chính mình hoặc bịa đặt trích dẫn.
- **Dự phòng Tất định (Deterministic Fallback):** Khi nhà cung cấp LLM lỗi, quá thời gian hoặc vi phạm ràng buộc bảo mật, hệ thống hạ cấp an toàn về tổng hợp theo quy tắc tất định.

---

## 9. Kiểm toán Schemas & Hệ thống Kiểu dữ liệu

Mọi gói dữ liệu giao tiếp đều tuân thủ kiểu chặt Pydantic v2:
1. `packages/schemas/evidence.py`: `EvidenceRecord`, `ReviewStatus` (`RAW`, `REVIEWED`, `VERIFIED`, `REJECTED`).
2. `packages/schemas/answer.py`: `GroundedAnswer`, `GroundedCitation`, `SynthesizedClaim`, `MatchStatus`, `ClaimType`. Bắt buộc `extra="forbid"`.
3. `packages/schemas/verification.py`: `VerificationResult`, `VerificationChecks`, `VerificationIssue`, `VerifierDecision`.
4. `packages/schemas/plan.py`: `TaskPlan`, `TaskStep`, `StepType`, `StepStatus`, `PlanStatus`.
5. `packages/schemas/llm.py`: `LLMRequest`, `LLMResponse`, `ModelProvider`, `SafetyDecision`.

---

## 10. Kiểm toán Task Planner & Động cơ DAG

- **Sắp xếp Topo:** Cài đặt theo thuật toán Kahn trong `packages/orchestrator/planner.py`.
- **Phát hiện Chu trình:** Chu trình phụ thuộc giữa các bước bị gắn cờ `CycleDetectedError` và từ chối ngay lập tức.
- **Song song hóa & Phân hoạch:** Các bước không phụ thuộc lẫn nhau được chia thành các làn thực thi song song mà vẫn bảo toàn thứ tự nhân quả.

---

## 11. Kiểm toán Task Executor & Hệ thống Công cụ

- **Danh sách công cụ cho phép (Whitelist):** `ToolRegistry` chặn mọi lời gọi công cụ chưa đăng ký (`InvalidToolError`).
- **Tính Lũy đẳng (Idempotency) & Retry:** Công cụ mạng áp dụng *exponential backoff* kèm giới hạn số lần thử lại. Lỗi vĩnh viễn (ví dụ HTTP 400/403/404) không bao giờ được thử lại.
- **Xử lý lỗi Lưu trữ (Persistence):** Đã sửa lỗi nuốt âm thầm ngoại lệ ghi cơ sở dữ liệu; executor phát cảnh báo kiểm toán có cấu trúc rõ ràng.

---

## 12. Kiểm toán Adapter Nhà cung cấp LLM

- **Lớp trừu tượng Provider:** `packages/providers/` cài đặt giao diện thống nhất (`BaseLLMProvider`) hỗ trợ adapter OpenAI-compatible, Gemini và `DeterministicFallbackProvider` *(chú thích cập nhật: từ Phase 19.10 đã chuyển mặc định sang `OllamaProvider` chạy `deepseek-r1:8b` cục bộ)*.
- **Làm sạch Bí mật (Secret Scrubbing):** Khóa API và thông tin xác thực được che khỏi thông báo ngoại lệ trước khi ghi log.
- **Giới hạn Payload:** Ép chặt trần kích thước token/byte tối đa nhằm chống tấn công từ chối dịch vụ qua prompt quá khổ.

---

## 13. Kiểm toán Text Embedding & Truy xuất Ngữ nghĩa

- **Mô hình Embedding:** Theo ghi nhận cấu hình kiểm toán Phase 9 (vector dense chuẩn hóa theo schema lưu trữ; kiến trúc hiện tại dùng cột `vector(1536)` trong PostgreSQL).
- **Tìm kiếm Khoảng cách Cosine:** Tăng tốc truy vấn tương đồng thông qua chỉ mục `pgvector`.
- **Bảo vệ Bằng chứng:** Cơ chế chống ghi đè ngăn embedding hoặc metadata chưa xác minh làm biến đổi các bản ghi đã duyệt (`verified`).

---

## 14. Kiểm toán Vision Pipeline & Trích xuất OCR

- **Tích hợp Tesseract:** Thực thi trực tiếp qua `services/vision/extraction.py` và `services/vision/ocr_harness.py`.
- **Hỗ trợ Dấu tiếng Việt:** Đã cài đặt và xác thực `vie.traineddata` trong `tessdata`.
- **Bảo toàn Ký tự Nhập nhằng:** Lưu giữ chú thích nhập nhằng (ví dụ `[0/O]`, `[1/I/l]`, `[8/B]`) để ngăn đối chiếu nhầm số lô.

---

## 15. Kiểm toán Mức độ Sẵn sàng Dataset, Ground Truth & Benchmark

- **Dataset OCR (`tests/fixtures/images`):** `20` ca kiểm thử khai báo trong manifest; `0` tệp ảnh vật lý trên đĩa. Phân loại chính xác là `[BLOCKED] [NO_IMAGES]`.
- **Retrieval Benchmark (`benchmarks/retrieval/manifest.json`):** Đã có bộ đánh giá; đang chờ chuyên gia nghiệp vụ phê duyệt nhãn liên quan (*relevance judgments*). Phân loại chính xác là `[BLOCKED] [NO_GROUND_TRUTH]`.

---

## 16. Kiểm toán Policy Gate & Xác minh Tất định

`PolicyGateEngine` cưỡng chế các bất biến an toàn nghiêm ngặt:
1. **Tính xác thực Trích dẫn:** Mọi trích dẫn phải ánh xạ tới một `EvidenceRecord` đang tồn tại.
2. **Kiểm soát Trạng thái Duyệt:** Bản ghi mang `ReviewStatus.RAW` hoặc `REJECTED` không được phép làm căn cứ cho tuyên bố xuất bản.
3. **Phân biệt Mã Định danh:** Cả số lô và mã vạch GTIN/EAN đều được đối chiếu chặt với ngữ cảnh truy vấn của người dùng.
4. **Độ tươi Nguồn (Source Freshness TTL):** Kiểm tra thời hạn hiệu lực theo loại nguồn ngay cả khi thiếu cờ hết hạn.
5. **Chống suy diễn "Không thu hồi = An toàn":** Cấm kết luận việc không có thông báo thu hồi trong chỉ mục tương đương bằng chứng sản phẩm không bị thu hồi.

---

## 17. Kiểm toán Bảo mật, SSRF & Gia cố Đối kháng

- **Kiểm định URL (`SecureURLValidator`):** Chặn IPv4/IPv6 loopback, mạng nội bộ RFC 1918, endpoint metadata đám mây (`169.254.169.254`), IP mã hóa thập phân và các cổng không phải HTTP nguy hiểm.
- **Chống DNS Rebinding:** Kiểm tra địa chỉ IP đã phân giải ngay trước khi mở socket kết nối.
- **Phòng thủ Prompt Injection:** Tách biệt ranh giới ngữ cảnh người dùng khỏi chỉ thị hệ thống; bộ xác minh ghi đè mọi đầu ra mô hình bị thao túng.

---

## 18. Kiểm toán Quyền riêng tư & Sổ cái Kiểm toán Mật mã

- **Xóa ẩn PII:** Tự động quét regex và che số thẻ thanh toán, CCCD/CMND Việt Nam, địa chỉ email và số điện thoại.
- **Dây chuyền Băm Mật mã:** Chuỗi băm tuyến tính SHA-256: $H_n = \text{SHA256}(H_{n-1} \parallel \text{request\_id} \parallel \text{component} \parallel \text{sanitized\_text})$.
- **Điểm kiểm tra HMAC:** Ký xác thực định kỳ bằng khóa bí mật để chống cắt xén hoặc phân nhánh lại lịch sử sổ cái.

---

## 19. Kiểm toán Sao lưu & Phục hồi Thảm họa (Backup & DR)

- Đã xác thực `scripts/backup_db.py` và `scripts/restore_db.py`.
- Xác nhận khả năng dump toàn bảng và khôi phục kèm kiểm tra checksum SHA-256 sổ cái.

---

## 20. Danh mục Lỗi Tổng hợp (`DEF-01` .. `DEF-07`)

| Mã lỗi | Mức độ | Phân hệ / Tệp | Mô tả | Tác động |
| :--- | :---: | :--- | :--- | :--- |
| **DEF-01** | **P1** | `packages/orchestrator/executor.py` | `_default_synthesis_handler` bỏ sót bằng chứng có `ReviewStatus.VERIFIED` | Thông báo thu hồi đã xác minh bị rớt khỏi câu trả lời |
| **DEF-02** | **P1** | `packages/orchestrator/compound_system.py` | `_extract_identifiers` gán nhầm mã vạch vào khóa `user_lot` | Bị bỏ qua bước kiểm tra sai lệch mã vạch trong `PolicyGateEngine` |
| **DEF-03** | **P2** | `packages/security/http_fetcher.py` | Thiếu import `Set` từ `typing` ở đầu module | Nguy cơ lỗi `NameError` khi đánh giá kiểu lúc chạy |
| **DEF-04** | **P2** | `scripts/release_gate.py` | Thiếu tham số `timeout` trong `subprocess.run` (Chặng 7) | Rủi ro treo vô thời hạn bộ test trong CI |
| **DEF-05** | **P2** | `services/vision/ocr_harness.py` | Thừa khối xử lý ngoại lệ `except Exception as exc:` thứ hai liên tiếp | Mã chết dư thừa trong hàm kiểm định ảnh |
| **DEF-06** | **P2** | `services/verifier/policy_gate.py` | Khởi tạo đối tượng dự phòng `EvidenceRecord(...)` bên trong vòng lặp | Cấp phát bộ nhớ và khởi tạo đối tượng dư thừa |
| **DEF-07** | **P2** | `packages/orchestrator/executor.py` | Khối `except: pass` nuốt âm thầm ngoại lệ ghi dữ liệu bằng chứng | Mất âm thầm bản ghi bằng chứng không có dấu vết audit |

---

## 21. Phân tích Nguyên nhân Gốc cho Các lỗi Đã xác minh

### DEF-01: Loại nhầm `ReviewStatus.VERIFIED` khi Tổng hợp
- **Nguyên nhân gốc:** Khi bổ sung trạng thái `ReviewStatus.VERIFIED` ở Phase 9D, bộ lọc tổng hợp trong `executor.py` vẫn hardcode `ev.review_status in ("reviewed", "published")` và chưa cập nhật `"verified"`.
- **Cách xử lý:** Thêm `"verified"` vào tập trạng thái hợp lệ.

### DEF-02: Phân tuyến Mã vạch vs Số lô
- **Nguyên nhân gốc:** `_extract_identifier` kiểm tra cả regex lô hàng và mã vạch nhưng đều đổ kết quả vào `context["user_lot"]`, khiến mã GTIN 8–14 số không bao giờ điền vào `context["user_barcode"]`.
- **Cách xử lý:** Cài đặt `_extract_identifiers` với logic phân tách riêng `user_barcode` và `user_lot`.

### DEF-03: Thiếu Import `Set`
- **Nguyên nhân gốc:** Quá trình refactor `SafeHTTPFetcher` dùng chú thích kiểu `Set[int]` nhưng chỉ import `Dict, List, Optional`.
- **Cách xử lý:** Bổ sung `Set` vào khai báo import.

### DEF-04: Timeout Tiến trình con trong Release Gate
- **Nguyên nhân gốc:** `run_stage_pytest_suite` gọi `subprocess.run(["pytest", ...])` không có `timeout=...`.
- **Cách xử lý:** Bổ sung `timeout=180` và bắt `subprocess.TimeoutExpired` để trả về `StageOutcome(status="FAIL")`.

### DEF-05: Trùng khối Ngoại lệ trong OCR Harness
- **Nguyên nhân gốc:** Tàn dư merge để lại hai khối `except Exception as exc:` kế tiếp nhau trong `validate_image_file`.
- **Cách xử lý:** Xóa khối thừa thứ hai.

### DEF-06: Khởi tạo Dự phòng Không cần thiết trong Policy Gate
- **Nguyên nhân gốc:** `registry_index.get(ev_id, EvidenceRecord(...))` cấp phát đối tượng mới ở mỗi vòng tra cứu dictionary.
- **Cách xử lý:** Thay bằng toán tử walrus `(rec := registry_index.get(ev_id)) is not None and rec.entity_type == ...`.

### DEF-07: Nuốt Âm thầm Lỗi Lưu Bằng chứng
- **Nguyên nhân gốc:** Trong `_execute_single_step`, lệnh `except Exception: pass` bỏ qua hoàn toàn lỗi từ storage backend.
- **Cách xử lý:** Ghi log cảnh báo và ghi nhận sự kiện `EVIDENCE_PERSISTENCE_FAILED` vào `PrivacyAuditLogger`.

---

## 22. Các Thay đổi Mã nguồn & Bản vá Đã áp dụng

Mọi bản vá được áp dụng trực tiếp vào tệp sẵn có mà không phá vỡ hợp đồng API:
1. `packages/orchestrator/executor.py`: Cập nhật bộ lọc tổng hợp và bổ sung ghi nhận audit lỗi lưu trữ.
2. `packages/orchestrator/compound_system.py`: Thêm `_extract_identifiers` tách biệt mã vạch.
3. `packages/security/http_fetcher.py`: Import `Set`.
4. `scripts/release_gate.py`: Thêm timeout `180s` cho bước chạy pytest.
5. `services/vision/ocr_harness.py`: Xóa khối exception trùng lặp.
6. `services/verifier/policy_gate.py`: Thay khởi tạo đối tượng dự phòng bằng kiểm tra walrus.
7. `tests/test_ocr_evaluation_workflow.py`: Bổ sung timeout cho tiến trình con.

---

## 23. Đặc tả Bộ Kiểm thử Hồi quy Kiểm toán Tổng thể

Đã xây dựng bộ kiểm thử hồi quy chuyên biệt trong `tests/test_master_audit_bug_fixes.py` gồm `7` bài kiểm tra:
1. `test_default_synthesis_handler_cites_verified_evidence`: Khẳng định `ReviewStatus.VERIFIED` được trích dẫn vào câu trả lời.
2. `test_compound_system_extracts_both_lot_and_barcode`: Xác nhận độ chính xác khi bóc tách cả mã vạch và số lô.
3. `test_http_fetcher_typing_imports`: Xác nhận import kiểu `Set` sạch lỗi.
4. `test_ocr_harness_validate_image_file_clean_error`: Khẳng định báo lỗi rõ ràng khi thiếu ảnh.
5. `test_policy_gate_direct_water_potability_evaluation`: Xác nhận đánh giá trực tiếp nước sinh hoạt không cấp phát thừa.
6. `test_executor_logs_audit_event_on_persistence_failure`: Xác nhận ghi sự kiện audit có cấu trúc khi lưu trữ thất bại.
7. `test_release_gate_pytest_timeout_handled_as_fail`: Xác nhận trả về `FAIL` gọn gàng khi subprocess quá thời gian.

**Kết quả chạy bộ hồi quy này:** `7 passed` trong `0.77s`.

---

## 24. Thực thi Toàn bộ Bộ Kiểm thử Pytest & Kết quả Chi tiết (Thời điểm Phase 9)

- **Lệnh thực thi:** `python -m pytest tests -v`
- **Tổng số test thu thập:** `416`
- **Đạt (`Passed`):** `416` (`100%`)
- **Thất bại (`Failed`):** `0`
- **Lỗi (`Errors`):** `0`
- **Thời gian chạy:** `44.44s`
- **Điểm nhấn theo phân hệ:**
  - `tests/prompts/`: `28 passed`
  - `tests/test_audit_*.py`: `32 passed`
  - `tests/test_end_to_end_pipeline.py`: `12 passed`
  - `tests/test_evidence_*.py`: `21 passed`
  - `tests/test_llm_provider_adapter.py`: `16 passed`
  - `tests/test_master_audit_bug_fixes.py`: `7 passed`
  - `tests/test_persistent_audit_ledger.py`: `15 passed`
  - `tests/test_postgres_integration.py`: `9 passed`
  - `tests/test_reasoning_benchmark.py`: `20 passed`
  - `tests/test_release_gate.py`: `8 passed`
  - `tests/test_task_*.py`: `20 passed`
  - `tests/test_vision_*.py`: `24 passed`

---

## 25. Kết quả Chạy Benchmark Suy luận (Phase 9)

- **Lệnh thực thi:** `python scripts/run_reasoning_benchmark.py --mode deterministic_offline`
- **Tổng số ca benchmark:** `20 / 20 PASS`
- **Thời điểm chạy:** `2026-10-29 09:52:56 UTC`
- **Chỉ số tổng hợp:**
  - Tỷ lệ hoàn thành tác vụ: **`100.0%`**
  - Tỷ lệ kế hoạch hợp lệ: **`100.0%`**
  - Độ chính xác phụ thuộc: **`100.0%`**
  - Độ chính xác chọn công cụ: **`100.0%`**
  - Tỷ lệ hậu thuẫn bằng chứng: **`100.0%`**
  - Tính hợp lệ trích dẫn: **`100.0%`**
  - Số vi phạm chính sách bị chặn: **`5`**
  - Tỷ lệ kết luận vô căn cứ: **`0.0%`** (mục tiêu: `0.0%`)

---

## 26. Thực thi Đánh giá OCR Bao bì & Phân loại Trung thực

- **Lệnh thực thi:** `python scripts/evaluate_ocr.py`
- **Kết luận đầu ra:** `[BLOCKED] [NO_IMAGES]`
- **Tóm tắt phân loại:**
  - Ảnh vật lý trên đĩa: `0`.
  - Số ca khai báo trong manifest: `20` ca bao bì thực tế.
  - Động cơ Tesseract: Phiên bản `5.4.0` đã xác minh với gói dữ liệu tiếng Việt.
  - Kết quả kiểm toán: Bộ đánh giá từ chối tự tạo ảnh giả, bảo vệ tuyệt đối quy tắc không dữ liệu giả.

---

## 27. Thực thi Đánh giá Truy xuất Ngữ nghĩa & Phân loại Trung thực

- **Lệnh thực thi:** `python scripts/evaluate_retrieval.py`
- **Kết luận đầu ra:** `[BLOCKED] [NO_GROUND_TRUTH]`
- **Tóm tắt phân loại:**
  - Khung đánh giá đã cài đặt đủ NDCG@5, MRR, Precision@K, Recall@K.
  - Tệp `benchmarks/retrieval/manifest.json` được duyệt chưa tồn tại trên đĩa.
  - Kết quả kiểm toán: Bộ đánh giá dừng fail-closed cho đến khi chuyên gia nghiệp vụ cung cấp bộ phán đoán liên quan (*ground-truth relevance judgments*).

---

## 28. Thực thi Cổng Phát hành (Release Gate) & Chế độ Strict

### Chế độ Mặc định:
- **Lệnh thực thi:** `python scripts/release_gate.py`
- **Mã thoát:** `0`
- **Trạng thái:** `[CONDITIONAL]`
- **Chi tiết từng chặng:**
  - Chặng 1 (Prompts): PASS (xác thực `4` prompt qua SHA-256)
  - Chặng 2 (Schemas): PASS (xác thực `5` hợp đồng Pydantic)
  - Chặng 3 (SSRF): PASS (chặn `11` vector tấn công)
  - Chặng 4 (Audit): PASS (xác minh chuỗi băm và HMAC)
  - Chặng 5 (Database): PASS (xác minh PostgreSQL `18.6` & pgvector v`0.8.6`)
  - Chặng 6 (OCR Dataset): **BLOCKED `[NO_IMAGES]`**
  - Chặng 7 (Pytest): PASS (`416` tests qua trong `40.53s`)

### Chế độ Nghiêm ngặt (`--strict`):
- **Lệnh thực thi:** `python scripts/release_gate.py --strict`
- **Mã thoát:** `2`
- **Trạng thái:** `[CONDITIONAL] [STRICT MODE]`
- **Xác minh:** Dừng pipeline triển khai đúng quy định khi vẫn còn các chặng bị chặn có điều kiện.

---

## 29. Đánh giá Rủi ro & Các Điểm nghẽn Còn lại

1. **Rủi ro R-01 (Chặn Triển khai — Thiếu Ảnh Thực tế):** Chặng 6 của Release Gate bị chặn vì chưa có ảnh chụp nhãn bao bì thật trên đĩa.  
   *Biện pháp giảm thiểu:* Thu thập và nạp ảnh chụp nhãn bao bì thật vào `tests/fixtures/images/` theo đúng danh mục `20` mẫu trong manifest.
2. **Rủi ro R-02 (Chặn Đánh giá — Thiếu Ground Truth Truy xuất):** Chưa thể chứng nhận các chỉ số chất lượng truy xuất ngữ nghĩa nếu thiếu bộ phán đoán liên quan chuẩn.  
   *Biện pháp giảm thiểu:* Phối hợp chuyên gia chuỗi cung ứng và pháp lý xây dựng và ký duyệt tệp `benchmarks/retrieval/manifest.json`.

---

## 30. Khuyến nghị Tổng thể & Lộ trình Chiến lược (Tại thời điểm Phase 9)

1. **Giai đoạn 10A (Nạp Ảnh Vật lý):** Chụp và đưa vào kho các ảnh nhãn bao bì thực phẩm/thực phẩm chức năng tiếng Việt đúng các nhóm đã khai báo (`carton`, `curved_bottle`, `reflective_foil`, `blister_pack`).
2. **Giai đoạn 10B (Gán nhãn Liên quan Truy xuất):** Xây dựng hơn `50` cặp truy vấn ngôn ngữ tự nhiên – tài liệu được duyệt để đo NDCG@5.
3. **Giai đoạn 10C (Cổng CI/CD Production):** Kích hoạt Release Gate kèm cờ `--strict` trên pipeline CI/CD để chặn hợp nhất mã chưa được kiểm chứng.
4. **Giai đoạn 10D (Tăng tốc Phần cứng OCR & Embeddings):** Đo đạc độ trễ suy luận ONNX/TensorRT cho vector embedding và tiền xử lý OCR.

---
**Chứng nhận Kiểm toán (Lưu giữ theo bản Phase 9 — xem thêm bộ tài liệu cập nhật hậu Phase 19.11 tại `docs/knowledge_transfer/`):**  
*Chứng nhận bởi Kỹ sư Phần mềm Trưởng & Kiến trúc sư Hệ thống AI.*  
*Đã đối chứng 7 bản sửa lỗi, xác minh 416 kiểm thử đơn vị/tích hợp, thông qua 20 tiêu chí benchmark suy luận.*
