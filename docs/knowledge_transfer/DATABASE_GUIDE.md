# HƯỚNG DẪN CƠ SỞ DỮ LIỆU & KỸ THUẬT DỮ LIỆU — POSTGRESQL 18.6, PGVECTOR & BẤT BIẾN DỮ LIỆU

Tài liệu này mô tả chính xác kiến trúc cơ sở dữ liệu, schema thực tế được kiểm tra bằng introspection trực tiếp trên PostgreSQL cổng `2402`, các trigger bất biến, cơ chế bảo mật hàng RLS, pooling và sao lưu/khôi phục. *(Mọi thông tin đăng nhập/mật khẩu cục bộ đều đã được che `***`).*

---

## 1. Kiểm chứng Môi trường & Hiện trạng hai Database (`terra_ai_test` vs `terra_ai`)

Qua truy vấn read-only trực tiếp tới PostgreSQL local tại `127.0.0.1:2402`:

| Tham số kiểm chứng | Giá trị khai báo mục tiêu (Tài liệu cũ) | Giá trị thực tế kiểm chứng hiện tại |
|---|---|---|
| **Local PostgreSQL Engine** | PostgreSQL 18.6 | **`PostgreSQL 18.6 on x86_64-windows, compiled by msvc-19.44.35229, 64-bit`** (`PASS`) |
| **Local `pgvector`** | `0.8.6` | **`vector 0.8.6`** + `plpgsql 1.0` (`PASS`) |
| **Driver & Pool Python** | `psycopg[pool,binary]`, `pgvector` | **`psycopg 3.3.6`**, `psycopg_pool`, **`pgvector 0.5.1`** (`PASS`) |
| **Database kiểm thử (`terra_ai_test`)** | Đã cài migration & chạy test | **11 bảng:** `evidence_records` (`14` dòng), `audit_log_entries` (`0` dòng), `schema_migrations` (`3` dòng), **cộng 8 bảng phụ** sót lại từ Phase 17 (`audit_adv_fb18782a` [2 rows], `audit_bench_5285c2ae` [10 rows], `audit_bench_a467cb12` [0], `audit_priv_08c9aade` [1], `audit_priv_1c9a4dca` [0], `audit_priv_475e7203` [0], `audit_priv_9f4161fc` [0], `audit_priv_b070e3b2` [1]). |
| **Database chính (`terra_ai`)** | *"Database chính"* | **TỒN TẠI NHƯNG HOÀN TOÀN TRỐNG!** Đã bật extension `vector 0.8.6` và `plpgsql 1.0`, **nhưng `TABLES: []` (`0` bảng, `0` migration được chạy lên `terra_ai`)**. |
| **Cloud SQL mục tiêu** | Tài liệu đề cập PostgreSQL 18 (ban đầu ghi nhầm Preview ở Phase 17.2.17 → đính chính GA ở 17.2.17.1) + `pgvector 0.8.5` | **MÂU THUẪN TRONG TERRAFORM:** File [deploy/terraform/staging/main.tf#L95](file:///D:/Terra_ai/deploy/terraform/staging/main.tf#L95) vẫn khai báo `database_version = "POSTGRES_15"` kèm chú thích chờ PG18 có trên regional API! Chưa deploy lên cloud (`$0.00` spend). |

> [!IMPORTANT]
> **Phát hiện quan trọng cho người vận hành mới:** Khi trỏ ứng dụng vào `terra_ai` để chạy thực tế ngoài test, bắt buộc phải chạy `SchemaMigrator(db_url).migrate()` lên database `terra_ai` trước, vì hiện tại mới chỉ có `terra_ai_test` được áp 3 file migration.

---

## 2. Schema, Bảng & Sơ đồ ERD thực tế

### 2.1. Bảng `evidence_records` ([001_initial_schema.sql](file:///D:/Terra_ai/db/migrations/001_initial_schema.sql#L4))
Lưu trữ toàn bộ bản ghi bằng chứng truy xuất (sản phẩm, quan trắc, hóa chất, hoặc tham chiếu sức khỏe):

| Cột | Kiểu dữ liệu | Ràng buộc / Mặc định | Ý nghĩa |
|---|---|---|---|
| `evidence_id` | `VARCHAR(128)` | `PRIMARY KEY` | Mã bằng chứng duy nhất |
| `source_id` | `VARCHAR(128)` | `NOT NULL` | Định danh nguồn công bố |
| `source_url` | `TEXT` | Nullable | URL nguồn gốc (được `PolicyGate` kiểm SSRF) |
| `publisher` | `VARCHAR(256)` | `NOT NULL` | Cơ quan / đơn vị ban hành (VD: Cục ATTP) |
| `entity_type` | `VARCHAR(64)` | `NOT NULL` | Miền/loại thực thể (`product_recall`, `air_quality`, v.v.) |
| `entity_id` | `VARCHAR(128)` | Nullable | Mã đối tượng mục tiêu |
| `tenant_id` | `VARCHAR(64)` | `DEFAULT 'default'` | Mã tổ chức sở hữu dữ liệu (cô lập multi-tenant) |
| `published_at` | `TIMESTAMPTZ` | Nullable | Thời gian nguồn phát hành gốc |
| `fetched_at` | `TIMESTAMPTZ` | `NOT NULL` | Thời điểm hệ thống thu thập |
| `valid_from`, `valid_to` | `TIMESTAMPTZ` | Nullable | Khoảng hiệu lực |
| `lot_or_barcode` | `VARCHAR(128)` | Nullable | Số lô hoặc mã vạch GTIN/EAN phục vụ tra cứu nhanh |
| `geo_point` | `JSONB` | Nullable | Tọa độ địa lý (`lat`, `lon`, tên trạm) |
| `raw_artifact_hash` | `VARCHAR(64)` | `NOT NULL` | SHA-256 của dữ liệu/tài liệu thô gốc |
| `extracted_fields` | `JSONB` | `DEFAULT '{}'::jsonb` | Trường trích xuất (`status`, `pm2_5`, `excerpt`, ...) |
| `confidence_components` | `JSONB` | `DEFAULT '{}'::jsonb` | Chi tiết điểm tin cậy nguồn/OCR |
| `review_status` | `VARCHAR(32)` | `NOT NULL` | Trạng thái duyệt (`raw`, `verified`, `published`, `rejected`, ...) |
| `vector_embedding` | `vector(1536)` | Nullable | Vector pgvector 1536 chiều |
| `created_at` | `TIMESTAMPTZ` | `DEFAULT CURRENT_TIMESTAMP` | Thời điểm ghi DB |

### 2.2. Bảng `audit_log_entries` ([001_initial_schema.sql](file:///D:/Terra_ai/db/migrations/001_initial_schema.sql#L76))
Sổ cái kiểm toán **chỉ được thêm (append-only)** băm dây chuyền theo thứ tự thời gian:

| Cột | Kiểu dữ liệu | Ràng buộc / Mặc định | Ý nghĩa |
|---|---|---|---|
| `sequence_number` | `BIGSERIAL` | `PRIMARY KEY` | Thứ tự đơn điệu nghiêm ngặt của sự kiện |
| `audit_id` | `VARCHAR(64)` | `UNIQUE NOT NULL` | ID salted SHA-256 (`audit-...`) tránh va chạm khi retry nhanh |
| `timestamp` | `TIMESTAMPTZ` | `NOT NULL` | Thời điểm UTC |
| `request_id` | `VARCHAR(128)` | `NOT NULL` | ID yêu cầu/execution cần truy vết |
| `component` | `VARCHAR(64)` | `NOT NULL` | Thành phần sinh log (`staging_api_verify`, `semantic_retrieval`, ...) |
| `sanitized_text` | `TEXT` | `NOT NULL` | Nội dung sự kiện **đã qua PII scrubber** |
| `redaction_count` | `INT` | `NOT NULL DEFAULT 0` | Số chuỗi PII đã bị che |
| `contains_pii` | `BOOLEAN` | `NOT NULL DEFAULT FALSE` | Có phát hiện PII trong đầu vào hay không |
| `prev_hash` | `VARCHAR(64)` | `NOT NULL` | `payload_sha256` của bản ghi ngay trước (`GENESIS_HASH` ở dòng 1) |
| `payload_sha256` | `VARCHAR(64)` | `NOT NULL` | `SHA256("{prev_hash}:{request_id}:{component}:{sanitized_text}")` |
| `metadata` | `JSONB` | `DEFAULT '{}'::jsonb` | Ngữ cảnh mở rộng (chứa `tenant_id`, `correlation_id`, `verdict`, ...) |
| `created_at` | `TIMESTAMPTZ` | `DEFAULT CURRENT_TIMESTAMP` | Timestamp PostgreSQL ghi nhận |

### 2.3. Bảng `schema_migrations` ([packages/db/migrator.py#L70](file:///D:/Terra_ai/packages/db/migrator.py#L70))
Theo dõi các migration SQL đã chạy: `version` (`PK`), `filename`, `checksum_sha256`, `applied_at`.

### 2.4. Sơ đồ ERD & Quan hệ logic (Mermaid)

```mermaid
erDiagram
    evidence_records {
        varchar evidence_id PK
        varchar source_id
        varchar publisher
        varchar entity_type
        varchar entity_id
        varchar tenant_id
        varchar lot_or_barcode
        varchar raw_artifact_hash
        jsonb extracted_fields
        varchar review_status
        vector_1536 vector_embedding
        timestamptz fetched_at
    }

    audit_log_entries {
        bigserial sequence_number PK
        varchar audit_id UK
        varchar request_id
        varchar component
        text sanitized_text
        int redaction_count
        boolean contains_pii
        varchar prev_hash
        varchar payload_sha256
        jsonb metadata
        timestamptz timestamp
    }

    schema_migrations {
        varchar version PK
        varchar filename
        varchar checksum_sha256
        timestamptz applied_at
    }

    evidence_records ||..o{ audit_log_entries : "traced loosely via metadata / request_id (no SQL FK)"
    audit_log_entries ||--o| audit_log_entries : "prev_hash -> prior payload_sha256"
```

**Lưu ý kiến trúc quan hệ:** Hai bảng `evidence_records` và `audit_log_entries` cố ý **không ràng buộc SQL Foreign Key trực tiếp** (xem [ADR-003](file:///D:/Terra_ai/architecture/architecture_decision_records/ADR-003-configuration-layering-and-audit-schema-decoupling.md)) để sổ cái audit có thể tách sang `TERRA_AUDIT_DB_URL` độc lập trong tương lai mà không làm gãy transaction ghi chứng cứ hoặc bị khóa vòng phụ thuộc khi xóa bản ghi `raw`. Liên kết truy vết thực hiện qua `request_id` và trường JSONB `metadata` (chứa `tenant_id`, `evidence_id`, `correlation_id`).

---

## 3. Indexes, Vector Storage & Triggers Bảo vệ Toàn vẹn

### 3.1. Danh sách Index đang hoạt động trên `terra_ai_test`
- **Trên `evidence_records` (7 index):**
  1. `evidence_records_pkey` (`UNIQUE BTREE` trên `evidence_id`)
  2. `idx_evidence_entity` (`BTREE` trên `(entity_type, entity_id)`)
  3. `idx_evidence_lot_barcode` (`BTREE` trên `lot_or_barcode` — phục vụ tra cứu nhanh ~0.7ms)
  4. `idx_evidence_review_status` (`BTREE` trên `review_status`)
  5. `idx_evidence_tenant` (`BTREE` trên `tenant_id`)
  6. `idx_evidence_tenant_status` (`COMPOSITE BTREE` trên `(tenant_id, review_status)` — thêm ở Migration 002)
  7. **`idx_evidence_vector_hnsw`** (`HNSW (vector_embedding vector_cosine_ops)` — thêm ở Migration 002 thay cho sequential scan)
- **Trên `audit_log_entries` (6 index):**
  - `audit_log_entries_pkey` (`sequence_number`), `audit_log_entries_audit_id_key` (`audit_id`), `idx_audit_log_entries_request_id`, `idx_audit_log_entries_component`, `idx_audit_log_entries_payload_sha256`, `idx_audit_log_entries_timestamp`. *(Migration 002 đã xóa 4 index trùng lặp legacy `idx_audit_*` để giảm chi phí ghi mỗi transaction).*

### 3.2. Triggers Chống Sửa/Xóa ở cấp PostgreSQL
1. **`trg_protect_verified_evidence` (`BEFORE UPDATE OR DELETE` trên `evidence_records`):**
   - Nếu `OLD.review_status IN ('verified', 'published')`, PostgreSQL ném ngoại lệ `SQLSTATE P0001` chặn mọi lệnh `DELETE`, hoặc lệnh `UPDATE` thay đổi `raw_artifact_hash`, `source_id`, `publisher`, `extracted_fields`, `lot_or_barcode`, `entity_type`, `entity_id`, hay hạ cấp `review_status`.
2. **`trg_prevent_audit_log_modification` (`BEFORE UPDATE OR DELETE` trên `audit_log_entries`):**
   - Chặn tuyệt đối mọi thao tác `UPDATE` hoặc `DELETE` vào sổ cái kiểm toán bất kể caller là ứng dụng hay quản trị viên chạy SQL thường.

### 3.3. Row-Level Security (RLS) & Những điểm cần chú ý kỹ thuật
Migration [003_tenant_rls_policies.sql](file:///D:/Terra_ai/db/migrations/003_tenant_rls_policies.sql) bật RLS trên `evidence_records`:
```sql
current_setting('app.current_tenant', true) = '' OR tenant_id = current_setting('app.current_tenant', true) OR tenant_id IN ('public', 'default') OR tenant_id IS NULL
```
**Ba chi tiết cực kỳ quan trọng khi thẩm định RLS thực tế:**
1. **`ENABLE ROW LEVEL SECURITY` không kèm `FORCE ROW LEVEL SECURITY`** (kết quả introspection: `relrowsecurity=True, relforcerowsecurity=False`). Khi chạy bằng user chủ sở hữu bảng (như `postgres`), PostgreSQL mặc định **bỏ qua RLS**! Trên ứng dụng thật, bảo mật tenant đang dựa song song vào mệnh đề `WHERE (tenant_id = %s ...)` viết tay trong `PostgresEvidenceRepository` + cần tạo DB runtime role non-owner khi lên production.
2. **Độ vênh mặc định `'default'` vs `'tenant_default'`:** Cột SQL mặc định `DEFAULT 'default'`, nhưng `SecurityMiddleware` tại [apps/staging_app.py#L283](file:///D:/Terra_ai/apps/staging_app.py#L283) gán `"tenant_default"` nếu client không gửi header `X-Tenant-ID`. Vì policy cho phép `tenant_id IN ('public', 'default')`, dữ liệu mang `'default'` được đọc chéo giữa các tenant như dữ liệu công khai dùng chung.
3. **`audit_log_entries` không có cột `tenant_id` và không bật RLS (`relrowsecurity=False`):** Mã tenant nằm trong cột JSONB `metadata["tenant_id"]`.

---

## 4. Migrations, Connection Pooling, Transaction & Query Optimization

- **Migrations (`SchemaMigrator` tại [packages/db/migrator.py](file:///D:/Terra_ai/packages/db/migrator.py)):**
  - Chiếm khóa `pg_advisory_lock(99812345)`, đọc các file `.sql` theo thứ tự số `001_`, `002_`, `003_`, kiểm tra băm SHA-256 chống chỉnh sửa file migration cũ, thực thi mỗi file trong `conn.transaction()` nguyên tử.
- **Connection Pooling:**
  - **Evidence Pool (`PostgresConnectionPoolManager`):** Chia sẻ pool theo khóa `db_url`, mặc định `pool_min_size=2`, `pool_max_size=10` (`5` trong cấu hình Staging Cloud Run), tự gọi `register_vector` trên mọi kết nối pool.
  - **Audit Pool (`PostgresAuditBackend`):** Có pool riêng, mặc định `use_pool=True` từ Phase 17.2.18 (giúp giảm độ trễ ghi audit từ ~71.4 ms unpooled xuống ~1.14 ms P50).
  - **Ngân sách kết nối (Connection Budget):** `Dockerfile` chạy `uvicorn --workers 2`, mỗi worker có 2 pool × `DB_POOL_MAX=5` = tối đa `20 connections/container`. Với `max_scale=10` trên Cloud Run, tổng kết nối tối đa là `200`, an toàn dưới mức `max_connections=500` của Cloud SQL `db-custom-2-7680` (hoặc `100` nếu cấu hình flag siết chặt, khi đó bắt buộc dùng PgBouncer transaction-mode!).
- **Quản lý Transaction & Khoá đồng thời:**
  - `PostgresEvidenceRepository.save()` và `.delete()` giữ `pg_advisory_xact_lock(hashtext('evidence:' || %s))` + `SELECT ... FOR UPDATE` trước khi kiểm tra xung đột ghi đè (`EvidenceOverwriteError` / `EvidenceConflictError`).
  - `PostgresAuditBackend.append_event()` dùng `pg_advisory_xact_lock(88812345)` để bảo đảm tính toàn vẹn dây chuyền hash dưới tải đồng thời 18+ threads (`test_database_excellence_phase18.py`).
- **Tối ưu hóa & Dung lượng Vector:**
  - Mỗi vector 1536 chiều `float32` tốn $1536 \times 4 = 6,144\text{ bytes}$. Với 10.000 bản ghi: ~61.4 MB dữ liệu thô + ~92.2 MB đồ thị HNSW (`~153.6 MB`). Tài liệu hiệu chỉnh khuyến nghị `maintenance_work_mem=512MB`, `work_mem=32MB`, `hnsw.ef_search=64`.
- **Xác thực dữ liệu (Data Validation):**
  - Mọi tên bảng động (cho bảng test audit) đi qua `validate_sql_identifier()` (`^[a-zA-Z_][a-zA-Z0-9_]{0,62}$`) trước khi nội suy DDL, còn giá trị dữ liệu 100% dùng parameterized query `%s`. Dữ liệu vào luôn kiểm bằng Pydantic v2 `extra="forbid"` và `validate_review_status_transition()`.

---

## 5. Backup, Restore & Disaster Recovery (`scripts/backup_db.py`, `restore_db.py`)

- **Cơ chế Backup ([scripts/backup_db.py](file:///D:/Terra_ai/scripts/backup_db.py)):**
  - Chỉ cho phép dump `terra_ai` và `terra_ai_test` (`ALLOWED_DATABASES`), truyền mật khẩu qua biến môi trường tiến trình cô lập (tuyệt đối không đưa lên tham số dòng lệnh CLI để tránh lộ qua `ps`), kiểm tra dung lượng đĩa tối thiểu `100 MB`, xuất file tạm trước khi publish thành định dạng `-Fc` (custom archive) kèm `.manifest.json` chứa **SHA-256 checksum**.
- **Cơ chế Restore an toàn ([scripts/restore_db.py](file:///D:/Terra_ai/scripts/restore_db.py)):**
  - Mặc định chạy chế độ **dry-run (chỉ verify SHA-256 + `pg_restore --list`)**; muốn ghi DB thật bắt buộc truyền `--confirm-restore` vào một DB phục hồi riêng biệt.
  - **Cấm tuyệt đối ghi đè vào production/system DB (`PROHIBITED_DATABASES = {"terra_ai", "learnx_ai", "postgres"}`).**
  - *Bằng chứng thực địa:* Đã kiểm chứng drill restore cục bộ ở Phase 18 (`RTO = 0.79s`, `RPO = 0`, mất 0 dữ liệu, chuỗi audit khớp). Trong thư mục [backups/](file:///D:/Terra_ai/backups/) có sẵn bản snapshot mẫu `terra_ai_test_20261025_103912Z_f8277c0d.dump`.
- **Lưu ý tài liệu lỗi thời:** File [docs/security/phase13_disaster_recovery.md#L60](file:///D:/Terra_ai/docs/security/phase13_disaster_recovery.md#L60) có nhắc chạy lệnh `scripts/verify_dr_recovery.py`, nhưng file này **không tồn tại** trong repository; công cụ thực tế cần dùng là `scripts/restore_db.py` (kèm bài test DR trong `tests/test_backup_restore.py` và `tests/security/test_phase14_enterprise_security.py`).
