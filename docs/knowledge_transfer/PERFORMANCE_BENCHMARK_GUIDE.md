# HƯỚNG DẪN ĐO LƯỜNG HIỆU NĂNG & PHÁP Y CHỈ SỐ BENCHMARK TERRA AI

Tài liệu này tổng hợp và kiểm toán toàn bộ hệ thống công cụ đo lường hiệu năng, profiling và benchmark RAG/LLM trong repository **Terra AI**, tách bạch rạch ròi giữa **số đo trên PostgreSQL / Phần cứng thực** với **số đo tổng hợp / giả lập / đơn luồng** — tuân thủ nghiêm nguyên tắc *"không coi một benchmark cục bộ thành công là bằng chứng cho khả năng chịu tải production toàn hệ thống"*.

---

## 1. Bức tranh Tổng quan các Công cụ Benchmark tìm thấy trong Repository

Qua khảo sát toàn bộ `benchmarks/` (75 file) và `scripts/` (19 file), các công cụ đo đạc trọng yếu được chia làm **3 nhóm**:
1. **Nhóm Database, Pooling & Concurrency (`benchmarks/phase17_2_17/*`, `phase17_2_18/*`, `phase18`):** Đo thật trên PostgreSQL 18.6 (`127.0.0.1:2402`, `pgvector 0.8.6`).
2. **Nhóm RAG & Reasoning Quality (`benchmarks/phase17_2_5..7/*`, `benchmarks/reasoning/*`, `benchmarks/phase19_11/*`):** Chạy chủ yếu trên dữ liệu tổng hợp trong RAM (`InMemoryEvidenceRepository`) và `MockEmbeddingProvider` / `_EvalMockLLM` để kiểm tra logic định tuyến và tính xác định.
3. **Nhóm Local AI Hardware Telemetry (`tests/test_local_deepseek_integration.py`, `reports/phase-19.10/evidence/03_*`, `reports/phase-19.11/evidence/07_*`):** Đo trực tiếp trên `deepseek-r1:8b` qua Ollama (`i7-9850H`, `32 GB RAM`, `Quadro P2000 4 GB VRAM`).

---

## 2. Giải phẫu chi tiết từng Benchmark cốt lõi

### 2.1. `benchmark_database_pool_validated.py` ([file](file:///D:/Terra_ai/benchmarks/phase17_2_17/benchmark_database_pool_validated.py))
- **Lý do ra đời:** Được viết ở Phase 17.2.17.1 sau khi phát hiện script cũ `benchmark_database_pool.py` chỉ chạy lệnh giả `SELECT 1;` và báo cáo nhầm số lượng (`100` thay vì `1,000` queries) và không kiểm tra rò rỉ kết nối.
- **Mục tiêu:** Đo thông lượng truy vấn thật có tham số lên bảng `evidence_records`, kiểm tra hành vi tràn pool (`PoolTimeout`), và kiểm chứng đóng kết nối không rò rỉ qua `pg_stat_activity`.
- **Phương pháp đo & Input:**
  - `16` client threads chạy đồng thời (`ThreadPoolExecutor(max_workers=16)`), `200` truy vấn `repo.find_by_lot_or_barcode("LOT-E2E-1", tenant_id="tenant_e2e")` cho mỗi cỡ pool (`pool_max_size = 4, 8, 16`).
  - Thử nghiệm ép bão hòa: `pool_max_size=2`, `pool_timeout=0.05s`, `8` luồng cùng gọi `SELECT pg_sleep(0.1);`.
- **Output & Kết quả thực tế ghi nhận ([database_benchmark_validation.md](file:///D:/Terra_ai/reports/phase17_2_17_1/database_benchmark_validation.md)):**
  - Baseline `pg_stat_activity`: `0` kết nối → Trong lúc chạy: `3–5` kết nối → Sau khi `repo.close()`: **`0` kết nối (Connection Leak Delta = `0`)**.
  - `pool=4`: `200/200` thành công, **P50 = `8.15 ms`**, **P95 = `176.06 ms`**, **`724.98 ops/s`**.
  - `pool=8`: `200/200` thành công, **P50 = `9.20 ms`**, **P95 = `115.06 ms`**, **`845.81 ops/s`**.
  - `pool=16`: `200/200` thành công, **P50 = `9.70 ms`**, **P95 = `116.03 ms`**, **`821.14 ops/s`**.
  - Saturation test: `0/8` thành công, `8/8` ném đúng `psycopg_pool.PoolTimeout` (tránh deadlock treo thread).
- **Giới hạn phép đo:** Đo trên mạng loopback `127.0.0.1` với bảng `evidence_records` ít dữ liệu (`~14` dòng); trên mạng VPC tới Cloud SQL độ trễ RTT mỗi query sẽ cao hơn.

### 2.2. `profile_latency_breakdown.py` ([file](file:///D:/Terra_ai/benchmarks/phase17_2_17/profile_latency_breakdown.py))
- **Mục tiêu:** Mổ xẻ thời gian từng khâu bên trong `AdaptiveReasoningEngine` và `PrivacyAuditLogger` để tìm điểm nghẽn thật sự.
- **Phương pháp đo:** Chạy `3` warmups + `30` trials tuần tự trên `PostgresEvidenceRepository` (pooled `4..16`) + `PostgresAuditBackend` (lúc đo bản này là **chế độ trước khi pool audit — unpooled TCP mới mỗi lần ghi**). Kết quả xuất [profiling_evidence.json](file:///D:/Terra_ai/reports/phase17_2_17_1/profiling_evidence.json).
- **Kết quả thực tế (`profiling_evidence.json`):**
  - `normalization_ms`: Mean `0.18 ms`, P95 `0.32 ms`
  - `evidence_retrieval_ms` (B-Tree): Mean `1.04 ms`, P95 `1.63 ms`
  - `vector_search_ms` (pgvector HNSW `dummy_vec`): Mean `3.79 ms`, P95 `7.56 ms`
  - `policy_gate_ms`: Mean `0.08 ms`, P95 `0.12 ms`
  - `reasoning_engine_total_ms` (không audit, offline): Mean `1.77 ms`, P95 `5.06 ms`
  - **`database_audit_write_ms` (unpooled lúc đó): Mean `88.55 ms`, Median `72.78 ms`, P95 `215.93 ms`!**
  - **Phát hiện mang tính quyết định:** Bước bắt tay TCP + PostgreSQL auth lặp đi lặp lại ở `PostgresAuditBackend` unpooled chiếm **~98% tổng độ trễ** của 1 request không LLM (`90.32 ms` tổng vs `1.77 ms` xử lý)!
- **Giới hạn:** Không bật LLM cloud hay Ollama trong hàm profile; vector query chạy với `dummy_vec = [0.01]*1536` trên bảng nhỏ.

### 2.3. `benchmark_latency_reconciliation.py` ([file](file:///D:/Terra_ai/benchmarks/phase17_2_18/benchmark_latency_reconciliation.py))
- **Mục tiêu:** Đối soát độc lập hiệu quả sau khi gắn `psycopg_pool` cho `PostgresAuditBackend` (sửa bottleneck tìm ra ở mục 2.2) với cỡ mẫu lớn hơn (`10` warmups + `100` lượt đo).
- **Kết quả thực tế ([latency_reconciliation_evidence.json](file:///D:/Terra_ai/reports/phase17_2_18/latency_reconciliation_evidence.json)):**
  - `audit_persistence_unpooled_before` (20 mẫu): **Mean `82.436 ms`, P50 `71.359 ms`, P95 `175.478 ms`**.
  - `audit_persistence_pooled_after` (100 mẫu): **Mean `1.214 ms`, P50 `1.138 ms`, P95 `1.808 ms`** — **nhanh hơn ~62.7 lần ở P50!**
  - `semantic_vector_search_hnsw` (100 mẫu): Mean `2.91 ms`, P50 `2.82 ms`, P95 `3.83 ms`.
  - `exact_evidence_retrieval_btree` (100 mẫu): Mean `0.741 ms`, P50 `0.667 ms`, P95 `1.431 ms`.
  - `full_request_with_pooled_audit` (không gọi LLM): Mean `2.559 ms`, P50 `2.478 ms`, P95 `3.946 ms`.
- **Giới hạn:** Ghi rõ trong JSON `"concurrency": "single-worker serialized profile"`, không có độ trễ suy luận LLM thực và không đo đa kết nối tranh chấp `pg_advisory_xact_lock`.

### 2.4. `rag_benchmark_100.py` ([file](file:///D:/Terra_ai/benchmarks/phase17_2_7/rag_benchmark_100.py))
- **Mục tiêu:** So sánh 4 chiến lược RAG: `vector_only`, `bm25_only`, `static_hybrid` và `adaptive_selector`.
- **Input & Lưu ý sai lệch trong code:** Docstring khai báo *"Corpus of 100 EvidenceRecords"*, nhưng file kết quả thật ([rag_benchmark_100_results.json](file:///D:/Terra_ai/reports/phase17_2_7/rag_benchmark_100_results.json)) ghi **`"corpus_size": 90`** và `"total_queries": 100` (40 exact, 30 semantic, 15 cross-domain, 15 negative). Chạy trên `InMemoryEvidenceRepository` với **`MockEmbeddingProvider`**.
- **Kết quả đo được:**
  - `vector_only`: P@5 `0.02`, Recall@5 `0.052`, MRR `0.0648`, NDCG@10 `0.0694` (P50 `21.43 ms`)
  - `bm25_only`: P@5 `0.204`, Recall@5 `0.812`, MRR `0.8033`, NDCG@10 `0.8124` (P50 `0.22 ms`)
  - `static_hybrid`: P@5 `0.106`, Recall@5 `0.418`, MRR `0.3501`, NDCG@10 `0.4397` (P50 `22.09 ms`)
  - `adaptive_selector`: **P@5 `0.334`, Recall@5 `0.846`, Recall@10 `0.878`, MRR `0.8583`, NDCG@10 `0.8633`** (P50 `0.40 ms`, P95 `22.81 ms`, Mean `5.20 ms`).
- **Giới hạn bắt buộc phải biết:** Điểm `vector_only` (`0.0694`) rất thấp không phải do pgvector kém, mà vì script dùng `MockEmbeddingProvider` (vector hash giả lập), điều này kéo luôn điểm `static_hybrid` xuống. Đây là benchmark **so sánh chiến lược định tuyến trên RAM với vector giả lập**, chưa phản ánh embedding ngữ nghĩa thật.

### 2.5. Các Benchmark Concurrency ASGI, Load Phase 18 & Local DeepSeek (Phase 19.10–19.11)

| Công cụ / Evidence | Chế độ chạy & Tải | Kết quả thực tế ghi nhận | Giới hạn thực tế |
|---|---|---|---|
| [benchmark_asgi_workers.py](file:///D:/Terra_ai/benchmarks/phase17_2_17/benchmark_asgi_workers.py) → [concurrency_results.csv](file:///D:/Terra_ai/reports/phase17_2_17/concurrency_results.csv) | Gửi `300` req/mức (`1, 2, 4, 8` worker threads) qua HTTP thật tới `127.0.0.1:8001` (`POST /api/v1/verify`) | Ở **8 workers**: `300/300` HTTP 200 (`0%` lỗi), thông lượng ổn định **`~9.64–10.08 req/s`**, P50 tăng tuyến tính từ `78.34 ms` (1w) → `808.99 ms` (8w), P95 = `1438.81 ms`, `avg_server_reasoning_ms = 331.8 ms`. | Thông số phản ánh máy đơn Windows chạy trước các đợt tối ưu Phase 18 hoặc giới hạn 1–2 worker Uvicorn/event-loop HTTP client. |
| Phase 18.8 In-Process Concurrent Load ([11_performance_report.md](file:///D:/Terra_ai/reports/phase18/11_performance_report.md)) | `8` worker threads, `120` measured `POST /api/v1/verify` qua `TestClient(app)` + Postgres 18.6 pooled | `120/120` HTTP 200, **`109.81 req/s`**, client roundtrip **P50 `71.72 ms`**, **P95 `86.97 ms`**, **P99 `90.07 ms`**, `verify_audit_ms` P50 `1.17 ms`. | Dùng `TestClient` nội bộ (không qua TCP network HTTP ngoài) và ở chế độ fallback offline (không gọi LLM thật). |
| Phase 19.10–19.11 Live Ollama Hardware Telemetry ([03_hardware_benchmark_4096.json](file:///D:/Terra_ai/reports/phase-19.10/evidence/03_hardware_benchmark_4096.json), [07_hardware_telemetry.json](file:///D:/Terra_ai/reports/phase-19.11/evidence/07_hardware_telemetry.json)) | Gọi `deepseek-r1:8b` (`num_ctx=4096`, `max_concurrency=1`) trực tiếp trên Quadro P2000 4 GB + 32 GB RAM | Bộ nhớ model **`~6.0 GB`** (`43% GPU / 57% CPU`), tốc độ decode **`1.20–1.58 tokens/s`**. 1 lượt hoàn chỉnh tốn ~`45–137s`; Cache hit (`IntermediateResultCache`) tốn `~0.09 ms` với `0` lần gọi LLM. | Phần cứng laptop giới hạn VRAM; không hỗ trợ phục vụ nhiều request LLM song song (`max_concurrency=1` bắt buộc để tránh OOM/swap). |

---

## 3. Phân tích Tổng hợp Hiệu năng & Các Điểm Nghẽn (Bottlenecks)

1. **Database Latency & Connection Pool:** Truy vấn `evidence_records` bằng B-Tree đạt `< 1.5 ms` và vector HNSW `< 4 ms` trên tập nhỏ, pool chịu `845.81 ops/s` ở 16 threads. Điểm nghẽn thực ở tầng DB không phải `SELECT`, mà là **khóa ghi tuần tự `pg_advisory_xact_lock(88812345)` trên `audit_log_entries`** giới hạn trần ghi kiểm toán toàn hệ thống vào khoảng **~500–850 commits/s** cho một DB đơn.
2. **End-to-End Latency chia làm 2 thế giới tách biệt:**
   - *Không dùng LLM (Exact/Rule Offline `/verify` + PostgreSQL pooled audit):* **~2.5 ms – 87 ms** (nhanh, chịu tải đồng thời tốt).
   - *Có suy luận Live `deepseek-r1:8b` cục bộ (`/reason`):* **~45,000 ms – 137,000 ms** mỗi request do GPU 4 GB không chứa nổi trọn 5.2 GB weights + KV-cache, phải tràn sang CPU (`57% CPU offload`) và Ollama `0.40.x` luôn sinh chuỗi `<think>` nội bộ trước khi trả lời.
3. **Tiêu thụ CPU / RAM:** API Python thuần rất nhẹ (~44–53 MB RSS trong benchmark worker), nhưng tiến trình nền `ollama.exe` khi nạp `deepseek-r1:8b` ở `num_ctx=4096` chiếm ngay **`6.0 GB`** (so với `10.0 GB` nếu để mặc định `32768`). Do đó trên máy 32 GB RAM cần luôn giữ `OLLAMA_NUM_CTX=4096` và `OLLAMA_MAX_CONCURRENCY=1`.
4. **Cảnh báo bảo mật trong code benchmark cũ:** Các file `benchmark_database_pool_validated.py:21`, `profile_latency_breakdown.py:33`, và `benchmark_latency_reconciliation.py:38` vẫn có chuỗi mặc định mật khẩu DB local làm fallback cho `os.getenv("TERRA_TEST_DB_URL", ...)` — cần thiết lập `.env.local` và tiến tới xóa hẳn chuỗi fallback mật khẩu khỏi source code.
