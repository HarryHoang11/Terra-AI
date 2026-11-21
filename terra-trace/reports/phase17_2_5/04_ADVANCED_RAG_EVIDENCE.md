# BÁO CÁO 04 — HỆ THỐNG RAG NÂNG CAO, BM25 THUẦN PYTHON VÀ PHÁT HIỆN MÂU THUẪN NGUỒN (PHASE 17.2.5)

**Dự án:** Terra AI / Terra Trace  
**Tập tin triển khai:** `services/retrieval/hybrid_retrieval.py`, `services/retrieval/repository_contract.py`  
**Bộ kiểm thử xác thực:** `tests/phase17_2_5/test_advanced_rag.py` (4/4 PASSED)  

---

## 1. MỤC TIÊU VÀ ĐỘNG LỰC KỸ THUẬT

Hệ thống RAG ban đầu chỉ dựa vào Cosine Distance trên vector nhúng hoặc tìm kiếm từ khóa SQL đơn giản (`LIKE %...%`), dẫn đến các hạn chế:
- **Từ vựng chính xác (Exact Term Matching):** Vector embedding thường thất bại khi phân biệt các mã số lô rất giống nhau (ví dụ: `LOT-2026-A` và `LOT-2026-B`), vì không gian nhúng biểu diễn chúng gần như trùng nhau.
- **Mâu thuẫn giữa các cơ quan quản lý:** Khi FDA cho phép phụ gia dưới 1% nhưng EFSA cấm hoàn toàn, hệ thống RAG truyền thống thường hòa trộn và đưa ra kết luận trung bình sai lệch.

---

## 2. KIẾN TRÚC VÀ CÁC THÀNH PHẦN TRIỂN KHAI

### 2.1. Bộ chấm điểm từ vựng BM25 thuần Python (`BM25Scorer`)

Không phụ thuộc vào các thư viện C/Rust cồng kềnh khó triển khai, `BM25Scorer` được viết hoàn toàn bằng Python với đầy đủ các chuẩn toán học của thuật toán Okapi BM25:
$$IDF(q_i) = \ln \left( \frac{N - n(q_i) + 0.5}{n(q_i) + 0.5} + 1 \right)$$
$$Score(D, Q) = \sum_{i=1}^n IDF(q_i) \cdot \frac{f(q_i, D) \cdot (k_1 + 1)}{f(q_i, D) + k_1 \cdot \left(1 - b + b \cdot \frac{|D|}{avgdl}\right)}$$
- Tham số chuẩn: $k_1 = 1.5$, $b = 0.75$.
- Xử lý ngôn ngữ: Tokenizer hỗ trợ cả tiếng Anh và tiếng Việt, tách từ theo dấu phân cách và chuẩn hóa chữ thường.

### 2.2. Hợp nhất Xếp hạng Nghịch đảo (Reciprocal Rank Fusion - RRF)

Kết hợp kết quả tìm kiếm từ khóa từ BM25 và tìm kiếm ngữ nghĩa từ Vector Search theo giải thuật RRF:
$$RRF\_Score(d) = \sum_{m \in M} \frac{1}{k + r_m(d)}$$
- Hằng số làm mịn $k = 60$.
- Đảm bảo các tài liệu xuất hiện ở vị trí cao trong cả hai danh sách tìm kiếm sẽ nhận được trọng số vượt trội, giúp kết quả có độ chính xác thực thể (mã lô, số vạch) đồng thời bảo toàn ngữ cảnh ngữ nghĩa phong phú.

### 2.3. Phát hiện Mâu thuẫn Nguồn (`CrossSourceContradictionDetector`)

- Phân tích và đối chiếu chéo các bản ghi cùng nói về một thực thể (ví dụ: chất phụ gia E171, kháng sinh Ciprofloxacin, hàm lượng chì).
- Tự động phát hiện các cặp nguồn có kết luận trái ngược nhau:
  - Một nguồn cho phép / đạt chuẩn (`cho phép`, `an toàn`, `đạt chuẩn`).
  - Một nguồn cảnh báo / cấm / thu hồi (`cấm`, `thu hồi`, `độc hại`, `nguy hiểm`).
- Khi phát hiện mâu thuẫn, hệ thống gắn cờ `has_contradiction = True` và chuyển trạng thái kết quả sang `CONTRADICTED` để người dùng được thông báo đa chiều thay vì nhận một câu trả lời ảo giác phiến diện.

---

## 3. KẾT QUẢ KIỂM THỬ XÁC MINH

Bộ kiểm thử `test_advanced_rag.py` đạt 4/4 PASSED:
1. `test_bm25_scorer_weighting`: Xác minh độ chính xác tính toán IDF và tần suất từ trong tài liệu ngắn/dài.
2. `test_reciprocal_rank_fusion`: Xác minh hợp nhất thứ hạng chuẩn xác với k=60.
3. `test_cross_source_contradiction_detection`: Phát hiện thành công mâu thuẫn giữa quy định của FDA và EFSA về phụ gia Titan Dioxit E171.
4. `test_hybrid_pipeline_with_bm25_and_contradictions`: Kiểm tra tích hợp đường ống lai hoàn chỉnh.
