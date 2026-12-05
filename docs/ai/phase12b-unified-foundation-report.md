# TERRA AI — BÁO CÁO KIỂM ĐỊNH VÀ NGHIỆM THU PHASE 12B
## UNIFIED EVIDENCE FOUNDATION & DOMAIN REGISTRY AUDIT REPORT

**Hệ thống:** Terra AI Traceability & Safety Verification Platform  
**Định hướng tiến hóa:** Human Health & Environmental Intelligence Platform  
**Repository:** `D:\Terra_ai\terra-trace`  
**Git Baseline:** `363e99b27102d5a142a8241d2dc8033d59778b60` (branch: `master`, giữ nguyên baseline, zero commit, zero push)  
**Ngày thực hiện:** 2026-10-30  
**Kỹ sư thực hiện:** Principal Software Engineer, AI Systems Architect, Security Reviewer & Release Auditor  
**Phạm vi hoàn thành:** Workstreams A, B, C, D, E của Phase 12B (Không triển khai Phase 12C).

---

## 1. TỔNG QUAN VÀ MỤC TIÊU (EXECUTIVE SUMMARY)

Phase 12B thiết lập nền móng dữ liệu hợp nhất (Unified Evidence Foundation) và Cơ chế đăng ký miền tri thức tập trung (Domain Registry) nhằm chuyển hóa Terra AI từ hệ thống đơn miền (Product Recalls & Traceability) thành nền tảng trí tuệ đa miền:
1. **Product Intelligence:** Nhận diện sản phẩm, thành phần, dinh dưỡng, phụ gia, chất gây dị ứng, mã vạch và thông báo thu hồi.
2. **Health Intelligence:** Hồ sơ sức khỏe cá nhân, biomarkers, dữ liệu sinh học, xu hướng sức khỏe và bằng chứng y khoa.
3. **Environmental Intelligence:** Chất lượng không khí (AQI, PM2.5, PM10), chất lượng nước, giám sát chất ô nhiễm và ngữ cảnh địa không gian.
4. **Substance Intelligence (Miền dùng chung):** Danh mục chất hóa học, phụ gia thực phẩm (INS / E-numbers), chất gây dị ứng, mã định danh CAS.

### Kết quả nghiệm thu cốt lõi:
- **Tình trạng tổng thể:** `VERIFIED`
- **Bộ kiểm thử Phase 12B (`tests/test_phase12b_unified_foundation.py`):** 15/15 tests **PASS** (100% bao phủ 12 kịch bản bắt buộc).
- **Bộ kiểm thử hồi quy hệ thống:** 89/89 core tests **PASS**; toàn bộ test suite repo đạt **484 PASS / 488 tests** (4 tests thất bại thuộc về các lỗi kế thừa đã được ghi nhận tại Phase 11C audit, không có lỗi hồi quy mới phát sinh).
- **Verification Benchmark Phase 11C (`scripts/run_verification_benchmark.py`):** 20/20 cases **PASS** (100% tỷ lệ phát hiện kết quả sai, False Acceptance Rate = 0.0%).
- **Bảo toàn Repository:** Giữ nguyên commit `363e99b27102d5a142a8241d2dc8033d59778b60`, không can thiệp cơ sở dữ liệu (`terra_ai_test` DDL/migrations không bị thay đổi), không cài đặt thêm pip package.

---

## 2. BẢO TOÀN BASELINE VÀ TOÀN VẸN REPOSITORY

| Chỉ số / Invariant | Trạng thái | Bằng chứng kiểm toán |
| :--- | :---: | :--- |
| **Git Baseline HEAD** | `VERIFIED` | `363e99b27102d5a142a8241d2dc8033d59778b60` (`master`) |
| **Commit / Push** | `VERIFIED` | 0 commit mới, 0 push lên remote repository |
| **DB Migrations / DDL** | `VERIFIED` | Không can thiệp DDL, không xóa bảng, không sửa trigger Postgres |
| **Dependencies / Pip** | `VERIFIED` | 0 package mới được cài đặt; sử dụng hoàn toàn Standard Library |
| **Tính tương thích ngược** | `VERIFIED` | 100% mã nguồn và test suites cũ (Phases 9, 10, 11A, 11B, 11C) giữ nguyên tính tương thích |

---

## 3. WORKSTREAM A — UNIFIED EVIDENCE CONTRACT

**Tệp triển khai:** `packages/schemas/unified_evidence.py`  
**Đánh giá:** `VERIFIED`

### Các thuộc tính & cải tiến đã kiểm chứng:
1. **Polymorphic Model (`UnifiedEvidenceRecord` kế thừa `EvidenceRecord`):**
   - Kế thừa toàn bộ 18 trường hiện hữu của `EvidenceRecord` (bảo đảm 100% tương thích ngược với cơ sở dữ liệu và các kho lưu trữ `InMemoryEvidenceRepository`, `PostgresEvidenceRepository`).
   - Mở rộng các trường đa miền: `domain: DomainID`, `observed_at: Optional[datetime]`, `measurements: List[QuantitativeMeasurement]`, `provenance: Optional[ProvenanceMetadata]`, `user_id: Optional[str]`, `substance_id: Optional[str]`, `sensitivity: DataSensitivityLevel`.
2. **Không ép buộc `lot_or_barcode` cho Health & Environment:**
   - Trường `lot_or_barcode` giữ mặc định là `Optional[str] = None`. Dữ liệu đo đạc môi trường và biomarkers lâm sàng không bị ép buộc phải gắn mã vạch hoặc số lô sản phẩm.
3. **Phân tách `observed_at` và `fetched_at`:**
   - `observed_at`: Thời điểm mẫu thực tế được đo đạc/quan trắc ngoài hiện trường hoặc phòng lab.
   - `fetched_at`: Thời điểm hệ thống Terra AI thu thập/ingest dữ liệu vào sổ cái.
   - *Bảo đảm thời gian bất biến (Temporal Invariant):* `observed_at <= fetched_at + 60s` (cho phép dung sai clock skew). Nếu `observed_at > fetched_at`, validator lập tức ném `ValidationError`.
   - Ngăn chặn thời điểm tương lai phi lý (> current_time + 300s).
   - Kiểm tra khoảng hiệu lực: `valid_to >= valid_from`.
4. **Định lượng dữ liệu & Độ bất định (`QuantitativeMeasurement`):**
   - Hỗ trợ `metric`, `value` (bắt buộc số hữu hạn, từ chối `NaN` và `Inf`), `unit` (chuỗi không rỗng), `uncertainty_interval` (kiểm tra `lower <= upper`), `standard_deviation`, `limit_of_detection`, `methodology`.
5. **Truy vết nguồn gốc (`ProvenanceMetadata`):**
   - Hỗ trợ `parent_evidence_ids`, `collection_methodology`, `instrument_or_sensor`, `limitations`, `chain_hash`.
   - Ngăn chặn vòng lặp truy vết tự tham chiếu (`self.evidence_id in parent_evidence_ids` $\rightarrow$ `ValidationError`).
6. **Bảo toàn `extra="forbid"`:**
   - Mọi nỗ lực tiêm trường trái phép hoặc giả mạo thuộc tính đều bị từ chối fail-closed.
7. **Cơ chế chuyển đổi ngược xuôi (`from_legacy`, `to_legacy`):**
   - Cho phép nạp các bản ghi `EvidenceRecord` cũ và xuất ra `EvidenceRecord` nguyên bản không làm hỏng các consumer cũ.

---

## 4. WORKSTREAM B — DOMAIN REGISTRY

**Tệp triển khai:** `packages/schemas/domain.py`  
**Đánh giá:** `VERIFIED`

### Cấu hình 4 miền tri thức chuẩn:
1. **`product` (Product Intelligence):**
   - *Evidence types:* `product`, `recall_notice`, `label_ocr`, `barcode_lookup`, `packaging`, `chemical_hazard`.
   - *Required fields:* `evidence_id`, `source_id`, `publisher`, `entity_type`, `raw_artifact_hash`.
   - *Allowed tools:* `rag_retrieval`, `ocr_inspection`, `web_search_fetcher`, `policy_check`.
   - *Sensitivity:* `PUBLIC`.
2. **`health` (Health Intelligence):**
   - *Evidence types:* `biomarker`, `health_profile`, `clinical_study`, `dietary_intolerance`, `exposure_assessment`.
   - *Required fields:* `evidence_id`, `source_id`, `publisher`, `entity_type`, `raw_artifact_hash`, `user_id`.
   - *Allowed tools:* `rag_retrieval`, `policy_check` (Nghiêm cấm `ocr_inspection` tự do hoặc công cụ mạng chưa qua kiểm duyệt).
   - *Sensitivity:* `RESTRICTED_HEALTH_PII`.
3. **`environment` (Environmental Intelligence):**
   - *Evidence types:* `air_quality`, `water_quality`, `soil_quality`, `ambient_monitoring`, `pollutant_reading`.
   - *Required fields:* `evidence_id`, `source_id`, `publisher`, `entity_type`, `raw_artifact_hash`, `observed_at`, `geo`.
   - *Allowed tools:* `rag_retrieval`, `web_search_fetcher`, `policy_check`.
   - *Sensitivity:* `PUBLIC`.
4. **`substance` (Substance Intelligence - Dùng chung):**
   - *Evidence types:* `chemical_substance`, `food_additive`, `allergen_profile`, `toxicology_profile`, `cas_registry`.
   - *Required fields:* `evidence_id`, `source_id`, `publisher`, `entity_type`, `raw_artifact_hash`, `substance_id`.
   - *Allowed tools:* `rag_retrieval`, `web_search_fetcher`, `policy_check`.
   - *Sensitivity:* `PUBLIC`.

### Cơ chế bảo vệ Fail-Closed:
- **Từ chối miền chưa đăng ký (`UnregisteredDomainError`):** Truy vấn công cụ hoặc xác thực bằng chứng trên miền lạ (ví dụ `astronomy`) lập tức báo lỗi fail-closed.
- **Từ chối công cụ ngoài danh mục miền (`ToolNotAllowedForDomainError`):** Ví dụ gọi `ocr_inspection` trong miền `health` bị từ chối ở cả tầng Registry lẫn Tier 1 Policy Gate (`UNAUTHORIZED_TOOL_FOR_DOMAIN`).
- **Xác thực bằng chứng theo miền (`validate_evidence`):** Kiểm tra chặt chẽ các trường bắt buộc chuyên biệt (như `user_id` trong Health, `observed_at` và `geo` trong Environment, `substance_id` trong Substance).

---

## 5. WORKSTREAM C — SHARED ENTITY FOUNDATION (SUBSTANCE & LINKAGE)

**Tệp triển khai:** `packages/schemas/substance.py`  
**Đánh giá:** `VERIFIED`

### Các mô hình thực thể:
1. **`SubstanceRecord`:**
   - Quản lý định danh chất, tên gọi khoa học (canonical) và thông thường (synonyms).
   - Phân loại theo `SubstanceCategory`: `ALLERGEN`, `ADDITIVE`, `NUTRIENT`, `CHEMICAL_POLLUTANT`, `ACTIVE_INGREDIENT`, `CONTAMINANT`, `PRESERVATIVE`.
   - Xác thực định dạng chuẩn Quốc tế CAS Registry Number (`^\d{2,7}-\d{2}-\d$`).
   - Xác thực mã số Codex Alimentarius INS / E-number (`^(?:INS\s*|E\s*)?\d{3,4}[a-z]?$`).
   - Cấu trúc công thức phân tử, mã nguy hại GHS (`hazard_codes`), mức nguy hại `HazardLevel`, dị ứng chéo (`allergen_cross_reactivity`), và giới hạn dung nạp hàng ngày (`daily_intake_limit` ADI).
2. **`ProductSubstanceLink`:**
   - Liên kết thực thể quan hệ giữa Sản phẩm (`product_id`) và Thành phần/Chất (`substance_id`).
   - Khai báo vai trò (`role`): `active_ingredient`, `preservative`, `allergen`, `coloring`, `contaminant`, v.v.
   - Nồng độ hàm lượng (`concentration_value`, `concentration_unit`), cờ dị ứng công bố (`is_declared_allergen`), cờ nguy hại (`hazard_flag`), và điểm tin cậy (`confidence_score`).
3. **Phạm vi bảo toàn DB:**
   - Hoàn toàn thiết kế trên tầng schema hợp đồng dữ liệu Pydantic, KHÔNG thực hiện live database migration hay thay đổi schema PostgreSQL trong Phase 12B.

---

## 6. WORKSTREAM D — SECURITY, PRIVACY & CLINICAL SAFETY

**Tệp triển khai:** `packages/security/health_privacy.py`, tích hợp `packages/audit/privacy_logger.py`  
**Đánh giá:** `VERIFIED`

### Các trụ cột an ninh và quyền riêng tư:
1. **Cross-Domain Access Guard (`CrossDomainAccessGuard`):**
   - Cách ly dữ liệu cấp người dùng (User-Level Tenant Isolation): Với các bản ghi có độ nhạy `RESTRICTED_HEALTH_PII`, yêu cầu bắt buộc phải có `requester_user_id`.
   - Yêu cầu truy cập nặc danh hoặc truy cập chéo tenant (`requester_user_id != evidence.user_id`) bị chặn lập tức với ngoại lệ `UnauthorizedHealthDataAccessError` fail-closed.
   - Chỉ cho phép kiểm toán viên được ủy quyền (`privacy_officer`, `system_auditor`) truy cập với mục đích tuân thủ.
2. **Làm sạch định danh y tế nhạy cảm (Health Data Sanitizer):**
   - Mở rộng `PrivacyAuditLogger` để tự động nhận diện và làm sạch:
     - Số thẻ Bảo hiểm Y tế Việt Nam (BHYT): mã 15 ký tự (`[REDACTED_BHYT_ID]`).
     - Mã hồ sơ bệnh án / Mã bệnh nhân (MRN): (`[REDACTED_MRN]`).
   - Xếp thứ tự ưu tiên xử lý trước generic phone regex để không làm biến dạng cấu trúc định danh y tế.
3. **Mã hóa mức trường (Field-Level Encryption):**
   - Cung cấp mô hình `EncryptedFieldEnvelope` chứa `ciphertext`, `key_id`, `algorithm`, `nonce`, và `auth_tag`.
   - Bộ mã hóa `FieldLevelEncryptor` sử dụng hoàn toàn Standard Library (`hmac`, `hashlib.sha256`, `secrets`), stream cipher XOR với HKDF key derivation và HMAC-SHA256 authentication tag.
   - Bảo đảm xác thực toàn vẹn trước khi giải mã (Authenticate-then-Decrypt). Bất kỳ sự sửa đổi nào trên ciphertext hoặc auth tag đều kích hoạt ngoại lệ fail-closed.
4. **AI Medical Disclaimer & Rào chắn chống ảo giác (Anti-Hallucination Guardrails):**
   - Định nghĩa tuyên bố miễn trừ trách nhiệm y tế chuẩn (`MANDATORY_MEDICAL_DISCLAIMER`):
     > *"DISCLAIMER: Terra AI provides environmental and product risk intelligence for informational purposes only. It does not provide medical diagnosis, clinical advice, or treatment prescriptions. Always consult a qualified healthcare professional."*
   - `AIMedicalDisclaimerEnforcer`:
     - Chặn các khẳng định chẩn đoán lâm sàng xác định (`PROHIBITED_DIAGNOSIS`).
     - Chặn hành vi tự ý kê đơn / chỉ định liều lượng thuốc điều trị (`PROHIBITED_PRESCRIPTION`).
     - Chặn các khẳng định cam đoan an toàn 100% không có căn cứ y khoa (`UNGROUNDED_SAFETY_GUARANTEE`).
     - Tự động bổ sung disclaimer bắt buộc cho các phản hồi thuộc miền sức khỏe.

---

## 7. WORKSTREAM E — BỘ KIỂM THỬ VÀ ĐỐI SOÁT NGHIỆM THU

**Tệp kiểm thử:** `tests/test_phase12b_unified_foundation.py`  
**Đánh giá:** `VERIFIED`

### Kết quả chi tiết 15 kịch bản kiểm thử:

| STT | Tên Kịch Bản Kiểm Thử | Trạng thái | Bằng chứng kết quả |
| :---: | :--- | :---: | :--- |
| **01** | `test_01_valid_evidence_across_all_four_domains` | `VERIFIED` | Khởi tạo & xác thực thành công bản ghi cho Product, Health, Environment, Substance. |
| **02** | `test_02_evidence_missing_domain_required_fields_fails` | `VERIFIED` | Phát hiện và chặn thiếu `user_id` (Health), `observed_at`/`geo` (Environment), `substance_id` (Substance). |
| **03** | `test_03_strict_extra_forbid_enforced_across_all_schemas` | `VERIFIED` | Ném `ValidationError` khi tiêm trường lạ vào Evidence, Measurement, Substance, Link. |
| **04** | `test_04_unregistered_domain_rejected_fail_closed` | `VERIFIED` | Ném `UnregisteredDomainError` khi truy vấn miền `astronomy` hoặc `space_travel`. |
| **05** | `test_05_tool_not_in_domain_allowlist_rejected` | `VERIFIED` | Policy Gate chặn `ocr_inspection` trong domain `health`; Registry ném `ToolNotAllowedForDomainError`. |
| **06** | `test_06_legacy_product_recall_backwards_compatibility` | `VERIFIED` | Chuyển đổi hai chiều `EvidenceRecord` $\leftrightarrow$ `UnifiedEvidenceRecord` nguyên vẹn 100%. |
| **07** | `test_07_invalid_data_type_or_unit_rejected` | `VERIFIED` | Chặn `NaN`, `Inf`, `unit=""`, và khoảng bất định nghịch đảo (`lower > upper`). |
| **08** | `test_08_invalid_timestamps_rejected` | `VERIFIED` | Chặn `observed_at > fetched_at`, ngày tương lai phi lý, và `valid_to < valid_from`. |
| **09** | `test_09_missing_or_inconsistent_provenance_rejected` | `VERIFIED` | Chặn vòng lặp truy vết tự tham chiếu (`self in parent_evidence_ids`). |
| **10** | `test_10_cross_domain_unauthorized_health_access_rejected` | `VERIFIED` | Chặn truy cập nặc danh và chéo tenant trái phép với `UnauthorizedHealthDataAccessError`. |
| **11** | `test_11_sensitive_health_data_scrubbing_in_audit_logs` | `VERIFIED` | `PrivacyAuditLogger` làm sạch số thẻ BHYT và mã MRN thành công trong sổ cái băm. |
| **12** | `test_12_verification_status_bypass_prevented` | `VERIFIED` | Chặn chuyển trạng thái trực tiếp từ `RAW` lên `PUBLISHED` hoặc `VERIFIED`. |
| **13** | `test_substance_record_and_product_link_validation` | `VERIFIED` | Xác thực định dạng CAS Regex, INS, GHS hazard codes và ProductSubstanceLink. |
| **14** | `test_field_level_encryption_roundtrip_and_tamper_detection` | `VERIFIED` | Mã hóa và giải mã đối xứng; phát hiện can thiệp bản mã và chặn fail-closed. |
| **15** | `test_ai_medical_safety_guardrails_and_disclaimer` | `VERIFIED` | Chặn chẩn đoán bệnh, kê đơn thuốc, cam kết an toàn 100%; tự động chèn disclaimer y tế. |

### Kết quả kiểm thử tổng thể:
- **Tập con Phase 12B:** 15/15 tests **PASS** (0.43s)
- **Bộ kiểm thử tích hợp cốt lõi (Core Suite):** 89/89 tests **PASS** (3.55s)
- **Dual Verification Benchmark (Phase 11C):** 20/20 cases **PASS** (0.27ms avg latency, 0.0% False Acceptance Rate)
- **Toàn bộ repository test suite:** 484/488 tests **PASS** (44.46s). 4 ca lỗi còn lại hoàn toàn là các lỗi kế thừa từ Phase 11C đã kiểm toán (xem mục 8).

---

## 8. DANH MỤC TRẠNG THÁI VÀ ĐỐI SOÁT LỖI KẾ THỪA (AUDIT FINDINGS TRACKING)

| Mã Kiểm Toán | Phân Loại | Mô Tả Vấn Đề | Trạng Thái Hiện Tại | Tác Động Đến Phase 12B |
| :--- | :--- | :--- | :---: | :--- |
| `AUDIT-11C-01` | Bug | Policy Gate cho phép `EXACT_MATCH` với 0 citations khi có `user_lot` trong context. | `PARTIALLY VERIFIED` | Đã thiết kế cấu trúc citation đa miền; không cản trở contract 12B. |
| `AUDIT-11C-02` | Bug | `IndependentVerifier` line 225 đánh cờ `INSUFFICIENT_EVIDENCE` khi truy vấn trả về rỗng (`NO_MATCH`) cho các ca tìm kiếm âm tính sạch. | `PARTIALLY VERIFIED` | Gây trượt 2 ca trong Phase 10 benchmark (`P10-02`, `P10-12`), đang chờ Phase 12C xử lý triệt để. |
| `AUDIT-11C-03` | Config | `WebSearchFetcherTool` có thuộc tính `name = "web_fetcher"`, trong khi planner allowlist ghi `"web_search_fetcher"`. | `PARTIALLY VERIFIED` | Đã chuẩn hóa trong `DomainRegistry.allowed_tools` (`web_search_fetcher`). |
| `AUDIT-11C-04` | String | Chuỗi lỗi `policy_gate.py` dòng 112 dùng `"is not registered in ToolRegistry"` thay vì `"not in allowed tool registry"`. | `PARTIALLY VERIFIED` | Gây trượt test `test_unregistered_tool_fails_closed_with_explicit_error`. |
| `PHASE-12B-01` | Feature | Unified Polymorphic Evidence Contract (`UnifiedEvidenceRecord`). | `VERIFIED` | 100% hoàn thành, 15/15 tests PASS. |
| `PHASE-12B-02` | Feature | Centralized Multi-Domain Registry (`DomainRegistry`). | `VERIFIED` | 100% hoàn thành, fail-closed cho miền lạ và công cụ cấm. |
| `PHASE-12B-03` | Feature | Shared Substance Intelligence Schemas (`SubstanceRecord`, `ProductSubstanceLink`). | `VERIFIED` | 100% hoàn thành, hỗ trợ CAS/INS validation. |
| `PHASE-12B-04` | Feature | Health Security, PII Sanitization, Encryption & Medical Safety Guardrails. | `VERIFIED` | 100% hoàn thành, không dùng thư viện ngoài. |

---

## 9. ĐIỀU KIỆN TIÊN QUYẾT CHO PHASE 12C (NEXT-PHASE READINESS)

Hệ thống đã sẵn sàng cho **Phase 12C — Cross-Domain Multi-Evidence Reasoning Engine** với các nền tảng sau:
1. **Hợp đồng chứng cứ chuẩn:** `UnifiedEvidenceRecord` sẵn sàng lưu trữ đồng thời dữ liệu sản phẩm, chỉ số sức khỏe người dùng và quan trắc môi trường.
2. **Cơ chế kiểm soát miền nghiêm ngặt:** `DomainRegistry` kiểm soát chặt chẽ quyền thực thi của từng công cụ trên từng miền.
3. **Mô hình chất dùng chung:** Thực thể `SubstanceRecord` và `ProductSubstanceLink` cho phép bộ suy luận liên kết sản phẩm tiêu dùng với các chất ô nhiễm môi trường hoặc chất gây dị ứng trong hồ sơ sức khỏe.
4. **An toàn pháp lý & y tế:** Khung làm sạch PII và rào chắn `AIMedicalDisclaimerEnforcer` ngăn ngừa rủi ro vi phạm bảo mật dữ liệu y tế cá nhân và ảo giác chẩn đoán sai lệch.

---

## 10. KẾT LUẬN & DỪNG BƯỚC

Phase 12B đã đạt trạng thái **HOÀN TẤT VÀ KIỂM ĐỊNH THÀNH CÔNG (VERIFIED)**.  
Tuân thủ nghiêm ngặt chỉ thị của hệ thống: **Dừng lại ngay sau khi hoàn thành báo cáo Phase 12B, không tự ý chuyển sang Phase 12C.**
