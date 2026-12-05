# HƯỚNG DẪN KIẾN TRÚC HỆ THỐNG TOÀN DIỆN TERRA AI

Tài liệu này giải thích kiến trúc của Terra AI từ góc nhìn thiết kế phần mềm thực tế, phân tích đầy đủ **10 khía cạnh cốt lõi** và cung cấp **7 sơ đồ Mermaid bắt buộc** được đối chiếu trực tiếp từ mã nguồn.

---

## 1. Kiến trúc tổng thể & Các Layer trong hệ thống

Terra AI tuân thủ kiến trúc **Phân tầng một chiều nghiêm ngặt (Strict Unidirectional Layered Architecture)** để ngăn chặn *circular imports* và *upward layer inversion* (được kiểm chứng trong [dependency_graph.md](file:///D:/Terra_ai/architecture/dependency_graph.md)):

1. **Layer 1 — Substrate Contract & Config (`packages/config`, `packages/schemas`)**:
   - Chỉ phụ thuộc thư viện chuẩn Python và `pydantic`.
   - Mọi schema truyền thông giữa các agent/service đều áp `ConfigDict(extra="forbid")` để chặn *payload smuggling* hoặc trường lạ từ LLM.
2. **Layer 2 — Infrastructure Substrates (`packages/observability`, `packages/security`, `packages/audit`, `packages/providers`, `packages/prompts`, `packages/memory`, `packages/db`)**:
   - Cung cấp dịch vụ nền: log JSON che mật khẩu, metrics RAM, mã hóa AEAD AES-256-GCM + KMS + IAM, phòng thủ SSRF, chuỗi băm audit ledger, kết nối LLM cục bộ Ollama (`deepseek-r1:8b`), bộ nhớ cách ly `WORKING`/`QUARANTINE`/`VERIFIED`.
   - Bị cấm tuyệt đối import ngược lên `services/` hay `apps/`.
3. **Layer 3 — Domain Capabilities & Verification Services (`services/*`)**:
   - Gồm `services/retrieval` (PostgreSQL `pgvector`, Hybrid BM25 + RRF, Adaptive Selector), `services/verifier` (`PolicyGateEngine`, `IndependentVerifier`), `services/vision` (Ingestion, Tesseract OCR, Calibration), `services/reasoning` (tương quan đa miền) và `services/exposure` (tính liều & *Hazard Quotient*).
4. **Layer 4 — Orchestration & Multi-Agent (`packages/orchestrator`, `packages/agents`)**:
   - Điều phối lập luận có cấu trúc (`DeepSeekReasoningEngine`, `TaskDecomposer`, `IntelligentToolSelector`, `TaskExecutionEngine`), hệ Multi-Agent (`SupervisorAgent` + 4 domain agents + `CriticAgent` + `GroundedSynthesizer`), phục hồi lỗi & lập lại kế hoạch.
5. **Layer 5 — API Application Boundary (`apps/staging_app.py`)**:
   - Khởi tạo *connection pools* và singleton provider lúc khởi động (`lifespan`), dựng `SecurityMiddleware` và mở 6 HTTP routes trên Uvicorn/Starlette.

### Sơ đồ 1: High-Level Architecture

```mermaid
flowchart TB
    Client["Client / Thanh tra / He thong ngoai"] -->|"HTTPS / JSON + X-API-Key + X-Tenant-ID"| App["apps/staging_app.py<br/>SecurityMiddleware + Starlette ASGI"]

    subgraph Orchestration["Tang dieu phoi (Orchestration & Agents)"]
        VerifyFlow["AdaptiveReasoningEngine<br/>(/api/v1/verify)"]
        ReasonFlow["DeepSeekReasoningEngine<br/>(/api/v1/reason)"]
        Agents["Multi-Agent Swarm<br/>Supervisor, 4 Domain Agents, Critic, Synthesizer"]
    end

    App --> VerifyFlow
    App --> ReasonFlow
    VerifyFlow -.-> Agents
    ReasonFlow --> Tools["ToolRegistry (8 Allowlisted Tools)"]

    subgraph Services["Tang dich vu nghiep vu (services/*)"]
        RAG["Adaptive / Hybrid Retrieval<br/>(BM25 + pgvector HNSW + RRF)"]
        CrossExp["Cross-Domain & Exposure Engines<br/>(Dose / HQ / Temporal-Spatial)"]
        Vision["Vision / OCR Pipeline<br/>(SafeImageValidator + Tesseract)"]
        Gate["PolicyGateEngine & IndependentVerifier<br/>(Supremacy Gate)"]
    end

    Tools --> RAG
    Tools --> CrossExp
    Tools --> Vision
    VerifyFlow --> RAG
    VerifyFlow --> Gate
    ReasonFlow --> Gate

    subgraph Substrates["Tang ha tang & An toan"]
        Ollama["OllamaProvider + ResourceManager<br/>(127.0.0.1:11434 - deepseek-r1:8b)"]
        Sec["Security (IAM, AES-GCM, KMS, SSRF)"]
        Mem["GroundedKnowledgeMemory<br/>(WORKING / QUARANTINE / VERIFIED)"]
        Audit["PrivacyAuditLogger + PostgresAuditBackend<br/>(PII Scrub + SHA-256 Chain)"]
    end

    ReasonFlow <--> Ollama
    VerifyFlow -.-> Ollama
    Tools --> Sec
    ReasonFlow --> Mem
    Gate --> Sec
    App -->|"Fail-Closed Synchronous Commit"| Audit

    subgraph Storage["Tang luu tru PostgreSQL 18.6"]
        PG[("PostgreSQL + pgvector 0.8.6<br/>evidence_records + audit_log_entries")]
    end

    RAG <--> PG
    Audit --> PG
```

**Giải thích sơ đồ High-Level Architecture:** Mọi request từ bên ngoài đều phải đi qua lớp `SecurityMiddleware` trước khi chạm tới một trong hai động cơ điều phối (`/api/v1/verify` dùng `AdaptiveReasoningEngine` tối ưu tốc độ tra cứu lô hàng, hoặc `/api/v1/reason` dùng `DeepSeekReasoningEngine` lập luận phức tạp Phase 19.11). Các engine chỉ được gọi 8 tool trong danh sách cho phép; đầu ra cuối cùng phải vượt qua cổng xác định `PolicyGateEngine` và ghi thành công vào `audit_log_entries` trước khi trả `HTTP 200`.

---

## 2. Kiến trúc thành phần & Phối hợp giữa các Module

### Sơ đồ 2: Component Architecture

```mermaid
flowchart LR
    subgraph Boundary["apps/staging_app.py"]
        SM["SecurityMiddleware"]
        EP1["verify_endpoint"]
        EP2["reason_endpoint"]
        HP["/health/live, /ready, /llm, /metrics"]
    end

    subgraph CentralRuntime["Singletons & Pools (app_state)"]
        CMM["CentralModelManager<br/>(1 OllamaProvider)"]
        PRepo["PostgresEvidenceRepository<br/>(Shared ConnectionPool)"]
        PAudit["PostgresAuditBackend<br/>(Dedicated ConnectionPool)"]
        PGate["PolicyGateEngine"]
    end

    subgraph Phase19_11["Phase 19.11 Structured Engine"]
        TD["TaskDecomposer + PlanValidator"]
        ITS["IntelligentToolSelector"]
        FC["FailureClassifier + AdaptiveReplanner"]
        EVE["EvidenceVerificationEngine"]
        OQC["OutputQualityController"]
        LC["LanguageController"]
    end

    SM --> EP1 & EP2
    EP1 --> ARE["AdaptiveReasoningEngine"] --> PRepo & PGate & CMM
    EP2 --> DS["DeepSeekReasoningEngine"] --> TD & ITS & FC & EVE & OQC & LC & CMM
    EP1 & EP2 --> PAudit
    HP --> PAudit & PRepo & CMM
```

**Giải thích sơ đồ Component Architecture:** Khác với thiết kế ban đầu nơi từng agent tạo kết nối LLM riêng lẻ, từ Phase 19.10–19.11 hàm `lifespan()` trong `apps/staging_app.py` quản lý tập trung các singleton (`CentralModelManager`, `PostgresEvidenceRepository`, `PostgresAuditBackend`, `PolicyGateEngine`). Điều này bảo đảm tất cả luồng dùng chung một `OllamaResourceManager` (không tranh chấp 4 GB VRAM) và hai connection pool có kích thước giới hạn rõ ràng (`DB_POOL_MAX`).

---

## 3. Luồng dữ liệu & Vòng đời một Request HTTP

### Sơ đồ 3: Data Flow (Từ Input đến Output đã kiểm duyệt)

```mermaid
flowchart LR
    RawInput["Raw Query / Metadata / Tenant"] -->|"1. Auth, 10MB cap, Regex Tenant"| Norm["QueryNormalizer<br/>(Extract Lot, GTIN, CAS, Negation, Domains)"]
    Norm -->|"2. Strategy / DAG Plan"| Ret["Retrieval & Tools<br/>(Exact B-Tree / BM25 / Vector / Exposure / OCR)"]
    Ret -->|"3. Wrap untrusted web/OCR data"| MemW["WORKING Memory<br/>(Untrusted CoT & Drafts)"]
    Ret -->|"4. EvidenceRecord[]"| LLM["Local Ollama deepseek-r1:8b<br/>(Strip <think> + Enforce VI/EN)"]
    LLM -->|"5. Candidate Draft"| Verif["EvidenceVerificationEngine<br/>+ CriticAgent + PolicyGateEngine"]
    Verif -->|"VERIFIED & can_publish=True"| Pub["Build 5-Section Report / JSON<br/>+ Quarantine/Publish Audit"]
    Verif -->|"UNVERIFIED / CONFLICT / INSUFFICIENT"| SafeFail["Principled Abstention / Refusal<br/>(can_publish=False)"]
    Pub & SafeFail --> AuditCommit["PrivacyAuditLogger (Redact PII + Prev Hash)"] -->|"COMMIT OK"| ClientOut["HTTP 200 Response + X-Correlation-ID"]
    AuditCommit -->|"DB Error"| Http503["HTTP 503 Fail Closed (Response Withheld)"]
```

**Giải thích sơ đồ Data Flow:** Dữ liệu thô từ người dùng, web ngoài hoặc OCR được phân loại rõ vùng tin cậy. Kết quả trung gian từ web/tool được bọc thẻ `<untrusted_tool_data>` trước khi đưa vào prompt LLM để chống prompt injection; dữ liệu suy luận CoT `<think>` bị cắt bỏ ở `OllamaResponseParser` và chỉ lưu vào vùng `WORKING` của `GroundedKnowledgeMemory`. Điểm mấu chốt: **ngay cả khi bước ghi audit thất bại sau khi tính toán xong, hệ thống thu hồi câu trả lời và trả HTTP 503.**

### Sơ đồ 4: Request Lifecycle (`POST /api/v1/verify` & `POST /api/v1/reason`)

```mermaid
sequenceDiagram
    autonumber
    participant C as Client
    participant MW as SecurityMiddleware
    participant API as Endpoint (/verify or /reason)
    participant TH as anyio Thread Worker
    participant AI as Reasoning Engine + Ollama
    participant DB as PostgreSQL 18.6

    C->>MW: POST JSON + X-API-Key + X-Tenant-ID
    MW->>MW: Gan X-Correlation-ID (ContextVar)
    MW->>MW: Kiem tra Content-Length & raw body <= 10 MB
    MW->>MW: hmac.compare_digest(api_key) & TENANT_KEY_BINDINGS
    alt Auth hoac Tenant sai
        MW-->>C: HTTP 401 / 403 / 400
    else Hop le
        MW->>API: Chuyen tiep + request.state.tenant_id
        API->>API: Parse JSON dict & validate truong 'query'
        API->>TH: anyio.to_thread.run_sync(...)
        TH->>AI: Thuc thi lap luan & thu thap bang chung
        AI->>DB: Truy van evidence_records (loc tenant_id)
        DB-->>AI: EvidenceRecord[]
        AI-->>TH: Ket qua + VerificationState
        TH-->>API: Tra ve ASGI thread
        API->>DB: audit_logger.record_event() (PII scrub + pg_advisory_xact_lock + SHA-256)
        alt Audit thanh cong
            DB-->>API: Committed sequence_number
            API-->>C: HTTP 200 + JSON + X-Correlation-ID
        else Audit that bai
            DB-->>API: AuditPersistenceError
            API-->>C: HTTP 503 Fail Closed
        end
    end
```

**Giải thích sơ đồ Request Lifecycle:** Vì driver `psycopg` (pool sync), `OllamaProvider.generate()` và các bước tính toán CPU/regex đều đồng bộ, `apps/staging_app.py` dùng `await anyio.to_thread.run_sync(...)` để đẩy công việc nặng sang worker thread, giữ cho event loop Starlette không bị treo khi phục vụ `/health/live`.

---

## 4. Quy trình xử lý AI bên trong (`DeepSeekReasoningEngine.solve`)

### Sơ đồ 5: AI Processing Pipeline (Phase 19.10–19.11)

```mermaid
flowchart TB
    Start(["solve(query, tenant_id, roles, use_llm)"]) --> Lang["1. LanguageController<br/>Chot target_language (mac dinh 'vi' hoac 'en')"]
    Lang --> Cache{"2. IntermediateResultCache<br/>Hit & allowlisted?"}
    Cache -->|Hit| ReturnCached["Tra ket qua cached (llm_calls=0, cost=$0)"]
    Cache -->|Miss| Decomp["3. TaskDecomposer + PlanValidator<br/>Kiem tra risk/impossible, chon DAG subtasks & Kahn cycle check"]
    Decomp -->|BLOCKED / CLARIFICATION| EarlyExit["Dung som (can_publish=False, abstain)"]
    Decomp -->|VALID PLAN| ToolExec["4. Vong lap thuc thi Subtasks<br/>IntelligentToolSelector -> PolicyGate.check_action_policy"]
    ToolExec -->|Tool loi| Recovery["FailureClassifier -> Retry / AdaptiveReplanner<br/>(vd rag_retrieval -> hybrid_retrieval)"]
    Recovery --> ToolExec
    ToolExec -->|Evidence gathered| EvGate{"use_llm=True & Ollama OK?"}
    EvGate -->|Yes| CallOllama["5. Goi OllamaProvider (/api/chat)<br/>Queue FIFO (max=1) + num_ctx=4096 + cat <think>"]
    CallOllama -->|Down / Timeout| FallbackEv["Bao toan evidence da lay; danh dau UNVERIFIED partial"]
    EvGate -->|No| DetDraft["Tao draft xac dinh tu Evidence"]
    CallOllama --> LangCtrl["6. OutputQualityController + LanguageController<br/>Check CJK/tu nhien (toi da 1-2 lan rewrite)"]
    DetDraft & LangCtrl & FallbackEv --> EvVerif["7. EvidenceVerificationEngine<br/>Kiem Math(dose/HQ), QCVN, OCR 0/O, Conflict, Freshness"]
    EvVerif --> SectionBuild["8. Dong goi 5-Section Report + AuditableReasoningArtifact<br/>Luu trace vao WORKING memory"]
```

**Giải thích sơ đồ AI Processing Pipeline:** Hệ thống tách hoàn toàn khâu *lập kế hoạch cấu trúc* (`TaskDecomposer`), *chọn/chặn quyền tool* (`IntelligentToolSelector`), *gọi mô hình cục bộ có hàng đợi bảo vệ VRAM* (`OllamaProvider`) và *kiểm chứng toán học/chứng cứ độc lập* (`EvidenceVerificationEngine`). Nếu kết quả sinh ra có chữ CJK hoặc vượt ngân sách `<think>`, hệ thống có cơ chế sửa cục bộ có giới hạn (`max_language_retries=2`), nếu Ollama sập giữa chừng sẽ thu hồi trạng thái `UNVERIFIED` chứ không bịa câu trả lời thành công.

---

## 5. Kiến trúc tương tác Cơ sở dữ liệu & Triển khai

### Sơ đồ 6: Database Interaction Architecture

```mermaid
flowchart TB
    Worker["Uvicorn Worker (1..2)"] --> Pool1["Evidence ConnectionPool<br/>(PostgresConnectionPoolManager, max=DB_POOL_MAX)"]
    Worker --> Pool2["Audit ConnectionPool<br/>(PostgresAuditBackend, max=DB_POOL_MAX)"]

    Pool1 -->|"register_vector() + Parameterized SQL"| EvTbl[("evidence_records<br/>1536-dim HNSW + Composite Tenant Index")]
    Pool2 -->|"pg_advisory_xact_lock(88812345)"| AudTbl[("audit_log_entries<br/>BIGSERIAL Append-Only Hash Chain")]

    EvTbl --> Trg1["Trigger: trg_protect_verified_evidence<br/>Chan UPDATE/DELETE neu verified/published (P0001)"]
    EvTbl --> RLS1["RLS: tenant_isolation_evidence<br/>(Kiem theo app.current_tenant khi duoc set)"]
    AudTbl --> Trg2["Trigger: trg_prevent_audit_log_modification<br/>Cam tuyet doi moi UPDATE/DELETE"]
    Mig["SchemaMigrator (packages/db/migrator.py)<br/>pg_advisory_lock(99812345)"] --> MigTbl[("schema_migrations<br/>SHA-256 Drift Detection")]
```

**Giải thích sơ đồ Database Interaction:** Mỗi Uvicorn worker giữ tối đa 2 connection pool độc lập (1 cho truy vấn/ghi `evidence_records`, 1 cho ghi chuỗi kiểm toán `audit_log_entries`). Khi ghi audit, `pg_advisory_xact_lock(88812345)` ép các kết nối đồng thời xếp hàng tuần tự để đọc `prev_hash` mới nhất và tính `payload_sha256` tiếp theo không bị đứt chuỗi hoặc trùng `sequence_number`.

### Sơ đồ 7: Deployment Architecture (Hiện trạng Local vs Mục tiêu GCP Staging)

```mermaid
flowchart LR
    subgraph LocalEnv["Moi truong Local Hien Tai (Da kiem chung)"]
        PyApp["staging_app.py (Uvicorn 127.0.0.1:8001)"] --> LocalOl["Ollama 0.40.21 (127.0.0.1:11434)<br/>deepseek-r1:8b (43% GPU P2000 / 57% CPU)"]
        PyApp --> LocalPG[("PostgreSQL 18.6 (127.0.0.1:2402)<br/>terra_ai_test (populated) / terra_ai (empty)")]
        PyApp --> LocalTess["Tesseract OCR 5.4 (eng, vie, osd)"]
    end

    subgraph CloudTarget["Kien truc Cloud Target (deploy/terraform/staging - CHUA TRIEN KHAI / $0.00)"]
        CR["Cloud Run v2 (asia-southeast1)<br/>minScale=1, maxScale=10, 2 workers"] -->|"VPC Access Connector<br/>PRIVATE_RANGES_ONLY"| CSQL[("Cloud SQL PostgreSQL<br/>(main.tf ghi POSTGRES_15; Spec nham PG18 + pgvector 0.8.5)")]
        SM["Google Secret Manager<br/>DB_URL, API_KEYS, GEMINI_API_KEY (cu)"] -.-> CR
        CR -.-> Note["Luu y: Cloud staging chua co GPU/Ollama node;<br/>deploy YAML van dang tro GEMINI_API_KEY"]
    end
```

**Giải thích sơ đồ Deployment Architecture:** Hiện tại hệ thống chạy đầy đủ ở **môi trường Local Windows** với sự phối hợp giữa Python 3.14 ASGI, Ollama `deepseek-r1:8b`, PostgreSQL 18.6 (`pgvector 0.8.6`) và Tesseract OCR `vie`. Trong khi đó, cụm **GCP Staging** mới tồn tại dưới dạng đặc tả (`deploy/staging_service.yaml`, `deploy/terraform/staging/main.tf`, `cloudbuild.yaml`) chưa được thực thi do chính sách `$0.00` — và đang tồn tại độ lệch phiên bản/cấu hình cần đồng bộ trước khi đẩy lên cloud (chi tiết ở `DEPLOYMENT_OPERATIONS_GUIDE.md`).

---

## 6. Cơ chế xử lý lỗi, Quản lý trạng thái, Concurrency, Điểm nghẽn & Lỗi dây chuyền

1. **Cách xử lý lỗi (Error Handling):**
   - Nguyên tắc **Fail-Closed toàn cục**: Ngoại lệ không mong muốn trong `PolicyGateEngine`, `IndependentVerifier`, `CrossDomainAccessGuard` hay `PostgresAuditBackend` đều chuyển thành trạng thái chặn xuất bản (`BLOCK` / `REJECTED_PRIVACY`) hoặc `HTTP 503`.
   - Khi Ollama sập, timeout hoặc trả về output hỏng: `FailureClassifier` phân loại cụ thể (`OLLAMA_UNAVAILABLE`, `MODEL_TIMEOUT`, `INVALID_MODEL_OUTPUT`), `DeepSeekReasoningEngine` thu hồi trả `status="partial"`, `verification_state="UNVERIFIED"`, giữ nguyên chứng cứ đã truy xuất được chứ không bịa đáp án.
2. **Cơ chế quản lý trạng thái (State Management):**
   - HTTP API **Stateless giữa các request**, chỉ lưu singleton & pool dùng chung trong `app_state`.
   - Trạng thái mỗi phiên chạy agent/kế hoạch nằm gọn trong `AgentExecutionContext`, `StructuredTaskPlan` (`StepStatus`, `PlanStatus`), và vùng `WORKING` của `GroundedKnowledgeMemory`. Trạng thái bền vững nằm trong PostgreSQL (`evidence_records`, `audit_log_entries`, `schema_migrations`).
   - Lưu ý đặc biệt: `MetricsRegistry`, `CircuitBreaker`, `IntermediateResultCache` và `OllamaResourceManager` là **per-process memory**, nên khi chạy `uvicorn --workers 2` mỗi worker sẽ có một bản sao riêng trong RAM.
3. **Cơ chế xử lý đồng thời (Concurrency Control):**
   - Tầng HTTP dùng ASGI async + `anyio.to_thread.run_sync`.
   - Tầng DAG `TaskExecutionEngine` dùng `ThreadPoolExecutor` (tối đa 16 workers) bảo vệ cập nhật đồ thị bằng `_plan_lock`.
   - Tầng Ollama cục bộ **cố ý giới hạn `max_concurrency=1`** qua Semaphore + hàng đợi FIFO (`max_queue_size=8`) để tránh hai tiến trình cùng lúc cấp phát KV-cache làm tràn 4 GB VRAM của Quadro P2000.
   - Tầng PostgreSQL dùng `pg_advisory_xact_lock(88812345)` để tuần tự hóa chuỗi băm audit, và `pg_advisory_xact_lock(hashtext('evidence:' || id))` khi ghi/cập nhật `evidence_records`.
4. **Các điểm nghẽn hiệu năng thực tế (Bottlenecks):**
   - **Bottleneck #1 (Lớn nhất — suy luận LLM cục bộ):** Hybrid CPU/GPU trên Quadro P2000 chỉ đạt `1.20–1.58 tokens/s`, khiến 1 truy vấn DeepSeek thực tốn ~45–137 giây (chi tiết trong `PERFORMANCE_BENCHMARK_GUIDE.md`).
   - **Bottleneck #2 (Ghi Audit tuần tự):** Do khóa toàn cục `pg_advisory_xact_lock(88812345)` cho cả bảng `audit_log_entries`, tốc độ ghi tối đa bị chặn bởi độ trễ commit giao dịch đơn (~500–850 writes/s cho 1 DB).
   - **Bottleneck #3 (Quỹ kết nối DB khi scale container):** Nếu tăng `--workers` hoặc `DB_POOL_MAX` mà không tính toán lại, `workers × 2 pools × pool_max × instances` dễ chạm ngưỡng `max_connections` của Cloud SQL nếu không có PgBouncer.
5. **Các điểm có thể gây lỗi dây chuyền (Cascading Failures):**
   - **Lỗi mất kết nối DB Audit → Tê liệt toàn bộ API `/verify` và `/reason` (`HTTP 503`)**: Thiết kế cố ý để tuân thủ 21 CFR Part 11 (không cho phép hoạt động âm thầm khi mất nhật ký).
   - **Bùng nổ `num_ctx` trên Ollama**: Nếu tăng `OLLAMA_NUM_CTX` từ `4096` lên `32768`, bộ nhớ mô hình phình từ `6.0 GB` lên `10.0 GB+` khiến swap RAM, treo/timeout hàng loạt; vì thế `OllamaResourceManager` tự động hạ `num_ctx` xuống `3072` hoặc `2048` khi RAM trống xuống dưới ngưỡng an toàn và mở `CircuitBreaker` sau 3 lỗi liên tiếp.
   - **Sai lệch `tenant_id` mặc định**: Middleware gán `"tenant_default"` khi thiếu header, còn SQL migration `001` gán `'default'` — nếu không cẩn thận khi nối dữ liệu hoặc bật role không phải superuser với RLS `003`, các bản ghi `'default'` vẫn đọc chung được bởi mọi tenant khác (vì policy cho phép `tenant_id IN ('public', 'default') OR NULL`).
