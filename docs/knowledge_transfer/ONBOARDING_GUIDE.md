# HƯỚNG DẪN TIẾP CẬN DỰ ÁN (ONBOARDING) 7 NGÀY CHO KỸ SƯ MỚI

Hướng dẫn này được thiết kế để một kỹ sư hoàn toàn mới tiếp cận repository **Terra AI (`D:\Terra_ai`)** theo lộ trình có kiểm chứng từng ngày — đọc đúng tệp nguồn thật, chạy đúng lệnh đã xác thực, hiểu rõ tại sao hệ thống hoạt động như vậy và tự xử lý được lỗi thực tế vào cuối tuần đầu tiên.

---

## Ngày 1: Hiểu Mục tiêu Dự án, Ràng buộc Thiết kế & Kiến trúc Tổng thể

- **Cần đọc file nào:**
  1. [TERRA_AI_MASTER_OVERVIEW.md](file:///D:/Terra_ai/docs/knowledge_transfer/TERRA_AI_MASTER_OVERVIEW.md)
  2. [ARCHITECTURE_GUIDE.md](file:///D:/Terra_ai/docs/knowledge_transfer/ARCHITECTURE_GUIDE.md)
  3. [architecture/architecture_decision_records/ADR-001-policy-gate-supremacy.md](file:///D:/Terra_ai/architecture/architecture_decision_records/ADR-001-policy-gate-supremacy.md) & [ADR-002](file:///D:/Terra_ai/architecture/architecture_decision_records/ADR-002-cryptographic-audit-ledger.md)
- **Cần hiểu khái niệm nào:** Nguyên lý *Compound AI* vs chatbot; *PolicyGate Supremacy* (AI không tự phê duyệt đáp án); *Principled Abstention*; *Fail-Closed Synchronous Audit*; kiến trúc phân tầng 5 lớp một chiều.
- **Cần chạy lệnh nào:**
  ```powershell
  git status --short --branch
  git log --oneline -n 10
  ```
- **Kết quả mong đợi:** Branch `main`, `HEAD` tại `ba2e223` (chỉ có 4 commit lịch sử, cùng các thay đổi Phase 10–19.11 đang nằm trong working tree chưa commit).
- **Điều kiện xác nhận đã hiểu:** Vẽ/trình bày lại được bằng lời sự khác nhau giữa `/api/v1/verify` (`AdaptiveReasoningEngine`) và `/api/v1/reason` (`DeepSeekReasoningEngine`), và giải thích được tại sao API trả `HTTP 503` khi PostgreSQL audit hỏng.

---

## Ngày 2: Hiểu Cấu trúc Source Code & Dependency Graph

- **Cần đọc file nào:**
  1. [PROJECT_STRUCTURE.md](file:///D:/Terra_ai/docs/knowledge_transfer/PROJECT_STRUCTURE.md)
  2. [architecture/dependency_graph.md](file:///D:/Terra_ai/architecture/dependency_graph.md)
  3. [apps/staging_app.py](file:///D:/Terra_ai/apps/staging_app.py) (`SecurityMiddleware` & `lifespan`)
  4. [packages/config/settings.py](file:///D:/Terra_ai/packages/config/settings.py) & [packages/schemas/evidence.py](file:///D:/Terra_ai/packages/schemas/evidence.py)
- **Cần hiểu khái niệm nào:** Quy tắc phụ thuộc một chiều (`config`/`schemas` → substrates → `services` → `orchestrator`/`agents` → `apps`); chuẩn `ConfigDict(extra="forbid")`; cấu hình `.env.local` vs biến môi trường OS; cơ chế che bí mật `sanitize_error_message`.
- **Cần chạy lệnh nào:**
  ```powershell
  python -m compileall -q apps packages services scripts tests
  python -m pip check
  ```
- **Kết quả mong đợi:** Cả 2 lệnh thoát với mã `0`, `pip check` báo `"No broken requirements found."`.
- **Điều kiện xác nhận đã hiểu:** Chỉ định được ngay thư mục đặt một hàm mới (ví dụ logic tính liều độc học thuộc `services/exposure/`, validate SSRF thuộc `packages/security/`, schema đầu vào thuộc `packages/schemas/`) mà không vi phạm chiều import.

---

## Ngày 3: Hiểu Database PostgreSQL 18.6, pgvector & Data Flow

- **Cần đọc file nào:**
  1. [DATABASE_GUIDE.md](file:///D:/Terra_ai/docs/knowledge_transfer/DATABASE_GUIDE.md)
  2. [db/migrations/001_initial_schema.sql](file:///D:/Terra_ai/db/migrations/001_initial_schema.sql), [002](file:///D:/Terra_ai/db/migrations/002_hnsw_and_dedupe_indexes.sql), [003](file:///D:/Terra_ai/db/migrations/003_tenant_rls_policies.sql)
  3. [packages/db/migrator.py](file:///D:/Terra_ai/packages/db/migrator.py)
  4. [services/retrieval/repository_contract.py](file:///D:/Terra_ai/services/retrieval/repository_contract.py) & [packages/audit/storage_backend.py](file:///D:/Terra_ai/packages/audit/storage_backend.py)
- **Cần hiểu khái niệm nào:** Cấu trúc bảng `evidence_records` (`vector(1536)` + HNSW) & `audit_log_entries` (`BIGSERIAL`, `prev_hash`, `payload_sha256`); trigger `SQLSTATE P0001` chặn sửa/xóa bản ghi đã verify; khóa đồng thời `pg_advisory_xact_lock`; phân biệt hiện trạng `terra_ai_test` (đã populate) vs `terra_ai` (còn trống); lưu ý RLS không có `FORCE`.
- **Cần chạy lệnh nào (Read-Only):**
  ```powershell
  python scripts/migrate_audit_ledger.py --action status --database terra_ai_test
  python -m pytest tests/test_postgres_integration.py tests/test_database_excellence_phase18.py -v
  ```
- **Kết quả mong đợi:** `audit_log_entries` + trigger hiện diện hợp lệ; tất cả DB tests pass (`8 + 5` ca test) mà không làm hỏng dữ liệu.
- **Điều kiện xác nhận đã hiểu:** Giải thích được cách `SchemaMigrator` phát hiện sửa đổi trái phép file SQL migration (SHA-256 checksum drift) và tại sao không được sửa trực tiếp một bản ghi có `review_status='verified'`.

---

## Ngày 4: Hiểu AI / ML, Local Ollama, Multi-Agent & RAG

- **Cần đọc file nào:**
  1. [AI_ML_GUIDE.md](file:///D:/Terra_ai/docs/knowledge_transfer/AI_ML_GUIDE.md) & [RAG_TECHNICAL_GUIDE.md](file:///D:/Terra_ai/docs/knowledge_transfer/RAG_TECHNICAL_GUIDE.md)
  2. [packages/providers/ollama.py](file:///D:/Terra_ai/packages/providers/ollama.py) (`OllamaResourceManager`, `OllamaResponseParser`, `CentralModelManager`)
  3. [packages/orchestrator/reasoning_engine.py](file:///D:/Terra_ai/packages/orchestrator/reasoning_engine.py) (`DeepSeekReasoningEngine.solve`, `DeepSeekToolAdapter`)
  4. [services/retrieval/adaptive_selector.py](file:///D:/Terra_ai/services/retrieval/adaptive_selector.py) & [services/retrieval/hybrid_retrieval.py](file:///D:/Terra_ai/services/retrieval/hybrid_retrieval.py)
- **Cần hiểu khái niệm nào:** Tại sao chọn Ollama `deepseek-r1:8b` (`num_ctx=4096`, `max_concurrency=1`) thay vì `32768` hoặc vLLM trên P2000 4 GB; cách tách `<think>` và ép tiếng Việt/Anh (`LanguageController`); chiến lược chọn đường đi trong RAG (`EXACT_IDENTIFIER` vs `HYBRID_SEMANTIC` vs `PRINCIPLED_ABSTENTION`); hạn chế `MockEmbeddingProvider`.
- **Cần chạy lệnh nào:**
  ```powershell
  ollama --version
  ollama list
  python -m pytest tests/test_local_deepseek_unit.py tests/test_phase_19_11_unit.py tests/agents/ -v
  ```
- **Kết quả mong đợi:** `ollama list` hiển thị `deepseek-r1:8b`; toàn bộ unit tests DeepSeek, Phase 19.11 & Multi-Agent PASS (`0` gọi mạng ngoài).
- **Điều kiện xác nhận đã hiểu:** Trả lời được: *"Khi `MockEmbeddingProvider` được bật, tại sao `AdaptiveRetrievalSelector` vẫn đạt điểm cao hơn `static_hybrid` ở câu hỏi mã lô, và tại sao `vector_only` chỉ đạt `NDCG@10 = 0.0694`?"*

---

## Ngày 5: Hiểu Testing, Security & Benchmarking

- **Cần đọc file nào:**
  1. [TESTING_QA_GUIDE.md](file:///D:/Terra_ai/docs/knowledge_transfer/TESTING_QA_GUIDE.md)
  2. [PERFORMANCE_BENCHMARK_GUIDE.md](file:///D:/Terra_ai/docs/knowledge_transfer/PERFORMANCE_BENCHMARK_GUIDE.md)
  3. [SECURITY_RELIABILITY_GUIDE.md](file:///D:/Terra_ai/docs/knowledge_transfer/SECURITY_RELIABILITY_GUIDE.md)
  4. [scripts/release_gate.py](file:///D:/Terra_ai/scripts/release_gate.py)
- **Cần hiểu khái niệm nào:** Phân biệt benchmark in-memory/mock vs live PostgreSQL vs live Ollama; lý do pooling giúp `audit_persistence` giảm từ `71.36 ms` xuống `1.14 ms`; phân rã 9 nhóm test; cơ chế chống SSRF 11+ vectors, AES-256-GCM canonical AAD, và tại sao Stage 6 bị `BLOCKED [NO_IMAGES]`.
- **Cần chạy lệnh nào:**
  ```powershell
  python benchmarks/phase17_2_7/rag_benchmark_100.py
  python benchmarks/phase17_2_17/benchmark_database_pool_validated.py
  python -m pytest tests/security/ -v
  ```
- **Kết quả mong đợi:** RAG benchmark chạy xong trong vài giây; Pool benchmark báo `Connection leak delta: 0`; toàn bộ `tests/security/` PASS.
- **Điều kiện xác nhận đã hiểu:** Nhận diện ngay được một con số hiệu năng (~`2.5 ms` hay `~87 ms`) là **không bao gồm** suy luận Live DeepSeek (`~45–137s`).

---

## Ngày 6: Chạy thử toàn bộ Hệ thống & Release Gate tại Local

- **Cần đọc file nào:**
  1. [DEPLOYMENT_OPERATIONS_GUIDE.md](file:///D:/Terra_ai/docs/knowledge_transfer/DEPLOYMENT_OPERATIONS_GUIDE.md)
  2. [CURRENT_STATUS_AND_ROADMAP.md](file:///D:/Terra_ai/docs/knowledge_transfer/CURRENT_STATUS_AND_ROADMAP.md)
- **Cần hiểu khái niệm nào:** Cách khởi động server Starlette local, gọi API có header `X-API-Key` (dùng key dev test trong `_DEV_FALLBACK_KEYS` khi `TERRA_ENV=test`) và `X-Tenant-ID`, theo dõi `/health/ready` và `/health/llm`, và quy tắc chạy tuần tự tránh tranh chấp DB/VRAM.
- **Cần chạy lệnh nào (Tuần tự từng lệnh một):**
  ```powershell
  # Bước 1: Chạy toàn bộ bộ test Offline + DB + Security
  python -m pytest --ignore=tests/test_local_deepseek_integration.py --ignore=tests/test_phase_19_11_live_ollama.py

  # Bước 2: Chạy Release Gate
  python scripts/release_gate.py

  # Bước 3 (Tùy chọn nếu có ~18 phút trống GPU): Chạy 1 test live Ollama nhỏ
  python -m pytest tests/test_local_deepseek_integration.py -k test_live_ollama_health_and_model_availability -v
  ```
- **Kết quả mong đợi:**
  - Bước 1: `1,154 passed` (`0` lỗi).
  - Bước 2: Stages 1–5 & 7 `PASS`, Stage 6 `BLOCKED [NO_IMAGES]`, quyết định `[CONDITIONAL]`.
  - Bước 3: `1 passed` xác nhận Ollama reachable & có `deepseek-r1:8b`.
- **Điều kiện xác nhận đã hiểu:** Tự khởi động được `python apps/staging_app.py --port 8001` trong 1 terminal và kiểm tra thành công JSON trả về từ `/health/live`, `/health/ready` và `/health/llm` (`active_mode: LOCAL_OLLAMA`).

---

## Ngày 7: Tự Phân tích & Xử lý một Vấn đề Nhỏ (Mini Capstone Task)

- **Cần đọc file nào:**
  1. [DEVELOPMENT_HISTORY.md](file:///D:/Terra_ai/docs/knowledge_transfer/DEVELOPMENT_HISTORY.md)
  2. [tests/test_phase_19_11_live_ollama.py](file:///D:/Terra_ai/tests/test_phase_19_11_live_ollama.py) (`_live_provider_or_skip`)
  3. [services/verifier/policy_gate.py](file:///D:/Terra_ai/services/verifier/policy_gate.py)
- **Cần hiểu khái niệm nào:** Quy trình chuẩn sửa bug ở Terra AI: **Tái hiện bằng test → Truy vết lớp gây lỗi → Sửa tối thiểu không phá quy tắc Fail-Closed → Viết/chạy regression test xác nhận**.
- **Bài tập thực hành đề xuất (chọn 1 trong 3 vấn đề thật đã ghi nhận ở backlog):**
  - *Task A (An toàn CI):* Phân tích lý do tại sao `tests/test_phase_19_11_live_ollama.py:23` gọi `pytest.fail(...)` thay vì `pytest.skip(...)`, kiểm chứng tác động lên `.github/workflows/ci.yml` và phác thảo bản vá tối thiểu + unit test mock.
  - *Task B (Mở rộng Rule Verification):* Tìm trong `services/reasoning/matcher.py` hoặc `packages/agents/query_normalizer.py` cách chuẩn hóa 1 định dạng mã lô/chất mới, viết thêm test case âm tính & dương tính.
  - *Task C (Audit & Config Hygiene):* Tìm và giải trình danh sách chính xác các vị trí còn chuỗi fallback DB cũ trong `benchmarks/`, đối chiếu với `packages/config/settings.py`.
- **Lệnh kiểm chứng tự thực hiện sau bài tập:**
  ```powershell
  python -m compileall -q apps packages services scripts tests
  python -m pytest tests/test_phase_19_11_unit.py tests/test_packaging_and_runtime_boundaries.py -v
  ```
- **Điều kiện tốt nghiệp Onboarding Ngày 7:** Tự tìm đúng root cause chỉ thông qua đọc code + chạy pytest, không đoán mò schema hay bỏ qua cảnh báo từ `PolicyGateEngine`, và trình bày đầy đủ bằng chứng (đường dẫn file, tên hàm, output test) trước khi đề xuất bất kỳ thay đổi nào.
