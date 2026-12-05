# HIỆN TRẠNG HỆ THỐNG, RÀNG BUỘC THIẾT KẾ & LỘ TRÌNH PHÁT TRIỂN TERRA AI

Tài liệu này đưa ra bản đánh giá trung thực cấp phát hành đối với **Terra AI (`D:\Terra_ai`)** tại thời điểm hậu tái cấu trúc (`HEAD ba2e223058bf5be705ae2fc2acc6827aec9d32f5`), phân tách 5 cấp trạng thái **A / B / C / D / E** (không đánh đồng việc "có file source code" với "đã hoạt động ngoài thực tế").

---

## 1. Phân loại Tổng thể: `CATEGORY B — CONDITIONALLY VERIFIED`

- **Vì sao đạt Category B?** Toàn bộ lõi phần mềm, cơ chế bảo mật ứng dụng, schema PostgreSQL 18.6 + pgvector 0.8.6, suy luận cục bộ Ollama (`deepseek-r1:8b`), OCR runtime tiếng Việt và `1,165` ca test tự động (`1,154` offline/DB/security + `9` live P19.10 + `2` live P19.11) đều **đã thực thi và vượt qua** trên môi trường cục bộ với chi phí cloud `$0.00`.
- **Vì sao KHÔNG thể nhận Category A?** Vì còn thiếu dữ liệu ảnh thật (Stage 6 `BLOCKED [NO_IMAGES]`), thiếu ground-truth retrieval (`NO_GROUND_TRUTH`), embedding mặc định còn dùng `"mock"`, cơ sở dữ liệu chính `terra_ai` còn trống, chưa từng build/scan Docker/Trivy/Terraform thật trên runner Linux/Cloud, và phần cứng GPU 4 GB giới hạn tốc độ LLM ở mức `~1.2–1.58 tok/s`.

---

## 2. Ma trận Đánh giá 5 Cấp độ (A–E) cho Toàn bộ Hệ thống

| Thành phần | Trạng thái | Bằng chứng xác minh | Rủi ro hiện hữu | Công việc tiếp theo |
|---|---|---|---|---|
| **Core REST API & Middleware** (`apps/staging_app.py`) | **A. VERIFIED** *(Local)* | Đã chạy thực qua `TestClient` + live DeepSeek tests; kiểm tra HMAC key compare, `X-Tenant-ID`, cap 10MB, `/health/*`, `/api/v1/verify`, `/api/v1/reason` fail-closed HTTP 503. | Không có HTTP Rate Limiter tích hợp sẵn; `MetricsRegistry` chỉ nằm trong RAM từng worker (`--workers 2`). | Gắn Rate Limiter / Cloud Armor WAF; thêm Prometheus/OpenTelemetry exporter nếu chạy nhiều worker. |
| **PolicyGate, Dual Verification & Evidence Integrity** (`services/verifier/*`, `evidence_verifier.py`) | **A. VERIFIED** | Đã verify bằng hàng trăm test đối kháng, verifier matrix `F1=1.0`, `EVAL-01..12`, trigger `P0001` PostgreSQL, Release Gate Stages 1–4. | Độ phủ quy tắc phụ thuộc từ khóa/domain hiện có; sai số công thức mới hỗ trợ `dose`, `hq`, `expected/actual`, `QCVN`. | Mở rộng bộ kiểm toán đa ngành và cập nhật ngưỡng quy chuẩn môi trường/thực phẩm mới theo kỳ. |
| **PostgreSQL 18.6 Schema, HNSW & Audit Hash-Chain** (`db/migrations/001..003`, `storage_backend.py`) | **A. VERIFIED** *(trên `terra_ai_test`)* | Introspection thực tế DB `terra_ai_test` (`18.6`, `pgvector 0.8.6`, `3` migrations, `idx_evidence_vector_hnsw`, trigger `trg_*`), DR drill (`RTO=0.79s`, `RPO=0`). | **1. DB chính `terra_ai` hiện trống (`0` bảng).** 2. RLS chưa bật `FORCE ROW LEVEL SECURITY` (owner bỏ qua). 3. Khóa toàn cục audit `88812345` giới hạn ghi tuần tự ~500–850/s. | Chạy `SchemaMigrator` lên `terra_ai`; tạo user PostgreSQL non-owner + thêm `FORCE ROW LEVEL SECURITY` khi lên prod. |
| **Local LLM `deepseek-r1:8b` qua Ollama** (`packages/providers/ollama.py`, `reasoning_engine.py`) | **B. CONDITIONALLY VERIFIED** | `9/9` live tests P19.10 + `2/2` live tests P19.11 PASS trên Ollama `0.40.21` (`127.0.0.1:11434`, `num_ctx=4096`), cô lập `<think>`, VI/EN/CJK, tool `rag_retrieval`, cache hit. | **Điều kiện/Giới hạn:** Phần cứng Quadro P2000 4 GB chỉ chạy hybrid 57% CPU (`1.2–1.58 tok/s`, ~45–137s/request) và `max_concurrency=1`; chỉ mới test 11 live test (cỡ mẫu nhỏ). | Nâng cấp GPU `>= 8 GB` VRAM hoặc phục vụ bất đồng bộ SSE; chạy benchmark diện rộng bằng câu hỏi thực tế. |
| **Hybrid RAG & Multi-Agent System** (`services/retrieval/*`, `packages/agents/*`) | **B. CONDITIONALLY VERIFIED** | Logic `BM25Scorer`, `AdaptiveRetrievalSelector` (NDCG@10 `0.8633` trên 100 query synthetic), 4 domain agents & `CriticAgent` PASS pytest offline/DB. | **Điều kiện:** Dùng `MockEmbeddingProvider` mặc định (không có ngữ nghĩa thật); chưa có `benchmarks/retrieval/manifest.json` (`NO_GROUND_TRUTH`). | Tích hợp model embedding local (qua Ollama `/api/embeddings` hoặc mô hình hỗ trợ 1536d/hạ chiều đồng bộ DB); tạo `manifest.json` chuẩn. |
| **Vision & Vietnamese OCR** (`services/vision/extraction.py`, `ingestion.py`) | **B. CONDITIONALLY VERIFIED** *(Runtime OK / Dataset Blocked)* | Tesseract `5.4.0` + `vie.traineddata` xác minh hoạt động cục bộ; test bảo mật ảnh 64MP & bảo toàn `0/O`, `1/I` PASS. | Chưa kiểm chứng độ chính xác CER/WER trên ảnh bao bì chụp thật ngoài đời (`eval` chạy với mock/synthetic text). | Nạp đủ 20 ảnh chụp thật để mở khóa `release_gate.py` Stage 6 (hiện thuộc dòng Block bên dưới). |
| **KMS & Zero-Trust Crypto Engine** (`packages/security/*`) | **B. CONDITIONALLY VERIFIED** | AES-256-GCM AAD, IAM 6 vai trò, `FileBackedKMSProvider` PASS 100% `tests/security/*` (`phase13`–`14.3`). | `AWSKMSProvider` (`boto3`) và `VaultKMSProvider` (`hvac`) chỉ test hợp đồng/mock; `boto3`/`hvac` chưa nằm trong runtime lockfile. | Cài và kiểm chứng tích hợp live trên AWS KMS / HashiCorp Vault trong môi trường Staging thật. |
| **Static QA Tooling (`ruff`, `mypy`, `bandit`, `coverage`)** | **C. NOT VERIFIED** | Khai báo trong `pyproject.toml` và `.github/workflows/ci.yml`. | Chưa cài và chưa chạy trên máy local; riêng `ruff check` là bước **chặn (blocking)** trên GitHub CI, và `test_phase_19_11_live_ollama.py` gọi `pytest.fail` nếu thiếu Ollama! | Cài tool kiểm tra tĩnh chạy trước local; sửa `pytest.fail` → `pytest.skip` trong `test_phase_19_11_live_ollama.py` trước khi push CI. |
| **GitHub Actions CI, Cloud Build, Docker & Trivy** (`.github/workflows/ci.yml`, `cloudbuild.yaml`, `Dockerfile`) | **C. NOT VERIFIED** | Cấu hình YAML/Dockerfile hợp lệ về cú pháp qua review tĩnh; `requirements.lock` + `pip-audit` `0` CVE ở local. | Chưa chạy trên runner thật; `Dockerfile` không copy `db/`; `deploy/staging_service.yaml` còn tro `GEMINI_API_KEY` cũ; chưa scan Trivy. | Đồng bộ config Cloud cho mô hình Hybrid/Local vs Cloud; chạy pipeline thử trên nhánh CI/Cloud Build dưới quyền chủ dự án. |
| **GCP Staging Provisioning (`deploy/terraform/staging/`)** | **D. BLOCKED** | Code Terraform hoàn chỉnh (`main.tf`, `variables.tf`). | **Bị chặn bởi nguyên tắc `$0.00`**, thiếu binary `terraform`/`gcloud` tại local, `main.tf` ghi `POSTGRES_15` lệch PG18, cần VPC connector & secrets tạo ngoài. | Xin phê duyệt chủ dự án, cập nhật `POSTGRES_18`, chạy `terraform plan` trước khi mở rộng hạ tầng. |
| **Physical OCR Benchmark (`release_gate.py` Stage 6)** (`tests/fixtures/images/`) | **D. BLOCKED** `[NO_IMAGES]` | `manifest.json` đã khai báo 20 ca chú thích thật (`is_synthetic: false`). | `0/20` tệp ảnh vật lý hiện diện trong `tests/fixtures/images/`. | Chủ dự án thu thập & đặt 20 ảnh bao bì thật không chứa PII vào đúng đường dẫn manifest. |
| **Official Ground-Truth Retrieval Eval** (`scripts/evaluate_retrieval.py`) | **D. BLOCKED** `NO_GROUND_TRUTH` | `SemanticRetrievalEvaluator` trả rõ `is_blocked: True` trong `reports/retrieval_evaluation_results.json`. | Chưa có tệp `benchmarks/retrieval/manifest.json` gắn cặp query – tài liệu đã duyệt bởi chuyên gia. | Soạn `benchmarks/retrieval/manifest.json` dựa trên mẫu `benchmarks/retrieval/annotation_template.json`. |
| **Cloud Gemini Live Validation** (`GeminiRESTProvider`) | **D. BLOCKED** | Adapter code đã viết hoàn chỉnh từ Phase 9E–17. | `GEMINI_API_KEY` chưa cấu hình và bị vô hiệu hóa chủ đích bởi `TERRA_LOCAL_ONLY_LLM=True`. | Giữ nguyên trạng thái tắt theo nguyên tắc tự chủ AI cục bộ trừ khi chủ dự án bật chế độ Cloud Hybrid. |
| **Native Ollama Embedding (`1536d`), vLLM Runtime & Web UI / Rate Limit** | **E. NOT IMPLEMENTED** | Kiểm tra toàn bộ codebase & `pip show` (`vllm` không có trong code ngoại trừ alias `OpenAICompatible`; không có UI frontend; không có HTTP rate limiter; không có `docker-compose.yml`). | Tìm kiếm vector ngữ nghĩa hiện dựa vào `MockEmbeddingProvider` nếu chạy offline; người dùng cuối chỉ tương tác qua REST API. | 1. Xây `OllamaEmbeddingProvider` (hoặc chuẩn hóa vector local).<br/>2. Làm Web UI tối giản / Rate Limit khi mở dịch vụ. |

---

## 3. 10 Nguyên tắc Thiết kế & Ràng buộc Bất biến (Phần XII)

Mọi phát triển tiếp theo trên Terra AI **BẮT BUỘC** giữ nguyên 10 nguyên tắc kiến trúc sau:
1. **Không phụ thuộc bắt buộc vào Gemini API hay API AI trả phí.** (`TERRA_LOCAL_ONLY_LLM=True` mặc định).
2. **Ngân sách Cloud hiện tại là `$0.00`** — tuyệt đối không tự ý tạo tài nguyên GCP trả phí nếu không có lệnh phê duyệt rõ ràng của chủ sở hữu.
3. **Ưu tiên khả năng tự chủ (*sovereignty*) và khả năng mở rộng.**
4. **Ưu tiên kiến trúc Hybrid giữa Local và Cloud khi phù hợp** (AI lõi chạy local, mở rộng công cụ truy xuất công khai an toàn SSRF).
5. **Không hy sinh độ chính xác/an toàn để đánh đổi lấy tốc độ** (không bỏ `PolicyGate`, không bỏ synchronous audit fail-closed, không tự đoán khi `evidence=[]`).
6. **Không tuyên bố hiệu năng nếu chưa có benchmark tái tạo được** (luôn gắn kèm điều kiện máy, cỡ mẫu và nguồn file JSON/log).
7. **Không dùng dữ liệu giả để giả vờ chứng minh tính năng thật** (`Stage 6` giữ trung thực `[NO_IMAGES]` thay vì tự vẽ ảnh giả).
8. **Mọi thay đổi phải có kiểm thử và bằng chứng đối soát sau lần sửa cuối.**
9. **Bảo toàn các chức năng đang hoạt động** (không phá `1,165` ca test hiện tại, bảo tồn trigger DB & `PolicyGate`).
10. **Không tự ý thay đổi kiến trúc lớn (VD: phá cấu trúc 5 tầng, bỏ `PolicyGateEngine`, sửa trigger append-only) khi chưa phân tích tác động.**

---

## 4. Lộ trình Đề xuất cho các Phase Tiếp theo

1. **Giai đoạn ngắn hạn (Dọn vệ sinh kỹ thuật & Khớp Git/CI — Chi phí `$0.00`):**
   - Sửa `tests/test_phase_19_11_live_ollama.py` (`pytest.fail` → `pytest.skip` khi thiếu Ollama) để CI GitHub không fail oan.
   - Gỡ các chuỗi fallback DB credential trong `benchmarks/phase17_2_17/*`, `phase17_2_18/*` và làm sạch log cũ chứa DSN trước khi commit theo manifest Phase 19.9.
   - Cập nhật `README.md`, `deploy/staging_service.yaml`, `deploy/terraform/staging/main.tf` (`POSTGRES_18`, đồng bộ kiến trúc Local/Hybrid).
   - Chạy `SchemaMigrator` lên DB `terra_ai` để sẵn sàng sử dụng ngoài test.
2. **Giai đoạn trung hạn (Mở khóa AI Ngữ nghĩa & Dữ liệu Thật — Chi phí `$0.00`):**
   - Tích hợp mô hình Embedding cục bộ qua Ollama (`/api/embeddings`, VD `bge-m3` hoặc chuẩn hóa chiều vector phù hợp DB `evidence_records`) thay thế `MockEmbeddingProvider`.
   - Nạp 20 ảnh bao bì thực tế vào `tests/fixtures/images/` → Mở khóa Release Gate Stage 6 từ `BLOCKED` thành `PASS`.
   - Hoàn thiện `benchmarks/retrieval/manifest.json` → Chạy `evaluate_retrieval.py` đo Precision/Recall/MRR thực sự.
3. **Giai đoạn dài hạn (Nâng cấp Phần cứng / Staging Cloud có kiểm soát):**
   - Triển khai trên GPU `>= 8 GB` VRAM để thoát cảnh offload CPU `1.5 tok/s`, hoặc xây HTTP Rate Limiter + Worker Prometheus + Web Dashboard cho thanh tra viên.
