# NHẬT KÝ TỔNG HỢP TIẾN TRÌNH KỸ THUẬT — TERRA AI / TERRA TRACE

**Kho mã nguồn (Git Root & Thư mục dự án hợp nhất):** `D:\Terra_ai` *(đã hợp nhất từ `terra-trace/` lên trực tiếp `D:\Terra_ai` ngày `2026-12-04`)*  
**Nhánh hiện tại:** `main`  
**Protected Baseline Commit:** `363e99b27102d5a142a8241d2dc8033d59778b60` (`2026-10-20`)  
**HEAD hiện tại:** `ba2e223058bf5be705ae2fc2acc6827aec9d32f5` (`2026-11-24`, giữ nguyên không tự ý commit/push)  
**Ngày tổng hợp nhật ký:** `2026-12-04`  
**Tổng trạng thái kiểm thử sau chỉnh sửa cuối (Phase 19.11):** **`1,165 passed, 0 failed, 0 skipped`** (`1,154` offline/DB/security + `2` live Ollama Phase 19.11 + `9` live Ollama Phase 19.10)

> [!NOTE]
> Nhật ký này tổng hợp trung thực toàn bộ các giai đoạn (`Phase 0/Baseline` → `Phase 19.11`) dựa trực tiếp trên các báo cáo lưu tại [docs/ai/](file:///D:/Terra_ai/docs/ai/), [reports/](file:///D:/Terra_ai/reports/) và bộ artifact lưu trữ của dự án — phân tách rạch ròi giữa kết quả **đã thực thi cục bộ** và các hạng mục **đang bị chặn bởi công cụ/tài nguyên ngoài hoặc thiếu dữ liệu ảnh thật**.

---

## I. BỨC TRANH TOÀN CẢNH & ĐÀ TĂNG TRƯỞNG KIỂM THỬ

Từ một nền tảng kiểm chứng thu hồi sản phẩm quy mô nhỏ (`56` ca kiểm thử ban đầu vào ngày `2026-10-20`), Terra Trace đã trải qua **hơn 50 đợt nâng cấp, kiểm toán độc lập và siết chặt bảo mật**, phát triển thành nền tảng Compound AI đa miền (Sản phẩm, Môi trường, Độc chất học/Hóa chất, Y tế tổng hợp) tích hợp LLM cục bộ (`deepseek-r1:8b` qua Ollama):

| Mốc thời gian | Giai đoạn tiêu biểu | Số Test Pytest Passed | Benchmark / Kết quả chính | Trạng thái / Phán quyết |
|---|---|---:|---|---|
| `2026-10-20` | Baseline → Phase 2 → Phase 3 → Phase 4 | `56` → `74` → `115` → `138` | Vá `PolicyGateEngine` tiếng Việt; kiểm toán 12 hạng mục bảo mật/SSRF/PG; xử lý auth DB cổng `2402` | `CONDITIONAL` (Stage 6 thiếu ảnh) |
| `2026-10-20` – `10-25` | Phase 5–8.5B | `156` → `210` → `224` → `242` → `258` | Xây dựng OCR `CER/WER`, DB thực tế Postgres/pgvector, DAG Executor, Benchmark `20/20`, cài Tesseract + tiếng Việt | `OCR_RUNTIME_AND_VIETNAMESE_VERIFIED` (`Stage 6 BLOCKED [NO_IMAGES]`) |
| `2026-10-25` – `10-31` | Phase 9A–9K, 10, 11A–11C, 12B–12E | `269` → `416` → `459` → `531+` | Backup/Restore DB; Audit Trigger bất biến; chống ghi đè `VERIFIED`; `30/30` Benchmark Phase 10; Dual-Tier Verification; đa miền `12B–12E` | `PASS` / `CONDITIONAL RELEASE CERTIFIED` |
| `2026-11-07` – `11-18` | Phase 12E.1–12E.2, Phase 13–14.3 | `547` → `592` → `616` → `643` | Phục hồi 5 lỗi hồi quy; thay cipher tùy biến bằng **AES-256-GCM + KMS**; DR **RTO = 113.32 ms, RPO = 0.0h** | `CONDITIONAL GO` (An toàn cho dữ liệu scoped/PHI cấu hình chuẩn) |
| `2026-11-18` – `11-23` | Phase 15, 16–16.5, 17–17.7 | `679` → `810` → `930` → `1,017` → `1,106` | Kiến trúc Multi-Agent (`packages/agents/`); sửa short-circuit `0.328ms`; `psycopg_pool` giảm 98.5%–99% độ trễ DB; External Audit Anchoring & tách quyền DB | `CATEGORY B — CONDITIONALLY VERIFIED` (Gemini API key cố ý để trống) |
| `2026-11-24` – `11-25` | Phase 17.8–17.15, Phase 18, Phase 19.0–19.9 | `1,106` → `1,113` → `1,126` | Khóa hash `requirements.lock` + `Dockerfile`; hiện đại hóa Phase 18; chuẩn hóa ranh giới Git `D:\Terra_ai`, `cloudbuild.yaml`, CI workflow & dọn 9 staged rác | `LOCAL VERIFIED / HOLD FOR EXTERNAL GATES` |
| `2026-12-01` – `12-04` | **Phase 19.10 & Phase 19.11** | **`1,148` → `1,165`** | Tích hợp **`deepseek-r1:8b` qua Ollama** (`$0` cloud); nâng cấp DAG Decomposition, Tool Selector, Failure Replanning, Evidence Verifier, QC & Cache | **`VERIFIED` (`1,154` offline + `11` live Ollama PASS)** |

---

## II. NHẬT KÝ CHI TIẾT THEO TỪNG CHẶNG ĐƯỜNG

### Chặng 1: Thiết lập Nền tảng, Bảo mật Ban đầu & Release Gate (2026-10-20 — Baseline, Phase 2, 3, 4)
- **Production Readiness Audit (Baseline):** Khảo sát từ mức `56` tests lên `74` tests (`0.84s`), neo chuẩn commit `363e99b27102d5a142a8241d2dc8033d59778b60`. Tài liệu: [production-readiness-audit.md](file:///D:/Terra_ai/docs/ai/production-readiness-audit.md).
- **Phase 2:** Mở rộng lên `115/115` tests (`~0.99s`). Phát hiện và vá lỗ hổng nghiêm trọng trong `PolicyGateEngine` khi các từ khóa khẳng định thu hồi bằng tiếng Việt (`"thu hồi"`, `"bị thu hồi"`) bị bỏ qua. Tài liệu: [phase2-audit-report.md](file:///D:/Terra_ai/docs/ai/phase2-audit-report.md).
- **Phase 3:** Thực hiện kiểm toán an ninh & sản xuất qua 12 báo cáo (Threat Model, SSRF, Audit Ledger, PostgreSQL/pgvector, Policy & Freshness, OCR Harness, Publishing & LLM Safety, Performance). Xác lập cổng phát hành tự động (`CONDITIONAL`, `exit_code=0`). Tài liệu: [phase3-final-report.md](file:///D:/Terra_ai/reports/phase3/phase3-final-report.md).
- **Phase 4:** Khắc phục và kiểm chứng lại repo (`138/138` tests, `0.68s`), chẩn đoán dứt điểm lỗi xác thực PostgreSQL lịch sử `password authentication failed for user "Hoang"` trên cổng `2402` do thiếu user `-U postgres`. Tài liệu: [phase4-audit-report.md](file:///D:/Terra_ai/docs/ai/phase4-audit-report.md).

---

### Chặng 2: Chuẩn hóa OCR Tiếng Việt, Kết nối DB Thực tế & Benchmark Độc lập (2026-10-20 → 2026-10-25 — Phase 5 → Phase 8.5B)
- **Phase 5 & 5A (OCR Validation):** Phát hiện `compute_wer()` trước đó chưa được cài đặt và `evaluate_directory()` trả về `CER=0.0, WER=0.0` giả tạo. Đã cài đặt thuật toán Levenshtein + chuẩn hóa Unicode NFC, xây dựng `SafeImageValidator` (kiểm tra magic bytes PNG/JPEG/WebP/BMP/TIFF, giới hạn 20MB, chặn path traversal) và tách bạch `raw_value` vs `normalized_value` (`156` tests). Tài liệu: [phase5-ocr-validation-report.md](file:///D:/Terra_ai/docs/ai/phase5-ocr-validation-report.md), [phase5a-ocr-real-world-report.md](file:///D:/Terra_ai/docs/ai/phase5a-ocr-real-world-report.md).
- **Phase 5B (Live Database):** Kích hoạt biến `TERRA_TEST_DB_URL` và chạy thực nghiệm trực tiếp với PostgreSQL/pgvector, nâng tổng test lên `165` (`8.70s`). Tài liệu: [phase5b-live-database-integration-report.md](file:///D:/Terra_ai/docs/ai/phase5b-live-database-integration-report.md).
- **Phase 6 & 6A:** Xây dựng máy trạng thái thực thi tác vụ (`PENDING → READY → RUNNING → SUCCEEDED/FAILED/BLOCKED/CANCELLED`) và điều phối đầu-cuối fail-closed `CompoundAISystem` (`201` tests); chặn lỗ hổng manifest OCR khai báo nhiều hơn số ảnh thực trên đĩa (`170` → `201` tests). Tài liệu: [phase6-reasoning-task-execution-report.md](file:///D:/Terra_ai/docs/ai/phase6-reasoning-task-execution-report.md), [phase6-verification-report.md](file:///D:/Terra_ai/docs/ai/phase6-verification-report.md), [phase6a-ocr-readiness-report.md](file:///D:/Terra_ai/docs/ai/phase6a-ocr-readiness-report.md).
- **Phase 7A, 7B, 7C (Reasoning Benchmark & Mutation Testing):** Thiết lập 20 kịch bản Reasoning Benchmark chuẩn (`BM-01..BM-20`, `20/20 PASS`, `210` tests); kiểm thử đột biến (14 mutation tests, **0 đột biến sống sót**, `224/224` tests) để bảo đảm không có đánh giá hình thức. Tài liệu: [phase7a-reasoning-benchmark-report.md](file:///D:/Terra_ai/docs/ai/phase7a-reasoning-benchmark-report.md), [phase7b-benchmark-integrity-report.md](file:///D:/Terra_ai/docs/ai/phase7b-benchmark-integrity-report.md), [phase7c-independent-validation-report.md](file:///D:/Terra_ai/docs/ai/phase7c-independent-validation-report.md).
- **Phase 8 → 8.5B (Ingestion & Tesseract Tiếng Việt):** Xây dựng `PackagingLabelIngestionService` (`234` → `242` tests); phát hiện và sửa lỗi `--engine auto` trong `evaluate_ocr.py` rơi về baseline giả khi máy thiếu Tesseract (`8.3`), phản ánh trung thực trạng thái `BLOCKED` khi thiếu ảnh thật (`8.4`) và thiếu runtime (`8.5A`), sau đó cài đặt hoàn tất Tesseract kèm gói ngôn ngữ tiếng Việt và tự động nhận diện trên Windows (`8.5B`, `258/258` tests PASS, `Stage 6` giữ trung thực `[BLOCKED] [NO_IMAGES]`). Tài liệu: [phase8.3-independent-ocr-audit-report.md](file:///D:/Terra_ai/docs/ai/phase8.3-independent-ocr-audit-report.md), [phase8.5b-vietnamese-ocr-installation-report.md](file:///D:/Terra_ai/docs/ai/phase8.5b-vietnamese-ocr-installation-report.md).

---

### Chặng 3: Tính toàn vẹn Dữ liệu, Multi-Step DAG, Dual Verification & Nền tảng Đa miền (2026-10-25 → 2026-10-31 — Phase 9A–9K, 10, 11A–11C, 12B–12E)
- **Phase 9A–9K:**
  - `9A`: Tổng kiểm toán chỉ ra điểm yếu ghi đè dữ liệu (`ON CONFLICT DO UPDATE`).
  - `9B`: Tự động hóa sao lưu/khôi phục PostgreSQL (`pg_dump`/`pg_restore`) cách ly mật khẩu qua `PGPASSWORD` (`269` tests).
  - `9C`: Nhật ký kiểm toán bền vững với trigger PL/pgSQL `trg_prevent_audit_log_modification` cấm `UPDATE`/`DELETE` (`282` tests).
  - `9D`: Khóa bất biến bản ghi đã duyệt (`ReviewStatus.VERIFIED`), cấm hạ cấp ngược về `raw`/`normalized` bằng `RLock` và state machine.
  - `9E–9F`: Chuẩn hóa Adapter LLM & Embedding (`DeterministicFallbackEmbeddingProvider`), **tách biệt hoàn toàn điểm tương đồng ngữ nghĩa khỏi độ tin cậy bằng chứng** (`342` tests).
  - `9G–9I`: Pipeline đánh giá OCR/Retrieval & chuẩn hóa schema duyệt ground truth chuyên gia (`358` → `386` tests).
  - `9J–9K`: Vá 7 lỗi kiểm toán (`DEF-01..DEF-07`, trong đó chặn mã lô 8 chữ số kiểu ngày bị gán nhầm làm barcode và chặn nuốt lỗi lưu trữ persistence; `409` → `416` tests). Tài liệu: [phase9a-prioritized-system-audit-report.md](file:///D:/Terra_ai/docs/ai/phase9a-prioritized-system-audit-report.md), [phase9k-independent-verification-report.md](file:///D:/Terra_ai/docs/ai/phase9k-independent-verification-report.md), [terra-ai-master-engineering-audit-report.md](file:///D:/Terra_ai/docs/ai/terra-ai-master-engineering-audit-report.md).
- **Phase 10:** Nâng cấp bộ benchmark suy luận lên 30 kịch bản (`phase10_cases.json`), xử lý dứt điểm các `P0` proxy check giả (`P0-1`, `P0-3`), đạt `30/30` benchmark thực chất và `434/434` tests. Tài liệu: [phase10-reasoning-execution-report.md](file:///D:/Terra_ai/docs/ai/phase10-reasoning-execution-report.md), [phase10-reasoning-benchmark-audit-report.md](file:///D:/Terra_ai/docs/ai/phase10-reasoning-benchmark-audit-report.md).
- **Phase 11A, 11A.1, 11B, 11C:**
  - `11A & 11A.1`: Thực thi DAG song song theo từng tầng phụ thuộc (`444` tests); vá race condition khi worker hoàn thành trễ ghi đè trạng thái `BLOCKED` do timeout từ luồng chính.
  - `11B`: `FailureClassifier` & cơ chế tái lập kế hoạch giới hạn vòng (`459` tests, `30/30` benchmark).
  - `11C`: Xác minh 2 tầng (`Tier 1 PolicyGate` + `Tier 2 IndependentVerifier`), công thức `can_publish = tier1 ∧ tier2 ∧ ¬abstained`, đạt `20/20 PASS` với **False Acceptance Rate = `0.0%`**. Tài liệu: [phase11a1-concurrency-safety-audit-report.md](file:///D:/Terra_ai/docs/ai/phase11a1-concurrency-safety-audit-report.md), [phase11b-adaptive-replanning-report.md](file:///D:/Terra_ai/docs/ai/phase11b-adaptive-replanning-report.md), [phase11c-independent-verification-report.md](file:///D:/Terra_ai/docs/ai/phase11c-independent-verification-report.md).
- **Phase 12B → 12E:** Mở rộng sang `UnifiedEvidenceRecord` đa miền và `DomainRegistry` (`12B`), suy luận liên miền phát hiện xung đột (`12C`), Hybrid RAG đa miền kèm `CrossDomainRouter` (`12D`), và động cơ định lượng rủi ro phơi nhiễm hóa chất dựa trên ngưỡng độc chất chuẩn (`ADI, TDI, RfD, RfC, HQ <= 1.0`, fail-closed đường tiếp xúc qua da chưa đủ hệ số, `12E`). Tài liệu: [phase12b-unified-foundation-report.md](file:///D:/Terra_ai/docs/ai/phase12b-unified-foundation-report.md) → [phase12e-exposure-risk-intelligence-report.md](file:///D:/Terra_ai/docs/ai/phase12e-exposure-risk-intelligence-report.md).

---

### Chặng 4: Kiểm toán Độc lập, Chuẩn hóa Mã hóa AES-256-GCM / KMS & Phục hồi Thảm họa (2026-11-07 → 2026-11-18 — Phase 12E.1–12E.2, Phase 13 → 14.3)
- **Phase 12E.1 & 12E.2:** Sửa 5 lỗi hồi quy và bổ sung 11 bài kiểm tra toán/khoa học độc lập (`547` → `571` tests, `92/92` benchmark kịch bản từ 4 bộ). Phát hiện lỗi mật mã nghiêm trọng (cipher tùy biến & thiếu AAD binding) → phán quyết thẳng thắn `NOT PRODUCTION READY FOR REAL PATIENT DATA`. Tài liệu: [phase12e1_independent_verification_report.md](file:///D:/Terra_ai/docs/ai/phase12e1_independent_verification_report.md), [phase12e2_independent_audit_report.md](file:///D:/Terra_ai/docs/ai/phase12e2_independent_audit_report.md).
- **Phase 13:** Loại bỏ cipher tùy biến, triển khai **AES-256-GCM** envelope encryption kết hợp KMS doanh nghiệp và diễn tập khôi phục thảm họa thực tế đạt **RTO = 113.32 ms, RPO = 0.0 giờ** (`592/592` tests, `8/8` Postgres 18.6). Tài liệu: [phase13_independent_audit_report.md](file:///D:/Terra_ai/reports/phase13/phase13_independent_audit_report.md).
- **Phase 14 → 14.3:** Hardening hệ thống quản lý khóa (`REWRAPPING`, `RETIRED`, `DELETED`), kiểm toán Cloud KMS/IAM Zero-Trust, đánh giá đối kháng nhiều vòng (`612` → `616` → `632` → `643` tests, `72` security tests, `92/92` benchmark), chốt **`CONDITIONAL GO`** cho triển khai scoped / single-node với passphrase chuẩn. Tài liệu: [phase14_executive_summary.md](file:///D:/Terra_ai/reports/phase14/phase14_executive_summary.md) → [independent_release_decision.md](file:///D:/Terra_ai/reports/phase14_3/independent_release_decision.md).

---

### Chặng 5: Kiến trúc Multi-Agent AI, Điều tra Benchmark, Tối ưu DB Pooling & Chống Giả mạo Audit (2026-11-18 → 2026-11-23 — Phase 15 → Phase 17.7)
- **Phase 15:** Kiểm toán chuyên sâu vạch rõ sự thật năng lực AI trước nâng cấp: ~`92%` là thuật toán rule-based/regex/toán tĩnh và ~`8%` là khung prompt mock; đề ra bản thiết kế cho Phase 16. Tài liệu: [17_PHASE15_FINAL_REPORT.md](file:///D:/Terra_ai/reports/phase15/17_PHASE15_FINAL_REPORT.md).
- **Phase 16 & 16.5:** Xây dựng kiến trúc `packages/agents/` (Agent Sản phẩm, Môi trường, Hóa chất, Lâm sàng tổng hợp), `SupervisorAgent`, `GroundedSynthesizer` ánh xạ Claim → Evidence ID, xử lý tiếng lóng (`"sữa dỏm"`) và lỗi chính tả nặng qua clarification gate; kiểm toán độc lập qua 5 vòng (`250` lượt) đưa tổng test lên `679/679` (`CONDITIONAL GO` cho staging). Tài liệu: [13_PHASE16_FINAL_REPORT.md](file:///D:/Terra_ai/reports/phase16/13_PHASE16_FINAL_REPORT.md), [15_FINAL_RELEASE_CERTIFICATION.md](file:///D:/Terra_ai/reports/phase16_independent_audit/15_FINAL_RELEASE_CERTIFICATION.md).
- **Phase 17 & 17.1 (Benchmark Forensics):** Khắc phục 5 lỗ hổng bảo mật (`30` tests biên); ở Phase 17.1 giải mã hiện tượng độ trễ `0.328 ms P95` thực chất do query thiếu metadata bị Agent short-circuit CPU sớm, tách bạch với chi phí truy vấn DB thực tế. Tài liệu: [10_PHASE17_FINAL_REPORT.md](file:///D:/Terra_ai/reports/phase17/10_PHASE17_FINAL_REPORT.md), [01_REPOSITORY_INTEGRITY.md](file:///D:/Terra_ai/reports/phase17_1/01_REPOSITORY_INTEGRITY.md).
- **Phase 17.2 → 17.2.9:** Xây dựng `QueryParameterNormalizer` (`74/74` tests), vá bug multi-domain bypass trong `PolicyGateEngine` (`15/15` vector đối kháng), đưa **`psycopg_pool`** vào DB (kéo độ trễ ghi audit từ ~`82–88 ms` xuống ~`0.77–1.2 ms`, giảm **98.5%–99.0%**), cài đặt `BM25Scorer` + RRF (`100/100` → `202/202` → `150/150`), xóa 15 shortcut hardcode ở `AdaptiveRetrievalSelector`, và vá lỗi bỏ quên truyền `tenant_id` trong `AnswerPublisherService` (`679` → `703` → `810` → `858` → `925` → `930` → `967` tests).
- **Phase 17.2.10 → 17.2.18:** Triệt tiêu `except TypeError` fallback làm rò tenant isolation, hiệu chỉnh tài liệu trạng thái Cloud SQL PostgreSQL 18 (Preview, không nói quá thành GA), thử tải ASGI `1,200` requests (`0.00%` error rate), chốt `991` → `1,017` tests (`HEAD` tiến qua các commit `d55b57d3` và `d44472f1` ngày `2026-11-21`).
- **Phase 17.3 → 17.7:** Vá lỗi fail-open tại `verify_endpoint` và lỗi non-integer `Content-Length` ở `SecurityMiddleware`; bổ sung **External Audit Anchoring** (phát hiện kể cả khi superuser DB cố tình sửa dữ liệu bất chấp trigger); phân quyền least-privilege PostgreSQL (`8/8` tests); đồng bộ `DB_POOL_MAX=5` với Terraform (`1,064` → `1,075` → `1,086` → `1,106` tests; xếp hạng **`CATEGORY B — CONDITIONALLY VERIFIED`** vì cố ý không lưu `GEMINI_API_KEY` tại local). Tài liệu tiêu biểu: [00_master_report.md (17.5)](file:///D:/Terra_ai/reports/phase17_5/00_master_report.md), [00_independent_master_report.md (17.7)](file:///D:/Terra_ai/reports/phase17_7/00_independent_master_report.md).

---

### Chặng 6: Chuỗi cung ứng Phần mềm, Hiện đại hóa Hệ thống & Kiểm toán Ranh giới Git (2026-11-24 → 2026-11-25 — Phase 17.8–17.15, Phase 18, Phase 19.0–19.9)
- **Phase 17.8 → 17.15 (Supply Chain & Lockfile):** Kiểm toán thực chứng bác bỏ đánh giá chủ quan Category A và hạ về `CATEGORY B`; tại `Phase 17.14` kiểm thử cài đặt trên virtualenv hoàn toàn sạch từ `requirements.lock` phát hiện **lỗi thiếu thư viện driver PostgreSQL** khiến `apps.staging_app` không import được; `Phase 17.15` vá triệt để `requirements.lock`, cập nhật `Dockerfile` dùng `pip install --require-hashes` và `cloudbuild.yaml`, khởi động smoke `/health/live` & `/health/llm` đạt `200`, nâng test lên `1,113`. (`HEAD` đạt `ba2e223058bf5be705ae2fc2acc6827aec9d32f5`). Tài liệu: [00_master_report.md (17.14)](file:///D:/Terra_ai/reports/phase17_14/00_master_report.md), [00_master_report.md (17.15)](file:///D:/Terra_ai/reports/phase17_15/00_master_report.md).
- **Phase 18 (Engineering Excellence):** Hiện đại hóa toàn diện kiến trúc, cấu hình, observability và database, nâng test suite lên **`1,126/1,126 passed`** (`126.76s`), giữ phân loại `CATEGORY B` vì máy local không có `docker`/`trivy`/`terraform`/`gcloud`. Tài liệu: [00_master_report.md (Phase 18)](file:///D:/Terra_ai/reports/phase18/00_master_report.md).
- **Phase 19.0, 19.7, 19.8, 19.9 (Git & CI Audit):** Xác định rõ mô hình kho mã nguồn (`D:\Terra_ai` là Git root chứa dự án con `terra-trace/`); cập nhật `dir: 'terra-trace'` cho [cloudbuild.yaml](file:///D:/Terra_ai/cloudbuild.yaml) và [ci.yml](file:///D:/Terra_ai/.github/workflows/ci.yml); chạy `git rm --cached` gỡ sạch file keystore tạm và file rác đồng bộ Drive (tạo 9 mục staged `D` an toàn); kiểm toán phạm vi Release Candidate (`APPROVED WITH OWNER EXCLUSIONS`). Tài liệu: [00_phase19_executive_summary.md](file:///D:/Terra_ai/reports/phase19/00_phase19_executive_summary.md).

---

### Chặng 7: AI Cục bộ DeepSeek-R1-8B & Nâng cấp Trí tuệ Suy luận Đa bước (2026-12-01 → 2026-12-04 — Phase 19.10 & Phase 19.11)
- **Phase 19.10 (Local DeepSeek Integration — `2026-12-01`):**
  - Chuyển đổi động cơ suy luận cốt lõi sang **`deepseek-r1:8b` qua Ollama cục bộ** (`http://127.0.0.1:11434`, `num_ctx=4096`, `max_concurrency=1`, `TERRA_LOCAL_ONLY_LLM=True`), loại bỏ phụ thuộc Gemini/OpenAI/DeepSeek Cloud (`$0.0`), lọc bỏ model `:cloud` (`glm-5.3-flash:cloud`).
  - Xây dựng [language_controller.py](file:///D:/Terra_ai/packages/orchestrator/language_controller.py) (mặc định tiếng Việt, chuyển tiếng Anh theo ngữ cảnh/yêu cầu, triệt tiêu chữ Hán khi không yêu cầu), cách ly `<think>`/CoT khỏi đầu ra người dùng và giữ nguyên tính tối thượng của `PolicyGateEngine`.
  - Kết quả xác minh sau chỉnh sửa cuối Phase 19.10: **`1,139 offline + 9 live Ollama = 1,148 passed, 0 failed`**. Tài liệu: [PHASE_19_10_FINAL_REPORT.md](file:///D:/Terra_ai/reports/phase-19.10/PHASE_19_10_FINAL_REPORT.md).

- **Phase 19.11 (Advanced Reasoning & Intelligence — `2026-12-04`):**
  - **Phân rã & Lập kế hoạch DAG:** [decomposition.py](file:///D:/Terra_ai/packages/orchestrator/decomposition.py) (`TaskDecomposer`, `PlanValidator` kiểm tra 7 bất biến + phát hiện chu trình bằng Kahn, chia tầng thực thi tuần tự các bước `requires_llm=True`).
  - **Chọn công cụ thông minh & Quyền hạn:** [tool_selector.py](file:///D:/Terra_ai/packages/orchestrator/tool_selector.py) & [tools.py](file:///D:/Terra_ai/packages/orchestrator/tools.py) (chấm điểm khả dụng, rủi ro, RBAC theo vai trò `guest`/`user`/`analyst`/`auditor`/`admin`, kiểm tra `PolicyGateEngine.check_action_policy()`, sửa truyền `tenant_id` ở `RAGRetrievalTool.run()` và ánh xạ `product_recall`/`air_quality` trong `CrossDomainReasoningTool`).
  - **Phân loại lỗi & Phục hồi an toàn:** [failure_classifier.py](file:///D:/Terra_ai/packages/orchestrator/failure_classifier.py) & [replanner.py](file:///D:/Terra_ai/packages/orchestrator/replanner.py) (bao phủ mất kết nối Ollama, timeout, JSON/CoT lỗi, thiếu đầu vào, từ chối quyền, xung đột bằng chứng; bảo toàn bằng chứng đã thu thập khi Ollama gián đoạn; hàng rào idempotency & chống lặp kế hoạch).
  - **Xác minh Bằng chứng & Kiểm soát Chất lượng:** [evidence_verifier.py](file:///D:/Terra_ai/packages/orchestrator/evidence_verifier.py) (`VerificationState`: `VERIFIED`, `PARTIALLY_VERIFIED`, `UNVERIFIED`, `CONFLICTING_EVIDENCE`, `INSUFFICIENT_INFORMATION`, kiểm tra công thức `Dose`/`HQ`, giữ nguyên nhập nhằng OCR `0/O`, `1/I/l`, ngưỡng QCVN `pm2_5`/nước, liên kết chuỗi cung ứng) và [quality_control.py](file:///D:/Terra_ai/packages/orchestrator/quality_control.py) (cấu trúc báo cáo 5 phần, API `/api/v1/reason`).
  - **Phát hiện thực nghiệm trên phần cứng thật (`i7-9850H` / `31.76 GB RAM` / `Quadro P2000 4 GB VRAM`):** `deepseek-r1:8b` (`6.0 GB`, `57% CPU / 43% GPU`) chạy ở tốc độ ~`1.20–1.54 tok/s` và **Ollama `0.40.19` vẫn xuất token vào `message.thinking` dù gửi `think=False`**. Đội ngũ đã điều chỉnh `ollama_timeout_seconds=500.0`, thêm cơ chế phục hồi CoT 1 lần có giới hạn, và sửa telemetry cache hit (`llm_calls=0`, `0.09 ms`).
  - **Kết quả kiểm chứng cuối cùng (chạy sau chỉnh sửa cuối cùng):**
    - Offline/DB/Security suite: **`1,154 passed, 0 failed`** (`136.50s`), gồm **`12/12`** benchmark đa hạng mục (mocked transport, ghi nhận cải thiện đến từ tầng orchestration).
    - Live Local Ollama Phase 19.11: **`2 passed, 0 failed`** (`185.06s`).
    - Live Local Ollama Phase 19.10 Regression: **`9 passed, 0 failed`** (`476.93s`).
    - Kiểm tra tĩnh & Git: `compileall` (`rc=0`), `pip check` sạch, bảo toàn `HEAD` và 9 mục staged.
  - Tài liệu đầy đủ: [FINAL_REPORT.md](file:///D:/Terra_ai/reports/phase-19.11/FINAL_REPORT.md) và [TEST_REPORT.md](file:///D:/Terra_ai/reports/phase-19.11/TEST_REPORT.md).


- **Tái cấu trúc & Hợp nhất Kho mã nguồn lên `D:\Terra_ai` (`2026-12-04`):**
  - Di chuyển toàn bộ mã nguồn, cấu hình, kiểm thử, kịch bản, benchmark và báo cáo từ thư mục con `terra-trace/` lên trực tiếp thư mục gốc `D:\Terra_ai` và xóa bỏ hoàn toàn thư mục `terra-trace/` (cùng thư mục lồng dư thừa `terra-trace/terra-trace/`).
  - Loại bỏ toàn bộ tệp cũ dư thừa/tạm thời tại `D:\Terra_ai` (`.venv/` rỗng, bản sao trùng `D:\Terra_ai\reports/` gồm `497` tệp, các bản sao chụp tay cũ `backups/pre_phase*`, `scratch/`, `27` tệp `.bak*`, `temp_test_keystore.*`, `tests_baseline.log`, `README.md` cũ `26 B`).
  - Giữ lại và hiệu chỉnh trực tiếp các tệp gốc dùng được cho dự án tại `D:\Terra_ai`: `.git/`, `.vscode/settings.json`, `.gitignore`, [ci.yml](file:///D:/Terra_ai/.github/workflows/ci.yml), [cloudbuild.yaml](file:///D:/Terra_ai/cloudbuild.yaml), [README.md](file:///D:/Terra_ai/README.md), [settings.py](file:///D:/Terra_ai/packages/config/settings.py), các script/test/benchmark liên quan; kiểm chứng sau hợp nhất tại `D:\Terra_ai` đạt **`1,154/1,154`** offline/DB/security tests `PASSED`.

---

## III. TỔNG HỢP CÁC ĐIỂM NGHẼN / HẠNG MỤC CHƯA MỞ KHÓA (GHI NHẬN TRUNG THỰC)

1. **Hạ tầng Cloud & Toolchain ngoài máy local (`Stage CI / IaC / Container`):** Các công cụ `docker`, `trivy`, `terraform`, `gcloud` và luồng thực thi từ xa trên GitHub Actions / Google Cloud Staging chưa chạy thực tế trên hạ tầng cloud do thiếu binary cục bộ, quy tắc chi phí `$0.00` và chờ phê duyệt chủ sở hữu dự án.
2. **Dữ liệu ảnh bao bì thật (`Stage 6 OCR Benchmark`):** Động cơ Tesseract tiếng Việt đã sẵn sàng và kiểm chứng phần mềm, nhưng chưa có ảnh chụp bao bì thực tế trong kho dữ liệu nên cổng đánh giá OCR vật lý vẫn giữ trạng thái trung thực `BLOCKED [NO_IMAGES]`.
3. **Quyết định Git Commit / Push:** Toàn bộ lịch sử commit, `9` mục xóa rác được staged sẵn và các chỉnh sửa hiện hành được giữ nguyên trạng thái chưa commit/push để chủ sở hữu dự án xem xét phạm vi release candidate trước khi hợp nhất.
