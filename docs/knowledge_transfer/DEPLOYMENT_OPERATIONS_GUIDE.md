# HƯỚNG DẪN CÀI ĐẶT, VẬN HÀNH & TRIỂN KHAI TERRA AI

Tài liệu này cung cấp hướng dẫn vận hành trung thực ở môi trường Local Windows và đánh giá toàn bộ cấu hình triển khai Container/CI/Cloud hiện có. **Mọi câu lệnh đều được đối chiếu trực tiếp từ entry point trong code, `.env.example`, `scripts/`, `Dockerfile`, `.github/workflows/ci.yml` và `cloudbuild.yaml`.**

---

## 1. Môi trường Phát triển Local Đã Xác minh

Trên máy phát triển hiện tại (`D:\Terra_ai`), cấu hình runtime đã kiểm chứng gồm:
- **OS:** Windows 10/11 x64 (`Build 26200`/`26300`)
- **Python:** `Python 3.14.8` (`C:\Users\Admin\AppData\Local\Python\pythoncore-3.14-64\python.exe`)
- **Database:** PostgreSQL `18.6` MSVC tại `127.0.0.1:2402`, extension `vector 0.8.6`, driver `psycopg 3.3.6` + `psycopg_pool` + `pgvector 0.5.1`
- **Local AI Daemon:** Ollama `0.40.21` tại `http://127.0.0.1:11434`, model `deepseek-r1:8b` (`5.2 GB` Q4_K_M)
- **OCR Engine:** Tesseract OCR `5.4.0.20240606` (`tesseract.exe`) với các gói ngôn ngữ `eng`, `osd`, `vie`

---

## 2. Cách cài đặt Dependencies & Cấu hình Environment

### 2.1. Cài đặt gói Python chuẩn hóa ([requirements.in](file:///D:/Terra_ai/requirements.in), [requirements.lock](file:///D:/Terra_ai/requirements.lock))
File `requirements.lock` khóa băm SHA-256 cho **26 gói runtime** (`starlette`, `uvicorn`, `pydantic`, `httpx`, `anyio`, `psycopg[pool,binary]`, `pgvector`, `cryptography`, `requests`, `Pillow`, ...):
```powershell
python -m pip install --require-hashes -r requirements.lock
python -m pip check
```
> **Lưu ý kiểm toán gói:** Các công cụ dev/test/audit như `pytest`, `pip-audit`, `ruff`, `mypy`, `bandit` hoặc SDK cloud tùy chọn (`boto3`, `hvac`) và `psutil` (import mềm trong `ollama.py`) **không nằm trong `requirements.lock` runtime**. Trên Linux CI chúng được cài bổ sung trong bước CI của `.github/workflows/ci.yml`.

### 2.2. Cấu hình Biến môi trường (`.env.example` → `.env.local`)
Sao chép `.env.example` sang `.env.local` (file `.env.local` đã được `.gitignore` loại trừ khỏi Git) và điền mật khẩu thực tế:
```ini
TERRA_TEST_DB_URL=postgresql://postgres:<YOUR_PASSWORD>@127.0.0.1:2402/terra_ai_test
TERRA_ENV=test
TERRA_LOG_LEVEL=INFO
```
Các biến điều khiển quan trọng khác đọc từ `packages/config/settings.py`:
- `TERRA_LLM_PROVIDER` (mặc định `"ollama"`), `TERRA_LOCAL_ONLY_LLM` (mặc định `True` — chặn remote URL và `:cloud` tags)
- `OLLAMA_BASE_URL` (mặc định `http://127.0.0.1:11434`), `OLLAMA_MODEL` (mặc định `deepseek-r1:8b`), `OLLAMA_NUM_CTX` (`4096`), `OLLAMA_MAX_CONCURRENCY` (`1`), `OLLAMA_TIMEOUT_SECONDS` (`500.0`), `OLLAMA_KEEP_ALIVE` (`10m`)
- `STAGING_API_KEYS` (danh sách token phân cách bởi dấu phẩy; **bắt buộc** khi `ENVIRONMENT` là `staging`/`production`, nếu thiếu middleware sẽ fail-closed mọi endpoint trừ `/health/*`)
- `TENANT_KEY_BINDINGS` (JSON map `{"api_key": "tenant_id"}` tùy chọn để khóa token theo tenant)
- `DB_POOL_MIN` (`2`), `DB_POOL_MAX` (`10` mặc định, `5` trên Cloud Run), `DB_POOL_TIMEOUT` (`5.0`)
- `ALLOW_DEV_FALLBACK_KEYS` (`False` mặc định)

---

## 3. Hướng dẫn Vận hành từng Thành phần tại Local (Verified Commands)

### 3.1. Khởi chạy Database & Áp Migration ([packages/db/migrator.py](file:///D:/Terra_ai/packages/db/migrator.py))
Đảm bảo service PostgreSQL 18 đang lắng nghe ở `127.0.0.1:2402`. Để chạy migration lên database kiểm thử (hoặc khởi tạo database `terra_ai` hiện còn trống — lưu ý truyền đúng `DATABASE_URL`/`TERRA_TEST_DB_URL`):
```powershell
python -c "import os; from packages.db.migrator import SchemaMigrator; from packages.config.settings import get_test_database_url; m = SchemaMigrator(get_test_database_url()); print(m.migrate()); print(m.verify_checksums())"
```
Kiểm tra trạng thái bảng Audit CLI:
```powershell
python scripts/migrate_audit_ledger.py --action status --database terra_ai_test
python scripts/migrate_audit_ledger.py --action verify --database terra_ai_test
```

### 3.2. Khởi chạy AI Local (Ollama + `deepseek-r1:8b`)
Khởi động Ollama daemon (nếu chưa chạy nền trên Windows) và kiểm tra model:
```powershell
ollama --version
ollama list
ollama ps
```
Nếu chưa có model cục bộ `deepseek-r1:8b` (`5.2 GB`): `ollama pull deepseek-r1:8b`. Nếu muốn pre-warm ở context 4096: sử dụng helper của `OllamaModelManager.load_model("deepseek-r1:8b", num_ctx=4096)`.

### 3.3. Khởi chạy Backend API Server ([apps/staging_app.py](file:///D:/Terra_ai/apps/staging_app.py))
`apps/staging_app.py` hỗ trợ chạy trực tiếp qua Python (`--host 127.0.0.1 --port 8001` mặc định) hoặc Uvicorn:
```powershell
python apps/staging_app.py --host 127.0.0.1 --port 8001
```
Hoặc:
```powershell
python -m uvicorn apps.staging_app:app --host 127.0.0.1 --port 8001
```
Kiểm tra nhanh các probe sau khi khởi động:
- `GET http://127.0.0.1:8001/health/live` (không cần auth)
- `GET http://127.0.0.1:8001/health/ready` (kiểm tra PostgreSQL + pgvector)
- `GET http://127.0.0.1:8001/health/llm` (kiểm tra kết nối Ollama `deepseek-r1:8b`)

### 3.4. Cách chạy Bộ Kiểm thử (`pytest` & `release_gate.py`)
> **Quy tắc an toàn:** Luôn chạy các suite liên quan DB/Ollama **tuần tự**, tránh chạy nhiều tiến trình ghi DB hoặc gọi Ollama song song cùng lúc (vì VRAM 4 GB dùng khóa concurrency `1`).

```powershell
# 1. Kiểm tra cú pháp toàn repo & xung đột gói
python -m compileall -q apps packages services scripts tests
python -m pip check

# 2. Chạy toàn bộ suite Offline + DB + Security (nhanh ~2.5 phút, 1,154 tests)
python -m pytest --ignore=tests/test_local_deepseek_integration.py --ignore=tests/test_phase_19_11_live_ollama.py

# 3. Chạy Live Ollama Integration Phase 19.10 & 19.11 (~18 phút tổng trên P2000 4GB)
python -m pytest tests/test_local_deepseek_integration.py tests/test_phase_19_11_live_ollama.py -v

# 4. Chạy Enterprise Release Gate (Strict mode trả exit code 2 do Stage 6 [NO_IMAGES])
python scripts/release_gate.py
```

### 3.5. Cách chạy Benchmark & Backup / Restore
```powershell
# Benchmark Database Pool + Kiểm tra leak qua pg_stat_activity
python benchmarks/phase17_2_17/benchmark_database_pool_validated.py

# Đối soát độ trễ Pooling vs Unpooled & HNSW
python benchmarks/phase17_2_18/benchmark_latency_reconciliation.py

# Benchmark 100 truy vấn RAG trong RAM
python benchmarks/phase17_2_7/rag_benchmark_100.py

# Sao lưu terra_ai_test & Kiểm thử khô (dry-run) khôi phục
python scripts/backup_db.py --database terra_ai_test --output-dir backups/
python scripts/restore_db.py --archive backups/terra_ai_test_20261025_103912Z_f8277c0d.dump
```

---

## 4. Kiểm toán File Hạ tầng & Triển khai Production (Mâu thuẫn cần xử lý trước khi Deploy)

Qua đọc trực tiếp toàn bộ tệp cấu hình triển khai, phát hiện **5 điểm lệch nghiêm trọng giữa code hiện tại với file Cloud/CI/Runbook**:

| Tệp cấu hình | Thực trạng đã kiểm chứng trong tệp | Mâu thuẫn / Rủi ro khi mang lên Cloud Staging |
|---|---|---|
| [Dockerfile](file:///D:/Terra_ai/Dockerfile) | Multi-stage `python:3.14-slim`, `--require-hashes -r requirements.lock`, user `appuser:appgroup` (`10001:10001`), `CMD` chạy `uvicorn apps.staging_app:app --workers 2`. | 1. **Không `COPY db/` vào container** (xem thêm `docs/phase18_operations_and_runbook.md`: migration phải chạy từ bên ngoài trước khi đưa traffic vào Cloud Run).<br/>2. Không cài Tesseract binary hay Ollama trong image (chạy container pure Python API). |
| [deploy/staging_service.yaml](file:///D:/Terra_ai/deploy/staging_service.yaml) | Manifest Knative Cloud Run (`asia-southeast1`), `minScale=1`, `maxScale=10`, `DB_POOL_MAX=5`. | **Vẫn dùng cấu hình Phase 18:** Inject `GEMINI_API_KEY` từ Secret Manager và **không có biến `TERRA_LOCAL_ONLY_LLM` hay điểm nối Ollama/GPU**! Nếu triển khai y nguyên và gửi request `/api/v1/reason` với `use_llm=True`, `OllamaProvider` sẽ tìm `127.0.0.1:11434` và thất bại (`OLLAMA_UNAVAILABLE`) hoặc rơi về fallback. |
| [deploy/terraform/staging/main.tf](file:///D:/Terra_ai/deploy/terraform/staging/main.tf) | Terraform định nghĩa Service Account tối thiểu quyền, VPC Peering Private IP, Cloud SQL (`ipv4_enabled=false`, `require_ssl=true`), Cloud Run v2. | 1. Dòng `95` khai báo `database_version = "POSTGRES_15"` trong khi tài liệu/local chuẩn hóa `POSTGRES_18` (`pgvector 0.8.5` trên Cloud SQL / `0.8.6` local).<br/>2. Backend GCS remote state trong `versions.tf` đang bị comment out.<br/>3. Tham chiếu VPC Access Connector `terra-staging-vpc-conn` phải tạo ngoài Terraform; secrets chỉ tạo vỏ, cần nạp giá trị thủ công ngoài band.<br/>4. Cũng inject `GEMINI_API_KEY` thay vì kiến trúc local Ollama. |
| [.github/workflows/ci.yml](file:///D:/Terra_ai/.github/workflows/ci.yml) | Chạy `linux-release-gate` (service `pgvector/pgvector:pg18`, Python 3.14, `SchemaMigrator`, `pytest -v`, `release_gate.py`) và `windows-unit-smoke`. | 1. Lệnh **`ruff check` đặt chế độ blocking** nhưng máy local chưa cài `ruff` để kiểm thử trước.<br/>2. Pipeline chạy `pytest -v` trên GitHub runner không có Ollama — điều này vẫn ổn vì `test_local_deepseek_integration.py` có `pytest.skip` khi Ollama không bật, **NHƯNG** chú ý `test_phase_19_11_live_ollama.py:23` gọi **`pytest.fail(...)` thay vì `pytest.skip(...)` nếu Ollama tắt!** Nếu push lên GitHub Actions ngay lúc này mà không bỏ qua file test đó trong CI, job `linux-release-gate` sẽ **FAIL** ở `test_phase_19_11_live_ollama.py`! |
| [cloudbuild.yaml](file:///D:/Terra_ai/cloudbuild.yaml) | Các chặng A1–E1 kiểm tra syntax, `merge-base`, `pip_audit`, `pytest` (offline mock), `terraform validate`, `docker build`, `trivy` CVE scan, secret grep. Không auto-deploy. | Mới dừng kiểm tra trên giấy; cần môi trường Google Cloud Build thực tế (đang bị khóa bởi nguyên tắc `$0.00`). |
| [docs/security/phase13_disaster_recovery.md](file:///D:/Terra_ai/docs/security/phase13_disaster_recovery.md#L60) | Hướng dẫn chạy `scripts/verify_dr_recovery.py`. | **File không tồn tại** trong repo — thay thế bằng `scripts/restore_db.py` và các test DR trong `tests/`. |
| **Không tồn tại `docker-compose.yml`** | Tài liệu yêu cầu kiểm tra Docker Compose. | **Sự thật:** Trong toàn bộ repository **KHÔNG có tệp `docker-compose.yml` hay `compose.yaml`** nào. Dịch vụ DB và Ollama local cài trực tiếp trên Windows host. |

> [!CAUTION]
> **Cảnh báo CI quan trọng mới phát hiện từ source code:** Trong [tests/test_phase_19_11_live_ollama.py#L22-L23](file:///D:/Terra_ai/tests/test_phase_19_11_live_ollama.py#L22-L23), hàm `_live_provider_or_skip()` gọi **`pytest.fail(...)`** khi không kết nối được Ollama (trái với tên hàm của nó và trái với `tests/test_local_deepseek_integration.py:47` dùng `pytest.skip(...)`). Vì `.github/workflows/ci.yml:101` chạy `python -m pytest -v` (không `--ignore`), CI trên GitHub Actions sẽ thất bại nếu không sửa hoặc ignore tệp live Ollama này trên runner không có GPU!
