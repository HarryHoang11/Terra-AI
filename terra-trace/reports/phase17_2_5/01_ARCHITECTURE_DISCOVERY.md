# BÁO CÁO 01 — KIẾN TRÚC TOÀN DIỆN VÀ KHÁM PHÁ HỆ THỐNG (PHASE 17.2.5)

**Dự án:** Terra AI / Terra Trace  
**Kho mã nguồn:** `D:\Terra_ai\terra-trace` (Git Root: `D:\Terra_ai`)  
**Commit cơ sở được bảo vệ:** `363e99b27102d5a142a8241d2dc8033d59778b60`  
**Giai đoạn:** Phase 17.2.5 — Advanced Compound AI Intelligence, Compound Reasoning & Independent Production Audit  
**Ngày thực hiện:** 20/11/2026  
**Chuyên gia kiểm toán:** Principal AI Systems Architect & Production Reliability Reviewer  

---

## 1. TỔNG QUAN HỆ THỐNG VÀ BẢN ĐỒ KIẾN TRÚC

Terra Trace là hệ thống Compound AI System tích hợp đa tác nhân, hướng chứng cứ và xác thực đa miền nhằm phục vụ truy xuất nguồn gốc sản phẩm, an toàn thực phẩm, phân tích phơi nhiễm độc chất, giám sát môi trường và tương tác lâm sàng.

### Bản đồ phân tầng hệ thống (Architecture Layers):

1. **Lớp Giao diện & Tiếp nhận (Ingestion & Normalization Layer):**
   - `QueryNormalizer` (`packages/agents/query_normalizer.py`): Tiếp nhận truy vấn đa ngữ (Việt - Anh), tự động trích xuất thực thể (Lot, GTIN-13/8/12/14 barcode với thuật toán kiểm tra GS1 Mod-10, số đăng ký CAS hóa chất với giải thuật Mod-10, trạm quan trắc, mã bệnh nhân).
   - `DocumentIntelligenceEngine` (`services/vision/document_intelligence.py`): Xử lý tài liệu đa trang (PDF/Image), kết xuất bảng biểu markdown, trích xuất cặp key-value, băm phân trang SHA-256 và hiệu chuẩn độ bất định OCR (penalize các cặp ký tự dễ nhầm lẫn `0/O`, `1/I`, `8/B`).

2. **Lớp Tác nhân Độc lập & Suy luận Thích ứng (Reasoning & Multi-Agent Layer):**
   - `SupervisorAgent` (`packages/agents/supervisor.py`): Điều phối các Domain Agents chuyên biệt (Product, Food Safety, Environmental, Clinical).
   - `AdaptiveReasoningEngine` (`packages/orchestrator/adaptive_reasoning.py`): Lập kế hoạch suy luận động (`AdaptiveReasoningPlan`), thực thi vòng lặp replanning khi thiếu chứng cứ hoặc chứng cứ xung đột.
   - `CriticAgent` (`packages/agents/critic.py`): Phản biện độc lập (`CritiqueRequest` -> `CritiqueResponse`), phát hiện hallucination, claim không có chứng cứ, và lạm dụng chứng cứ chéo miền.

3. **Lớp RAG Nâng cao & Truy xuất Lai (Advanced Hybrid RAG Layer):**
   - `services/retrieval/hybrid_retrieval.py`: Tích hợp tìm kiếm từ vựng BM25 thuần Python (`BM25Scorer`), tìm kiếm ngữ nghĩa Dense Vector 1536 chiều và giải thuật Reciprocal Rank Fusion (`reciprocal_rank_fusion`, k=60).
   - `CrossSourceContradictionDetector`: Phát hiện mâu thuẫn giữa các cơ quan quản lý (FDA vs EFSA) hoặc mâu thuẫn nồng độ tiêu chuẩn giữa các văn bản.

4. **Lớp Bộ nhớ Tri thức Xác thực (Grounded Knowledge Memory Layer):**
   - `packages/memory/grounded_memory.py`: Kiến trúc phân tầng nhận thức: Working Memory (bộ nhớ tạm phiên làm việc, xóa an toàn), Quarantine Buffer (bộ đệm cách ly với cổng ghi kiểm soát), và Long-Term Verified Knowledge Ledger (sổ cái bất biến, yêu cầu token ủy quyền và trạng thái `VERIFIED`/`PUBLISHED`).

5. **Lớp Điều phối Mô hình & Tự phục hồi (AI Model Routing & Reliability Layer):**
   - `packages/providers/llm.py`: `resolve_active_model()` tự động chuyển đổi mô hình Google đã dừng hoạt động (`gemini-1.5-flash` -> `gemini-2.5-flash`, `gemini-1.5-pro` -> `gemini-2.5-pro`).
   - `ModelTaskRouter`: Điều phối mô hình theo tác vụ (`TaskType.ROUTING`, `SYNTHESIS`, `CRITIC`, `EXTRACTION`).
   - `CircuitBreaker`: Cơ chế ngắt mạch chống sập chùm (CLOSED -> OPEN sau 3 lỗi liên tiếp -> HALF-OPEN sau 30s với canary request).
   - `TokenCostAccountant`: Kế toán hạch toán token và chi phí chính xác theo bảng giá Google Cloud.

6. **Lớp Cổng Chính sách Tối cao (Policy Gate Supremacy Layer):**
   - `PolicyGateEngine` (`services/verifier/policy_gate.py`): Bức tường lửa bảo mật thông tin tối cao. Nguyên tắc bất biến: **Đồng thuận đa tác nhân (Multi-Agent Consensus) và khuyến nghị của Critic KHÔNG BAO GIỜ được ghi đè quyết định từ chối (`BLOCK`/`REVISE`) của Policy Gate.**

---

## 2. BẢO VỆ KHO MÃ NGUỒN VÀ INTEGRITY CHECK

- **Git HEAD SHA:** `363e99b27102d5a142a8241d2dc8033d59778b60`
- **Branch:** `master`
- **Working Tree:** Đã được kiểm tra nghiêm ngặt. Không có lệnh `git reset --hard`, `git clean -fd`, `git commit` hay `git push`. Toàn bộ dữ liệu người dùng được bảo toàn nguyên vẹn.
- **Bảo mật Secrets:** Không có API keys hoặc mật khẩu cơ sở dữ liệu nào bị để lộ trong mã nguồn hoặc log.

---

## 3. KẾT LUẬN KIẾN TRÚC

Kiến trúc Phase 17.2.5 của Terra Trace đã chuyển đổi hoàn toàn từ một pipeline suy luận tuyến tính tĩnh sang một Compound AI System thích ứng toàn diện, bảo vệ nghiêm ngặt tính toàn vẹn chứng cứ và tự động cách ly rủi ro.
