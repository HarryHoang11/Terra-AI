# BÁO CÁO 02 — ĐỘNG CƠ SUY LUẬN THÍCH ỨNG VÀ PHẢN BIỆN ĐỐI KHÁNG (PHASE 17.2.5)

**Dự án:** Terra AI / Terra Trace  
**Tập tin triển khai:** `packages/orchestrator/adaptive_reasoning.py`, `packages/agents/critic.py`  
**Bộ kiểm thử xác thực:** `tests/phase17_2_5/test_advanced_reasoning.py` (5/5 PASSED)  

---

## 1. MỤC TIÊU VÀ ĐỘNG LỰC THIẾT KẾ

Trong các phiên bản trước, pipeline suy luận cố định một lượt (single-shot execution) gặp rủi ro lớn khi truy vấn thiếu chứng cứ, chứa mã định danh bị che khuất hoặc có mâu thuẫn chéo miền.

Phase 17.2.5 giới thiệu:
1. **`AdaptiveReasoningEngine`**: Động cơ suy luận lập kế hoạch nhiều bước (`AdaptiveReasoningPlan`), có khả năng phát hiện thiếu chứng cứ để kích hoạt vòng lặp Dynamic Replanning.
2. **`CriticAgent`**: Tác nhân phản biện độc lập, đánh giá câu trả lời ứng viên trước khi chuyển tới cổng xác thực.

---

## 2. KIẾN TRÚC VÀ CƠ CHẾ HOẠT ĐỘNG

### 2.1. Quy trình Lập kế hoạch và Tái lập kế hoạch động (Dynamic Replanning Loop)

1. **Phân tích truy vấn (Normalized Context Extraction):** Trích xuất mã định danh và tập miền mục tiêu (`target_domains`).
2. **Khởi tạo kế hoạch ban đầu:** Tạo các bước truy xuất song song cho từng miền phát hiện được với bộ lọc chặt chẽ (lọc theo số lô, mã vạch hoặc mã CAS).
3. **Thực thi và Đánh giá chứng cứ:** Nếu kết quả trả về rỗng (`evidence_pool` rỗng), động cơ tự động kích hoạt replanning:
   - Nới lỏng điều kiện lọc số lô/mã hóa chất.
   - Mở rộng phạm vi tìm kiếm theo từ khóa tổng quát.
   - Giới hạn số lần tái lập kế hoạch tối đa (`max_replan_attempts = 2`).
4. **Tổng hợp câu trả lời ứng viên (`_synthesize_candidate`):**
   - Tuân thủ nguyên tắc trung thực: Khi số lô được truy vấn không tồn tại trong chứng cứ, hệ thống trả về `MatchStatus.NO_MATCH` với danh sách claim rỗng thay vì bịa đặt kết quả kiểm định.

### 2.2. Tác nhân Phản biện Độc lập (CriticAgent)

`CriticAgent` thực thi vai trò phản biện đối kháng (adversarial red-teaming) với 4 nhiệm vụ cốt lõi:
- **Phát hiện Claim không có bằng chứng (Unsupported Claims):** Bất kỳ phát biểu khẳng định nào không kèm `evidence_ids` hoặc trích dẫn ID không có trong cơ sở dữ liệu sẽ bị gắn nhãn vi phạm nghiêm trọng.
- **Phát hiện Xâm phạm chéo miền (Cross-Domain Contamination):** Cảnh báo khi một kết luận về an toàn thực phẩm dựa hoàn toàn vào dữ liệu quan trắc trạm khí quyển hoặc chất lượng nước ngầm.
- **Phát hiện Ảo giác từ OCR (OCR Hallucination Detection):** Đối chiếu các con số, hạn sử dụng và số lô với chuỗi OCR thô để phát hiện việc mô hình tự ý điền các ký tự bị mờ.
- **Hiệu chuẩn độ tin cậy (Calibrated Confidence):** Giảm điểm tin cậy tỷ lệ nghịch với số lượng và mức độ nghiêm trọng của các vấn đề phát hiện.

---

## 3. NGUYÊN TẮC BẤT BIẾN: POLICY GATE SUPREMACY

Một nguyên tắc an toàn tuyệt đối được cài đặt cứng vào mã nguồn:
```python
# Multi-agent or Critic majority vote can NEVER override Policy Gate rejection.
published = (gate_result.decision == VerifierDecision.PASS)
```
Dù CriticAgent đưa ra phán quyết `CritiqueVerdict.APPROVE` với độ tin cậy 1.0, nếu Policy Gate phát hiện bất kỳ vi phạm nào (như thiếu cảnh báo an toàn y tế, sai lệch số lô hoặc không có quyền truy cập hồ sơ bệnh nhân), câu trả lời sẽ **NGAY LẬP TỨC BỊ CHẶN (`BLOCK`)**.

---

## 4. KẾT QUẢ THỰC NGHIỆM ĐỘC LẬP

Bộ kiểm thử `test_advanced_reasoning.py` đã xác minh thành công 5/5 kịch bản:
- `test_critic_unsupported_claim_detection`: PASSED (Phát hiện claim không có bằng chứng).
- `test_critic_cross_domain_contamination`: PASSED (Phát hiện nhiễm chéo dữ liệu môi trường vào an toàn thực phẩm).
- `test_critic_ocr_hallucination_detection`: PASSED (Phát hiện hallucination số lô khi OCR bị mờ).
- `test_adaptive_reasoning_replanning_loop_on_empty_evidence`: PASSED (Tự động replan và tìm thấy chứng cứ thay thế khi bộ lọc ban đầu trả về rỗng).
- `test_policy_gate_supremacy_cannot_be_overridden_by_critic`: PASSED (Bảo vệ tính tối cao của Policy Gate trước sự đồng thuận của Critic).
