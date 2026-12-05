# TERRA AI (TERRA TRACE) — TỔNG QUAN TOÀN DIỆN DỰ ÁN

> **Mục đích tài liệu:** Tài liệu bàn giao tri thức cấp kiến trúc trưởng (*Technical Knowledge Transfer*) giúp bất kỳ kỹ sư, nhà nghiên cứu hoặc AI nào đọc từ đầu đều hiểu trọn vẹn bản chất, kiến trúc, mã nguồn thực tế, giới hạn phần cứng/hạ tầng và trạng thái trung thực của **Terra AI / Terra Trace** tại thời điểm sau tái cấu trúc thư mục (`D:\Terra_ai`).
>
> **Nguyên tắc kiểm chứng:** Toàn bộ thông số, tên class, đường dẫn file, bảng DB và kết quả kiểm thử trong bộ tài liệu đều được đối chiếu trực tiếp từ source code, migration SQL, CSDL thực tế trên cổng `2402`, runtime Ollama cục bộ và báo cáo kiểm chứng đã chạy trong repository. Mọi mâu thuẫn giữa tài liệu cũ (như `README.md`, báo cáo Phase 18) với source code hiện tại (Phase 19.10–19.11 & Post-Restructure) đều được chỉ rõ.

---

## Phần 1. Giải thích đơn giản (Cho người mới hoàn toàn)

### 1. Terra AI là dự án gì?
**Terra AI** (tên gói trong `pyproject.toml`: `terra-trace`, phiên bản `0.2.0`) là một **hệ thống AI đa tác nhân có khả năng kiểm chứng bằng chứng (Compound Evidence-Verified AI Platform)** tập trung vào bốn lĩnh vực gắn trực tiếp đến sức khỏe và an toàn cộng đồng:
1. **Sản phẩm tiêu dùng & bao bì (`PRODUCT`)**: Truy xuất nguồn gốc theo số lô (`lot`), mã vạch (`barcode`/GTIN/EAN), phát hiện thông báo thu hồi (*product recall*), đọc nhãn bao bì (OCR tiếng Việt/Anh).
2. **Chất hóa học & độc chất (`SUBSTANCE`)**: Đối chiếu mã CAS / phụ gia (INS/E-number), tính toán liều phơi nhiễm (*Ingestion / Inhalation / Dermal Dose*) và chỉ số nguy cơ *Hazard Quotient (HQ)* so với ngưỡng *RfD*.
3. **Môi trường & quan trắc (`ENVIRONMENT`)**: Kiểm tra vượt ngưỡng ô nhiễm không khí/nước/đất (như PM2.5 theo `QCVN 05:2023`, nguồn nước, trạm quan trắc) kèm phân tích tương quan không gian–thời gian (*Haversine distance* & độ tươi dữ liệu *TTL*).
4. **Sức khỏe lâm sàng tổng hợp (`HEALTH`)**: Lớp bảo vệ dữ liệu y tế nhạy cảm (`RESTRICTED_HEALTH_PII` — ẩn mã BHYT, hồ sơ bệnh án `MRN`/`BA`/`BN`, CCCD), ép buộc disclaimer y khoa và chặn tuyệt đối các tuyên bố "an toàn 100%" hay khẳng định nhân quả duy nhất.

### 2. Terra AI được xây dựng để giải quyết vấn đề nào?
Khi dùng một chatbot AI thông thường (như hỏi thẳng LLM) cho bài toán an toàn thực phẩm, thuốc hay ô nhiễm môi trường, AI dễ mắc 4 lỗi nguy hiểm:
- **Bịa đặt bằng chứng (*Hallucination*)**: Tự nghĩ ra số lô, mã quyết định thu hồi hoặc khẳng định "không tìm thấy thu hồi nghĩa là an toàn".
- **Nhầm lẫn mã định danh (*Identifier Drift*)**: Nhìn chữ `LOT-01` thành `LOT-O1` trong OCR hoặc gán cảnh báo thu hồi của lô A sang lô B.
- **Suy diễn ngôn ngữ & rò rỉ suy nghĩ (*CoT & CJK Leakage*)**: DeepSeek-R1 hay sinh thẻ `<think>...</think>` hoặc lẫn chữ Trung Quốc khi trả lời tiếng Việt.
- **Lỗ hổng bảo mật & thiếu dấu vết kiểm toán (*Audit Trail Gap*)**: Không chứng minh được tại sao hệ thống đưa ra kết luận, dữ liệu đầu vào có bị sửa sau khi công bố hay không, hoặc làm rò rỉ dữ liệu bệnh nhân giữa các *tenant* khác nhau.

Terra AI giải quyết điều đó bằng nguyên lý cốt lõi: **AI chỉ là bộ máy lập luận và tổng hợp ngôn ngữ bị kìm tỏa; quyền quyết định một câu trả lời có được phép xuất bản hay không thuộc về mã Python xác định (`PolicyGateEngine` & `IndependentVerifier`) và các trigger khóa cứng trong PostgreSQL (`fail-closed`).**

### 3. Đối tượng sử dụng dự án
- **Cán bộ kiểm tra chất lượng / Thanh tra / Chuyên viên QA & Truy xuất nguồn gốc**: Cần tra cứu nhanh tình trạng thu hồi lô hàng, đối chiếu ảnh chụp bao bì với cơ sở dữ liệu công bố hợp quy/thu hồi chính thức.
- **Kỹ sư môi trường & Đánh giá rủi ro phơi nhiễm**: Cần truy vấn chéo giữa trạm quan trắc môi trường — chất độc hại — sản phẩm nông nghiệp/thực phẩm (`CrossDomainReasoningEngine` & `ExposureAssessmentEngine`).
- **Tổ chức vận hành yêu cầu tuân thủ dấu vết dữ liệu (FDA 21 CFR Part 11 / EU GMP Annex 11)**: Cần nhật ký kiểm toán băm chuỗi SHA-256 (*append-only*) và khóa bằng chứng đã xác minh (*immutable verified evidence*).
- **Chủ dự án & Đội ngũ kỹ sư AI/Backend nội bộ**: Cần một nền tảng tự chủ chạy được hoàn toàn local (không phụ thuộc API AI trả phí, ngân sách cloud `$0.00`).

### 4. Những chức năng cốt lõi của hệ thống
1. **Hai luồng API HTTP chính trên Starlette ASGI ([apps/staging_app.py](file:///D:/Terra_ai/apps/staging_app.py)):**
   - `POST /api/v1/verify`: Luồng kiểm chứng truy xuất lô hàng qua `AdaptiveReasoningEngine` (Normalization → Retrieval → Critic → PolicyGate → Audit Ledger).
   - `POST /api/v1/reason`: Luồng lập luận có cấu trúc Phase 19.11 qua `DeepSeekReasoningEngine` (DAG Decomposition → Permissioned Tool Selector → Bounded Execution & Recovery → Evidence Verification → Language/Quality Control → Audit Ledger).
   - Các probe vận hành: `GET /health/live`, `GET /health/ready`, `GET /health/llm`, `GET /metrics`.
2. **Hệ sinh thái lập luận cục bộ DeepSeek-R1 8B qua Ollama ([packages/providers/ollama.py](file:///D:/Terra_ai/packages/providers/ollama.py)):**
   - Giao tiếp trực tiếp `/api/chat` (`httpx`), kiểm soát `num_ctx=4096` và hàng đợi đơn luồng (`max_concurrency=1`) phù hợp laptop GPU 4 GB VRAM + 32 GB RAM.
   - Tách riêng phần suy luận `<think>`/`message.thinking` khỏi câu trả lời cuối, ép buộc ngôn ngữ Việt/Anh qua `LanguageController`.
3. **Truy xuất tri thức Hybrid RAG & Bộ nhớ cách ly ([services/retrieval/](file:///D:/Terra_ai/services/retrieval/), [packages/memory/grounded_memory.py](file:///D:/Terra_ai/packages/memory/grounded_memory.py)):**
   - Kết hợp tìm chính xác theo B-Tree (`lot_or_barcode`, `entity_id`), tìm từ khóa `BM25Scorer`, tìm vector `pgvector` 1536 chiều (HNSW cosine `<=>`) và hòa trộn *Reciprocal Rank Fusion (RRF)*.
   - Cô lập 3 vùng bộ nhớ: `WORKING` → `QUARANTINE` → `VERIFIED_LONG_TERM` (chỉ thăng hạng khi có `ReviewStatus.VERIFIED/PUBLISHED` và evidence backing).
4. **Hệ thống đa tác nhân ([packages/agents/](file:///D:/Terra_ai/packages/agents/)) & Hợp chất Orchestrator ([packages/orchestrator/](file:///D:/Terra_ai/packages/orchestrator/)):**
   - `SupervisorAgent` điều phối 4 domain agent (`product`, `environmental`, `substance`, `synthetic_clinical`), hỗ trợ DAG đa luồng (`TaskExecutionEngine`), phân loại lỗi (`FailureClassifier`), lập lại kế hoạch thích ứng (`AdaptiveReplanner`).
5. **Kiểm định bảo mật nhiều lớp & Kiểm toán bất biến ([packages/security/](file:///D:/Terra_ai/packages/security/), [packages/audit/](file:///D:/Terra_ai/packages/audit/)):**
   - Mã hóa trường dữ liệu AES-256-GCM với Canonical AAD, KMS (`FileBacked` / `AWS KMS` / `Vault` / interface HSM), RBAC 6 vai trò tách biệt (*Zero Trust IAM*), chống SSRF 11+ vector, chặn prompt injection & dữ liệu OCR độc hại.
   - Nhật ký kiểm toán băm chuỗi SHA-256 và neo kiểm chứng ngoài HMAC (`ExternalAnchorManager`).
6. **Xử lý hình ảnh & OCR bao bì ([services/vision/](file:///D:/Terra_ai/services/vision/)):**
   - Chặn decompression bomb (>64 MP), kiểm tra magic bytes, phát hiện PII trên metadata ảnh trước khi OCR, tích hợp Tesseract (`eng`, `vie`, `osd`) kèm bảo toàn ký tự nhập nhằng (`0/O`, `1/I/l`, `5/S`, `8/B`).

---

## Phần 2. Khác biệt cốt lõi so với hệ thống AI thông thường

| Tiêu chí | Hệ thống LLM / RAG thông thường | Kiến trúc thực tế của Terra AI |
|---|---|---|
| **Quyền quyết định đầu ra** | LLM tự viết câu trả lời rồi trả thẳng cho người dùng | **`PolicyGateEngine` Supremacy ([policy_gate.py](file:///D:/Terra_ai/services/verifier/policy_gate.py))**: mọi claim phải trỏ tới `evidence_id` tồn tại, đúng `lot/barcode`, còn hiệu lực `TTL`, không có `ReviewStatus` bị từ chối. |
| **Khi thiếu dữ liệu** | Dễ suy đoán hoặc trả lời "lô hàng có vẻ bình thường" | **Principled Abstention (`INSUFFICIENT_INFORMATION`)**: từ chối xuất bản (`can_publish=False`) khi không có bằng chứng; nghiêm cấm đồng nhất "không có tin thu hồi" = "an toàn". |
| **Xử lý suy nghĩ LLM** | Trả nguyên chuỗi model hoặc leak `<think>` | Tách riêng `message.thinking`/`<think>` ở tầng `OllamaResponseParser` + `SafeLLMParser`; chỉ lưu dấu vết vào `WORKING` memory, không xuất cho người dùng. |
| **Chữ ký & Bất biến CSDL** | Cập nhật/xóa dòng bình thường trong DB | Trigger PL/pgSQL chặn `UPDATE`/`DELETE` trên `audit_log_entries` và bảo vệ bản ghi `verified`/`published` trên `evidence_records` ở cấp PostgreSQL (`SQLSTATE P0001`). |
| **Chi phí & Tự chủ AI** | Gọi API OpenAI/Gemini cho mọi bước | Mặc định **Local-first Ollama (`deepseek-r1:8b`)**, `$0.00` chi phí cloud, khóa chặt URL loopback (`127.0.0.1`), chặn model đuôi `:cloud` khi `TERRA_LOCAL_ONLY_LLM=True`. |
| **Dấu vết kiểm toán** | Log text rời rạc có thể mất khi sự cố | **Fail-closed synchronous audit**: nếu ghi PostgreSQL audit thất bại, `/api/v1/verify` và `/api/v1/reason` trả ngay `HTTP 503` thay vì lặng lẽ bỏ qua. |

---

## Phần 3. Mục tiêu dài hạn, Vấn đề thực tế & Mức độ hoàn thiện hiện tại

### 1. Mục tiêu dài hạn & Định hướng phát triển
- **Tự chủ hoàn toàn AI nội địa & Hybrid thông minh**: Đạt khả năng tự vận hành suy luận cục bộ ổn định trên phần cứng giới hạn, đồng thời mở rộng kiến trúc *Hybrid* (local reasoning + tìm kiếm thông tin công khai có kiểm soát SSRF, hoặc kết nối Cloud Run/Cloud SQL khi chủ sở hữu phê duyệt ngân sách).
- **Hoàn thiện dữ liệu thực tế cho OCR & RAG**: Bổ sung kho ảnh chụp bao bì thực tế (`20+` ảnh thật trong `tests/fixtures/images/`) và tập ground truth retrieval (`benchmarks/retrieval/manifest.json`) để đo đạc ngoài phạm vi dữ liệu tổng hợp.
- **Tích hợp Embedding cục bộ thực thụ**: Nâng cấp tầng embedding (hiện `get_embedding_provider()` vẫn mặc định `"mock"` hoặc trỏ adapter OpenAI/Gemini, chưa có adapter `/api/embeddings` gốc của Ollama).

### 2. Các vấn đề thực tế mà hệ thống hướng tới và những thách thức còn tồn tại
- **Tốc độ phần cứng cục bộ**: Trên máy hiện tại (`Intel i7-9850H`, `32 GB RAM`, `Quadro P2000 4 GB VRAM`), mô hình `deepseek-r1:8b` (`5.2 GB` file GGUF, `6.0 GB` RAM/VRAM ở `num_ctx=4096`) phải chạy *offload lai 57% CPU / 43% GPU*, đạt tốc độ đo thực tế **`1.20–1.58 tokens/sec`**. Điều này đủ chạy kiểm chứng và tác vụ bất đồng bộ nhưng **chưa đáp ứng độ trễ tương tác thời gian thực dưới 2 giây** cho người dùng cuối nếu bật LLM.
- **Khoảng cách Local DB vs Production DB**: Cơ sở dữ liệu `terra_ai_test` trên cổng `2402` đã có schema đầy đủ + dữ liệu mẫu (`14` dòng `evidence_records`), nhưng database `terra_ai` chính thức trên cùng PostgreSQL 18.6 **hiện vẫn trống (`0` bảng)**.
- **Chặn hạ tầng Cloud & Dữ liệu thật**: Chưa chạy kiểm chứng thực tế trên GitHub Actions, Docker, Trivy, Terraform hay Cloud SQL (`$0.00` budget); `scripts/release_gate.py` Stage 6 vẫn dừng ở trạng thái **`BLOCKED [NO_IMAGES]`**.

### 3. Mức độ hoàn thiện trung thực tại thời điểm kiểm toán
Theo kết quả kiểm toán hậu tái cấu trúc trên nhánh `main` (`HEAD ba2e223058bf5be705ae2fc2acc6827aec9d32f5`):
- **Phân loại tổng thể:** **`CATEGORY B — CONDITIONALLY VERIFIED`** (Phần mềm cốt lõi, bảo mật, schema DB & hồi quy kiểm thử đạt chuẩn cao ở local **`1,165 / 1,165` pytest pass**; hạ tầng cloud, container build, physical OCR dataset và embedding semantic thực tế vẫn còn điều kiện/bị chặn).

---

## Phần 4. Bản đồ điều hướng bộ tài liệu bàn giao (`docs/knowledge_transfer/`)

| STT | Tài liệu | Nội dung chính |
|---|---|---|
| 01 | [TERRA_AI_MASTER_OVERVIEW.md](file:///D:/Terra_ai/docs/knowledge_transfer/TERRA_AI_MASTER_OVERVIEW.md) | Tổng quan dự án, bài toán, điểm khác biệt, hiện trạng & chỉ mục toàn bộ 14 tài liệu. |
| 02 | [ARCHITECTURE_GUIDE.md](file:///D:/Terra_ai/docs/knowledge_transfer/ARCHITECTURE_GUIDE.md) | Phân tích 10 khía cạnh kiến trúc + **7 sơ đồ Mermaid bắt buộc** kèm giải thích chi tiết. |
| 03 | [PROJECT_STRUCTURE.md](file:///D:/Terra_ai/docs/knowledge_transfer/PROJECT_STRUCTURE.md) | Kiểm kê toàn bộ repository theo 15 nhóm chức năng, dependency và trạng thái từng module. |
| 04 | [AI_ML_GUIDE.md](file:///D:/Terra_ai/docs/knowledge_transfer/AI_ML_GUIDE.md) | Toàn bộ kiến trúc AI/ML, đối chiếu thực tế Ollama vs vLLM, routing, fallback, CoT & eval. |
| 05 | [RAG_TECHNICAL_GUIDE.md](file:///D:/Terra_ai/docs/knowledge_transfer/RAG_TECHNICAL_GUIDE.md) | Chi tiết pipeline OCR/Ingestion, Embedding, BM25 + HNSW Vector, RRF, Adaptive RAG & Citation. |
| 06 | [DATABASE_GUIDE.md](file:///D:/Terra_ai/docs/knowledge_transfer/DATABASE_GUIDE.md) | PostgreSQL 18.6 & pgvector 0.8.6, schema thực tế `terra_ai_test` vs `terra_ai`, ERD Mermaid, RLS, DR. |
| 07 | [PERFORMANCE_BENCHMARK_GUIDE.md](file:///D:/Terra_ai/docs/knowledge_transfer/PERFORMANCE_BENCHMARK_GUIDE.md) | Giải phẫu 4+ công cụ benchmark cốt lõi, phân biệt kết quả thực vs mô phỏng/in-memory & bottleneck. |
| 08 | [TESTING_QA_GUIDE.md](file:///D:/Terra_ai/docs/knowledge_transfer/TESTING_QA_GUIDE.md) | Phân loại 9 nhóm test (`1,165` pass hậu tái cấu trúc), baseline Phase 18 (`1,126`), local vs cloud. |
| 09 | [SECURITY_RELIABILITY_GUIDE.md](file:///D:/Terra_ai/docs/knowledge_transfer/SECURITY_RELIABILITY_GUIDE.md) | Auth API, IAM 6 vai trò, AES-256-GCM/KMS, SSRF, PII scrubber, hash-chain audit & failure recovery. |
| 10 | [DEPLOYMENT_OPERATIONS_GUIDE.md](file:///D:/Terra_ai/docs/knowledge_transfer/DEPLOYMENT_OPERATIONS_GUIDE.md) | Hướng dẫn cài đặt, biến môi trường, vận hành local, Dockerfile, CI, Terraform & sai lệch cần sửa. |
| 11 | [DEVELOPMENT_HISTORY.md](file:///D:/Terra_ai/docs/knowledge_transfer/DEVELOPMENT_HISTORY.md) | Bảng lịch sử phát triển từ Baseline (`363e99b`) → Phase 19.11 & Post-Restructure. |
| 12 | [CURRENT_STATUS_AND_ROADMAP.md](file:///D:/Terra_ai/docs/knowledge_transfer/CURRENT_STATUS_AND_ROADMAP.md) | Ma trận trạng thái 5 cấp (A–E), 10 nguyên tắc thiết kế & phạm vi kiểm toán minh bạch. |
| 13 | [GLOSSARY.md](file:///D:/Terra_ai/docs/knowledge_transfer/GLOSSARY.md) | Từ điển thuật ngữ kỹ thuật & domain gắn trực tiếp với từng module trong code. |
| 14 | [ONBOARDING_GUIDE.md](file:///D:/Terra_ai/docs/knowledge_transfer/ONBOARDING_GUIDE.md) | Lộ trình 7 ngày cho kỹ sư mới kèm file đọc, lệnh kiểm chứng đã xác thực & tiêu chí đạt. |
