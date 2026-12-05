# HƯỚNG DẪN KIỂM THỬ & ĐẢM BẢO CHẤT LƯỢNG (QA) TERRA AI

Tài liệu này phân loại hệ thống **131 tệp kiểm thử (`tests/`)**, đối chiếu con số lịch sử (Phase 18: `1,126 passed`) với trạng thái mới nhất sau tái cấu trúc (Phase 19.10–19.11 & Post-Restructure: **`1,165 passed`**), và phân định rõ ranh giới kiểm chứng Local vs Cloud vs Blocked.

---

## 1. Phân loại 9 Nhóm Kiểm thử trong Repository

Thư mục `tests/` chứa tổng cộng **~1.141 hàm `def test_*` tĩnh** (sau tham số hóa `@pytest.mark.parametrize` tương ứng **`1,165` ca test thực chạy**):

| Nhóm kiểm thử | Tệp kiểm thử tiêu biểu | Nội dung kiểm chứng | Chạy ở đâu? |
|---|---|---|---|
| **1. Unit Tests** | `test_safe_parser.py`, `test_prompt_registry.py`, `test_schema_contracts.py`, `test_local_deepseek_unit.py` (13 ca), `test_phase_19_11_unit.py`, `test_cer_wer_metrics.py`, `test_policy_gate.py`, `phase17_2_2/test_barcode_validation.py`, `test_cas_validation.py` | Kiểm tra tách `<think>`, checksum GTIN/CAS, strict `extra="forbid"`, hash SHA-256 prompt, RBAC tool selector, `LanguageController`, tính toán CER/WER. | **100% Offline (Local + CI)** |
| **2. Integration Tests** | `phase17_3/test_staging_app_integration.py` (9 ca), `test_compound_system.py` (13 ca), `test_end_to_end_pipeline.py` (17 KB), `test_local_deepseek_integration.py` (9 ca), `test_phase_19_11_live_ollama.py` (2 ca) | Kiểm tra lifespan Starlette `staging_app.py`, kết nối PostgreSQL pool + API endpoint, luồng `DeepSeekReasoningEngine` nối với Ollama `127.0.0.1:11434`. | **Offline DB + Live Local Ollama** |
| **3. API Tests** | `phase17_3/test_staging_app_integration.py`, `phase17_2_10/test_production_security_independent.py`, `phase17_2_17/test_tenant_scope_semantics.py`, `phase17_2_18/test_adversarial_tenant_security.py` | Kiểm tra HTTP 401/403/413/400/503, streaming chunked >10MB, `X-Tenant-ID`, `TENANT_KEY_BINDINGS`, `/health/live`, `/health/ready`, `/health/llm`, `/metrics`. | **Local `TestClient(app)`** |
| **4. Database Tests** | `test_postgres_integration.py`, `test_database_excellence_phase18.py`, `test_persistent_audit_ledger.py`, `test_evidence_overwrite_protection.py`, `test_backup_restore.py`, `phase17_2_4/test_database_pooling.py`, `phase17_2_9/test_repository_contract_independent.py` | Kiểm tra migration `001..003` + checksum drift trên DB tạm, HNSW cosine search, trigger P0001 khóa bản ghi verified, RLS `app.current_tenant`, 18 luồng ghi audit đồng thời, `pg_dump`/`pg_restore`. | **Live Local PostgreSQL 18.6 (`2402`)** |
| **5. AI / RAG Tests** | `tests/agents/*` (48 ca), `tests/prompts/*` (28 ca), `test_adaptive_replanning.py`, `test_dual_verification.py`, `test_concurrent_executor.py`, `test_task_executor.py`, `test_task_planner.py`, `test_embedding_service.py`, `test_llm_provider_adapter.py`, `test_retrieval_evaluation.py`, `test_vision_extraction.py`, `test_vision_ingestion.py`, `test_phase_19_11_benchmark.py` (12 ca EVAL) | Test 4 domain agents, Supervisor, CriticAgent, GroundedSynthesizer, Adaptive RAG, Dual Verification, Vision OCR ingestion/extraction, LLM circuit breaker & fallback, Phase 19.11 orchestration. | **Offline Mock / Deterministic + Local Tesseract (`vie`)** |
| **6. Performance Tests** | `phase17_3/test_staging_app_integration.py::test_http_performance_benchmark`, `phase17_2_18/test_audit_pooling_resilience.py`, `test_phase_19_11_live_ollama.py` (cache 0-call assertion) | Khẳng định SLA in-process `p95 < 100 ms` cho `/api/v1/verify` (offline reasoning + pooled DB audit), kiểm tra ổn định pool & cache hit. | **Local Single-Node** |
| **7. Regression Tests** | `test_master_audit_bug_fixes.py`, `test_benchmark_mutation.py`, `test_phase12b..12e2_*`, `test_phase18_hardening_and_domain.py`, `test_packaging_and_runtime_boundaries.py`, `test_release_gate.py`, `phase17_2_4/test_release_security_regression.py` | Bảo vệ không tái phát các bug lịch sử (Phase 9–18), kiểm tra đóng gói lockfile & boundary import (`boto3`/`hvac` optional), test `release_gate.py`. | **100% Offline + DB** |
| **8. Security Tests** | `tests/security/*` (6 files: `phase13`, `14_1`, `14_2`, `14_3`, `14_enterprise`, `policy_gate_17_2`), `test_prompt_injection.py`, `test_ssrf_advanced.py`, `test_url_validator.py`, `test_audit_integrity.py`, `test_audit_ledger_adversarial.py`, `test_audit_privacy.py`, `test_ingestion_security_audit.py`, `phase17_2_7/test_security_regression_11_vectors.py`, `phase17_4..17_7/*` | Thử thách AES-256-GCM AAD, key rotation & revocation, Zero-Trust IAM token forgery, 11+ vector SSRF, SQL injection, PII BHYT/CCCD, prompt injection, tamper audit ledger, DR key restoration. | **Local (dùng `FileBackedKMSProvider` + PG 18.6)** |
| **9. End-to-End Tests** | `test_end_to_end_pipeline.py`, `phase17_2_5/test_100_case_benchmark.py`, `phase17_2_6/test_200_case_benchmark.py`, `phase17_2_7/test_adaptive_rag_benchmark.py`, `test_local_deepseek_integration.py`, `test_phase_19_11_live_ollama.py` | Kiểm tra khép kín từ câu hỏi thô → RAG/Tool → LLM → Verification → Audit Ledger → HTTP Response. | **Synthetic E2E (RAM/DB) + Live Local Ollama** |

---

## 2. Xác minh Chuỗi Lịch sử Kiểm thử (Phase 18 → Hiện tại)

Thông tin nền trong prompt đề cập các mốc **Phase 18 (`1,126 tests passed`, `CATEGORY B`, Cloud Spend `$0.00`)** đã được đối chiếu xác nhận qua bằng chứng trực tiếp trong repo:

1. **Mốc Baseline & Phát triển Phase 18 ([14_regression_results.md](file:///D:/Terra_ai/reports/phase18/14_regression_results.md), [18_final_release_decision.md](file:///D:/Terra_ai/reports/phase18/18_final_release_decision.md)):**
   - **Số ca test Phase 18:** `1,126 passed, 0 failed, 0 skipped` trong `126.76s` (`task-18510`), tăng từ `1,113` ca ở Phase 17.15 (thêm `13` ca test hardening & DB migration).
   - **Phân loại:** **`CATEGORY B — CONDITIONALLY VERIFIED`**.
   - **Cloud Spending:** **`$0.00 USD`**.
2. **Mốc Phase 19.0–19.9:** Tái chạy độc lập toàn bộ **`1,126` ca** pass (`127.50s`), sửa cấu trúc CI/CloudBuild.
3. **Mốc Phase 19.10–19.11 & Kiểm toán Hậu Tái cấu trúc (`Post-Restructure` trên `D:\Terra_ai`, sau khi xóa `terra-trace/`):**
   - Toàn bộ suite Offline + Database + Security (`--ignore=tests/test_local_deepseek_integration.py --ignore=tests/test_phase_19_11_live_ollama.py`): **`1,154 passed, 0 failed, 0 skipped` (`155.53s`)**.
   - Live Ollama Phase 19.10 (`tests/test_local_deepseek_integration.py`): **`9 passed, 0 failed, 0 skipped` (`842.22s`)**.
   - Live Ollama Phase 19.11 (`tests/test_phase_19_11_live_ollama.py`): **`2 passed, 0 failed, 0 skipped` (`257.26s`)**.
   - **Tổng thực chạy đã kiểm chứng hậu tái cấu trúc:** **`1,165 passed, 0 failed, 0 skipped` (`1,154 + 9 + 2`)**.
   - **Kiểm tra tĩnh & Release Gate hậu tái cấu trúc:** `compileall` (`rc=0`), `pip check` (`0` lỗi), Release Gate Stages `1–5` **PASS** (Stage 6 **BLOCKED `[NO_IMAGES]`**, không chạy lại Stage 7 bên trong khi chạy riêng 1-6 vì full pytest 1,165 ca vừa chạy tuần tự trước đó để tránh xung đột DB).

---

## 3. Phân ranh giới: Đã kiểm chứng vs Chưa kiểm chứng vs Phụ thuộc Cloud vs Rủi ro

### 3.1. Những gì ĐÃ được kiểm chứng bằng thực thi thật (Local Windows)
- Logic nghiệp vụ Python, ràng buộc Pydantic v2 (`extra="forbid"`), phòng thủ SSRF, `PolicyGateEngine`, `IndependentVerifier`, `QueryNormalizer`, `SupervisorAgent`.
- PostgreSQL 18.6 + `pgvector 0.8.6` trên `terra_ai_test`: migrations `001..003`, trigger `P0001` chặn ghi đè/xóa, hash-chain audit 18 luồng đồng thời, RLS cơ bản, HNSW cosine query, backup/restore `pg_dump`/`pg_restore`.
- Suy luận thực tế của `deepseek-r1:8b` qua Ollama `0.40.21` (`127.0.0.1:11434`) cho các kịch bản: trả lời tiếng Việt, đổi tiếng Anh, xuất JSON đúng schema, cắt `<think>`, chặn CJK, gọi `rag_retrieval` tool, cache hit `0 llm_calls`, và từ chối lô không tồn tại.
- Đóng gói nhị phân Tesseract OCR tiếng Việt (`vie`, `eng`, `osd`) hoạt động trên hệ điều hành local.

### 3.2. Những gì CHỈ được kiểm chứng trong môi trường giả lập / cục bộ
- **Đa số benchmark AI/RAG 100–200 truy vấn và 12-hạng mục EVAL** chạy qua `InMemoryEvidenceRepository`, `MockEmbeddingProvider`, hoặc `_EvalMockLLM`.
- **Hệ thống KMS** mới test thật qua `FileBackedKMSProvider`; `AWSKMSProvider` (`boto3`) và `VaultKMSProvider` (`hvac`) chỉ test hợp đồng/mock lỗi vì không có AWS KMS hay Vault server thật.
- **Load test HTTP `109.81 req/s`** chạy qua `TestClient` trong tiến trình cục bộ với DB `127.0.0.1` và tắt LLM.

### 3.3. Những gì CHƯA kiểm chứng hoặc BỊ CHẶN (`NOT VERIFIED` / `BLOCKED`)
1. **Dữ liệu ảnh bao bì thật (`Stage 6 OCR Benchmark`):** Bị chặn (`BLOCKED [NO_IMAGES]`) — `0/20` file ảnh thực có mặt trong `tests/fixtures/images/`.
2. **Dữ liệu Ground-Truth RAG thật (`scripts/evaluate_retrieval.py`):** Bị chặn (`NO_GROUND_TRUTH`) — chưa có `benchmarks/retrieval/manifest.json`.
3. **Cloud Infrastructure & CI/CD thực tế:** Chưa chạy `docker build`, `trivy` scan CVE, `terraform fmt/init/validate`, GitHub Actions `ubuntu-latest` / `windows-latest`, Cloud Build, và Cloud Run + Cloud SQL thật (do vắng CLI container/IaC trên máy local và nguyên tắc `$0.00`).
4. **Công cụ tĩnh nâng cao (`ruff`, `mypy`, `bandit`, `pytest-cov`):** Cấu hình sẵn trong `pyproject.toml` và `.github/workflows/ci.yml`, nhưng chưa chạy thực tế trên máy Windows hiện tại (cảnh báo trong CI: `ruff` là bước blocking khi đẩy lên GitHub!).
5. **Embedding cục bộ thật & Database chính `terra_ai`:** `terra_ai` chưa được áp schema migration và chưa nối một model embedding thật 1536d chạy local qua Ollama.

### 3.4. Rủi ro còn tồn tại
- **Rủi ro cấu hình khi lên Cloud:** Cloud Run manifest vẫn giữ `GEMINI_API_KEY` và chưa thiết kế hạ tầng GPU/Ollama phục vụ `deepseek-r1:8b`; `main.tf` ghi `POSTGRES_15` trong khi codebase viết cho PostgreSQL 18 + pgvector.
- **Rủi ro RLS & Tenant trên DB thật:** Vì migration `003` chưa dùng `FORCE ROW LEVEL SECURITY`, kết nối dùng role owner `postgres` sẽ bỏ qua kiểm tra RLS tầng SQL (dù tầng Python repo vẫn lọc `tenant_id`).
- **Rủi ro giả định hiệu năng:** Nhầm lẫn tốc độ `71–87 ms` (không LLM) với tốc độ khi bật LLM local (`~45–137s`).
