# HƯỚNG DẪN BẢO MẬT ĐA LỚP, MÃ HÓA & PHỤC HỒI SỰ CỐ TERRA AI

Tài liệu này phân tích chi tiết toàn bộ hệ thống phòng thủ an ninh mạng, tách quyền Zero-Trust, bảo vệ bí mật, bảo mật dữ liệu y tế và khả năng phục hồi sự cố của Terra AI — tách biệt rõ **biện pháp đã cài đặt thực tế trong code** với **biện pháp mới ở mức thiết kế/chờ hạ tầng cloud**.

---

## 1. Bức tranh Tổng quan An ninh (Defense in Depth)

Terra AI áp dụng mô hình **Phòng thủ chiều sâu 5 lớp** tuân theo nguyên tắc *Fail-Closed* (mọi ngoại lệ không rõ nguyên nhân hoặc thiếu thông tin xác thực đều khóa lại thay vì cho qua):

| Tầng bảo mật | Cơ chế đã triển khai trong Code | File xác minh | Trạng thái |
|---|---|---|---|
| **1. API Gateway & Transport** | API key check thời gian hằng (`hmac.compare_digest`), giới hạn thân request **10 MB** (chống streaming bypass `Transfer-Encoding: chunked`), regex `X-Tenant-ID`, khóa ràng buộc `TENANT_KEY_BINDINGS`, `X-Correlation-ID` | [apps/staging_app.py](file:///D:/Terra_ai/apps/staging_app.py#L184-L308) | **DEPLOYED IN CODE (Fail-closed ở prod/staging)** |
| **2. Outbound Network & SSRF** | Chặn Private RFC1918, Loopback `127.0.0.0/8`, Metadata AWS/GCP/Azure `169.254.169.254`, IPv4-mapped IPv6 `::ffff:127.0.0.1`, số nguyên `2130706433`/hex IP, ép `http`/`https`, khóa cổng nguy hiểm (như Redis `6379`), DNS resolve trước kết nối, kiểm tra tối đa `3` redirect, giới hạn đọc `5 MB` / `5s` | [url_validator.py](file:///D:/Terra_ai/packages/security/url_validator.py), [http_fetcher.py](file:///D:/Terra_ai/packages/security/http_fetcher.py) | **DEPLOYED & VERIFIED (11 SSRF test vectors + Release Gate Stage 3)** |
| **3. AI Action & Publication Guard** | `PolicyGateEngine` (công cụ phải thuộc `ALLOWLISTED_TOOLS`, chặn `shell`/`powershell`/`eval`), `IntelligentToolSelector` RBAC (`guest`→`admin`), chống `override_policy`, bọc thẻ `<untrusted_tool_data>` + strip prompt injection, `CrossDomainAccessGuard` cho hồ sơ sức khỏe | [policy_gate.py](file:///D:/Terra_ai/services/verifier/policy_gate.py), [tool_selector.py](file:///D:/Terra_ai/packages/orchestrator/tool_selector.py), [health_privacy.py](file:///D:/Terra_ai/packages/security/health_privacy.py) | **DEPLOYED & VERIFIED** |
| **4. Field Encryption & Zero-Trust IAM** | AES-256-GCM AEAD (`EncryptedFieldEnvelopeV2`), Canonical JSON SHA-256 `AAD` chống *delimiter injection*, 6 vai trò tách biệt, ký token `SecurityContext` bằng HMAC-SHA256 kèm thu hồi, `AuthorizedKeyBroker` + Keystore/AWS KMS/Vault | [crypto_engine.py](file:///D:/Terra_ai/packages/security/crypto_engine.py), [iam.py](file:///D:/Terra_ai/packages/security/iam.py), [kms_provider.py](file:///D:/Terra_ai/packages/security/kms_provider.py) | **CODE VERIFIED (FileBacked verified; AWS/Vault chưa test live cloud)** |
| **5. Storage & Audit Immutability** | Ẩn tự động PII (Email, SĐT VN, CCCD 9/12 số, **BHYT**, **MRN/BA/BN**, thẻ thanh toán), chuỗi băm SHA-256 `prev_hash` + trigger PostgreSQL cấm `UPDATE`/`DELETE`, neo chữ ký ngoài HMAC (`ExternalAnchorManager`), PostgreSQL RLS & `validate_sql_identifier()` | [privacy_logger.py](file:///D:/Terra_ai/packages/audit/privacy_logger.py), [storage_backend.py](file:///D:/Terra_ai/packages/audit/storage_backend.py), [external_anchoring.py](file:///D:/Terra_ai/packages/audit/external_anchoring.py) | **DEPLOYED & VERIFIED** |

---

## 2. Phân tích chi tiết từng cơ chế Bảo mật

### 2.1. Authentication & Multi-Tenant Authorization (`apps/staging_app.py`)
- **Fail-Closed ở Staging / Production:** Trong `SecurityMiddleware.__init__()` ([staging_app.py#L198-L210](file:///D:/Terra_ai/apps/staging_app.py#L198-L210)), nếu `STAGING_API_KEYS` không được cấu hình và biến môi trường không phải chế độ `dev/test` (`settings.is_non_prod_dev` = False), `valid_keys` rỗng — **tất cả các route nghiệp vụ đều trả HTTP 401** (ngoại trừ `/health/*` để phục vụ Cloud Run probe).
- **Tránh Timing Attack:** So sánh API key bằng vòng lặp toàn phần với `hmac.compare_digest(...)` (không break sớm khi khớp).
- **Tenant Isolation ở HTTP & Repository:** Kiểm tra `X-Tenant-ID` khớp `^[a-zA-Z0-9_-]{1,64}$`; nếu có cấu hình biến `TENANT_KEY_BINDINGS` (`JSON dict`), key của tenant A gọi sang tenant B sẽ bị chặn ngay bằng `HTTP 403`.
- **RBAC trong AI Engine (`packages/orchestrator/tool_selector.py` & `packages/security/iam.py`):**
  - *Tầng công cụ AI (`resolve_caller_permissions`)*: Phân bậc `guest`, `user`, `analyst`, `auditor`, `admin`; ngăn chặn vai trò khách (`guest`) gọi `web_search_fetch` (`EVAL-07`).
  - *Tầng Mật mã (`SecurityRole`)*: Phân ly tuyệt đối 6 vai trò orthogonal: `ENCRYPTION_WORKER` không được giải mã; `DECRYPTION_WORKER` không được xoay KEK; `KEY_ROTATION_ADMIN` được xoay KEK/rewrap DEK nhưng cấm truy cập plaintext; `DATABASE_ADMIN` chỉ quản trị lưu trữ với nguyên lý *zero-knowledge* không có quyền mở khóa KMS.

### 2.2. Mã hóa & Quản lý khóa KMS ([crypto_engine.py](file:///D:/Terra_ai/packages/security/crypto_engine.py), [kms_provider.py](file:///D:/Terra_ai/packages/security/kms_provider.py))
- **Envelope Encryption V2 (AES-256-GCM):** Mỗi trường nhạy cảm sinh một DEK ngẫu nhiên 256-bit, mã hóa bằng `AESGCM` kèm `nonce` 96-bit và `auth_tag` 128-bit. Khi xoay KEK, `rewrap_envelope()` chỉ giải bọc và bọc lại 32 byte DEK mà **không chạm vào toàn bộ ciphertext** (đạt Zero-downtime rotation).
- **Canonical AAD chống tráo bản ghi:** Xây dựng AAD bằng JSON sắp xếp khóa chuẩn (`json.dumps(..., sort_keys=True)`) băm SHA-256 chứa `tenant_id`, `user_id`, `record_id`, `field_name`. Bất kỳ nỗ lực copy ciphertext từ người dùng A sang người dùng B đều bị `AuthenticationTagMismatchError`.
- **Thực tế Runtime CPython khi xóa khóa trên RAM:** Hàm `zeroize_buffer()` ([crypto_engine.py#L71](file:///D:/Terra_ai/packages/security/crypto_engine.py#L71)) ghi đè `0x00` lên buffer có thể thay đổi (`bytearray`/`memoryview`) nhưng docstring ghi nhận trung thực rằng trong CPython, đối tượng `bytes`/`str` bất biến không thể ghi đè trực tiếp và phụ thuộc chu kỳ GC của trình thông dịch.
- **Công cụ chuyển đổi dữ liệu cũ V1→V2 ([migration.py](file:///D:/Terra_ai/packages/security/migration.py)):** `LegacyMigrationService` hỗ trợ dry-run và nâng cấp có kiểm chứng round-trip từ định dạng cũ `HKDF-HMAC-SHA256-STREAM` lên `AES-256-GCM` V2.

### 2.3. Quản lý Secrets, Biến môi trường & Phát hiện Lộ thông tin trong Repo
- **Kiểm soát tập trung ([packages/config/settings.py](file:///D:/Terra_ai/packages/config/settings.py)):** Hàm `sanitize_db_url()` và `sanitize_error_message()` tự động che mật khẩu trong URL PostgreSQL, khóa Gemini `AIza...`, Bearer token trước khi in log JSON hoặc trả lỗi về client.
- **Khai báo GCP Secret Manager:** Đã đặc tả trong [deploy/staging_service.yaml](file:///D:/Terra_ai/deploy/staging_service.yaml) và [deploy/terraform/staging/main.tf](file:///D:/Terra_ai/deploy/terraform/staging/main.tf) (`terra-trace-staging-db-url`, `terra-trace-staging-api-tokens`, `terra-trace-gemini-api-key`).
- **Điểm tồn đọng trung thực đã phát hiện trong repository:**
  1. Một số script benchmark và kiểm thử thế hệ Phase 17 (`benchmarks/phase17_2_17/benchmark_database_pool_validated.py`, `profile_latency_breakdown.py`, `benchmarks/phase17_2_18/benchmark_latency_reconciliation.py`, `benchmarks/phase17_12/verify_postgresql_reliability.py`) **vẫn còn chuỗi DSN mặc định trỏ PostgreSQL local có chứa mật khẩu test hardcoded ở tham số fallback** của `os.getenv("TERRA_TEST_DB_URL", ...)`, và vài báo cáo audit cũ (`reports/phase17_10/`, `reports/phase17_12/`) ghi nguyên dòng kết nối thử nghiệm chưa che!
  2. Hệ thống test tích hợp có dùng token thử nghiệm cố định trong `_DEV_FALLBACK_KEYS` ([apps/staging_app.py#L77-L81](file:///D:/Terra_ai/apps/staging_app.py#L77-L81)), chỉ được bật khi môi trường không phải `staging`/`production` hoặc cố ý bật `ALLOW_DEV_FALLBACK_KEYS`.
  - **Khuyến nghị bắt buộc trước khi push Git công khai:** Xóa fallback mật khẩu test trong các script `benchmarks/` và loại trừ hoặc làm sạch các log lịch sử Phase 17 chứa chuỗi DSN local.

### 2.4. Bảo vệ Dữ liệu đầu vào, Chống SQL Injection & Dữ liệu Riêng tư
- **Input Validation:** Mọi API route kiểm tra kiểu JSON `dict`, kích thước `<= 10 MB`, regex `X-Tenant-ID`, và mọi schema trong `packages/schemas/` dùng `extra="forbid"`. Ảnh đầu vào qua 5 tầng kiểm tra `PackagingLabelIngestionService`.
- **Chống SQL Injection:** Tuyệt đối dùng placeholder `%s` của `psycopg` cho giá trị; các tên bảng động phải lọt qua allowlist chặt `validate_sql_identifier()`.
- **Data Privacy (PII):** `PrivacyAuditLogger` chạy 7 mẫu Regex phát hiện & thay thế (`[REDACTED_EMAIL]`, `[REDACTED_PHONE]`, `[REDACTED_CCCD]`, `[REDACTED_BHYT]`, `[REDACTED_MRN]`, `[REDACTED_CARD]`) trước khi ghi bất cứ byte nào xuống `audit_log_entries`.

### 2.5. Xử lý lỗi, Ghi Log & Giới hạn Tài nguyên (`Reliability`)
- **Error Handling & Logging:** Log chuẩn hóa JSON 1 dòng qua `StructuredJSONFormatter` (`packages/observability/logging.py`), giữ nguyên `X-Correlation-ID` qua `contextvars`, che lỗi nhạy cảm khi trả cho client ở chế độ `production`/`staging` (từ Phase 18.10 fix rò rỉ thông tin `/health/ready`).
- **Resource Management:**
  - Bộ nhớ AI giới hạn bằng `OllamaResourceManager` (`max_concurrency=1`, `max_queue_size=8`, hạ `num_ctx`, từ chối khi RAM trống `< 512 MB`).
  - Luồng HTTP giới hạn payload `10 MB`, fetch ngoài giới hạn `5 MB / 5s`, pool DB giới hạn `DB_POOL_MAX=5` (prod/staging) và timeout acquisition `5.0s`.
- **Rate Limiting:** **CHƯA ĐƯỢC TRIỂN KHAI Ở TẦNG HTTP MIDDLEWARE!** (*Ghi nhận phân biệt rõ giữa đã cài vs mới đề xuất:* `SecurityMiddleware` không có bộ đếm Rate Limit theo IP/API key bằng Token Bucket hay Redis — nếu triển khai ra internet, cần đặt Cloud Armor / Cloud Run concurrency quota + rate limiter phía trước).

---

## 3. Phân biệt: Biện pháp Đã Triển khai vs Chỉ mới Đề xuất / Chờ Hạ tầng

| Hạng mục Bảo mật & Độ tin cậy | Đã triển khai & Kiểm chứng trong Code | Chỉ mới ở mức Kiến trúc / Đề xuất / Chưa chạy thật |
|---|---|---|
| API Key Auth + Payload 10MB + Tenant Binding | **Đã cài** trong `SecurityMiddleware` + test tích hợp | Tích hợp hệ thống cấp phát API key động / OAuth2 ngoài |
| Zero-Trust IAM + AES-256-GCM + FileBacked KMS | **Đã cài & test** qua Phase 13–14 | Kết nối AWS KMS thật (`boto3`), HashiCorp Vault thật (`hvac`), hoặc phần cứng HSM `PKCS11` |
| SSRF Protection (11+ vectors + DNS + Redirect) | **Đã cài & pass** Release Gate Stage 3 | Thiết lập Firewall Egress VPC thực tế trên GCP để chặn ở tầng mạng |
| Append-Only Audit Ledger + Trigger + Anchoring | **Đã cài trên PostgreSQL 18.6** & pass tamper test | Xuất checkpoint HMAC định kỳ sang kho lưu trữ bất biến bên thứ ba (WORM GCS bucket / blockchain anchor) |
| Rate Limiting HTTP per-Tenant/IP | *(Chưa có HTTP Rate Limiter trong `staging_app.py`)* | Đề xuất bổ sung Sliding Window / Cloud Armor WAF |
| Local LLM Loopback Enforcement (`127.0.0.1`) | **Đã cài & test** chặn `:cloud` + remote URL | TLS mutual auth nếu tách Ollama sang server riêng trong VPC |
| Telemetry phân tán liên worker / Prometheus | Mới có `MetricsRegistry` trong RAM từng process + `/metrics` JSON | Xuất Prometheus/OpenTelemetry exporter tập trung vì `--workers 2` không chia sẻ RAM với nhau |
| Vulnerability Scanning & CI Container Non-Root | Đặc tả trong `cloudbuild.yaml` (Trivy + UID `10001`) + `.github/workflows/ci.yml` | Chưa từng chạy build & Trivy thật do máy local thiếu `docker`/`trivy` |
