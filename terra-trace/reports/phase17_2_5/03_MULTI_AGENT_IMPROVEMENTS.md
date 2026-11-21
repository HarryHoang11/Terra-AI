# BÁO CÁO 03 — CẢI TIẾN HỆ THỐNG ĐA TÁC NHÂN VÀ ĐỒNG THUẬN CÓ KIỂM SOÁT (PHASE 17.2.5)

**Dự án:** Terra AI / Terra Trace  
**Tập tin liên quan:** `packages/agents/query_normalizer.py`, `packages/agents/supervisor.py`, `packages/agents/critic.py`  

---

## 1. MỤC TIÊU VÀ BỐI CẢNH

Giai đoạn 17.2.2 và 17.2.4 đã phát hiện một số sai lệch trong cách hệ thống đa tác nhân báo cáo kết quả và xử lý truy vấn:
1. **Báo cáo sai phạm vi tác nhân:** Báo cáo trước đây khẳng định 4 domain agents chạy song song thực tế, nhưng một số trường hợp chỉ chạy truy vấn cơ sở dữ liệu giả lập.
2. **Xung đột định danh và câu hỏi mơ hồ:** Các câu hỏi thiếu số lô/mã vạch hoặc chứa nhiều mã đối nghịch dễ dẫn đến việc tác nhân tự chọn một mã ngẫu nhiên để trả lời thay vì yêu cầu người dùng làm rõ.

---

## 2. NHỮNG CẢI TIẾN CỐT LÕI ĐÃ TRIỂN KHAI

### 2.1. Chuẩn hóa Ngữ nghĩa và Phát hiện Xung đột Đa tác nhân (`QueryNormalizer`)

- **Kiểm tra Checksum Toán học nghiêm ngặt:**
  - GS1 Mod-10 Check Digit cho toàn bộ mã vạch GTIN-8, GTIN-12, GTIN-13, GTIN-14.
  - CAS Registry Number Checksum cho hóa chất và phụ gia độc hại.
- **Phát hiện Câu hỏi Mơ hồ (Principled Ambiguity Detection):**
  - Khi câu hỏi chứa từ 2 mã lô hoặc 2 mã vạch trở lên (ví dụ: `TC-76`: *"Kiểm tra mã A hay là mã B?"*), hệ thống không tự ý đoán mà đặt cờ `is_ambiguous = True` kèm lý do cụ thể, yêu cầu `CLARIFICATION`.
  - Khi câu hỏi quá ngắn (`sữa`, `thuốc`, `???`) hoặc không chứa bất kỳ định danh kiểm chứng nào, hệ thống chuyển sang chế độ làm rõ.
  - **Tránh gắn nhãn sai (False Ambiguity Prevention):** Đối với các câu hỏi hỏi về quy chuẩn hóa chất hoặc chất tạo màu (ví dụ: `E171 Titan Dioxit an toàn hay độc hại`), hệ thống nhận diện đây là câu hỏi tra cứu khoa học chứ không phải yêu cầu kiểm tra số lô sản phẩm.

### 2.2. Kiểm soát Đồng thuận Đa tác nhân và Báo cáo Minh bạch

- **Phân tách Rõ ràng giữa Trích xuất và Khẳng định:** Các tác nhân miền (`ProductAgent`, `FoodSafetyAgent`, `EnvironmentalAgent`, `ClinicalAgent`) chỉ cung cấp trích xuất chứng cứ kèm metadata nguồn (`publisher`, `source_url`, `timestamp`).
- **Triệt tiêu Ảo giác Đồng thuận (Consensus Hallucination):** Việc nhiều tác nhân cùng đưa ra nhận định không biến một khẳng định sai thành đúng nếu không có chứng cứ gốc xác thực trong kho dữ liệu.
- **Bảo toàn Quyền phủ quyết của Policy Gate:** Mọi tổng hợp từ Supervisor hoặc khuyến nghị từ Critic đều chỉ là đầu vào ứng viên (`candidate_answer`) cho Policy Gate kiểm tra độc lập.
