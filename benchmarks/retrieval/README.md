# Terra AI — Semantic Retrieval Evaluation Benchmark & Guidelines

## 1. Mục đích & Nguyên tắc cốt lõi

Thư mục này được sử dụng để lưu trữ tập dữ liệu benchmark truy xuất ngữ nghĩa ([`manifest.json`](manifest.json)) và tài liệu hướng dẫn gán nhãn chuẩn ([`annotation_template.json`](annotation_template.json)) cho hệ thống Semantic Retrieval của Terra AI theo chuẩn **Phase 9H**.

### Nguyên tắc bắt buộc:
1. **Không tạo nhãn giả:** Chỉ các cặp (Truy vấn, Bằng chứng liên quan) được chuyên gia kiểm chứng thủ công mới được đưa vào manifest chính thức.
2. **Tách biệt chất lượng xếp hạng và tính xác thực của dữ liệu:** Điểm tương đồng vector cao ($\text{similarity} \ge 0.90$) **không bao giờ** tự động nâng cấp trạng thái từ `ReviewStatus.RAW` lên `ReviewStatus.VERIFIED`.
3. **Fail-Closed Reporting:** Khi chưa có bộ dữ liệu ground truth do chuyên gia phê duyệt, hệ thống đánh giá bắt buộc phải báo cáo trung thực trạng thái `BLOCKED [NO_GROUND_TRUTH]`.

---

## 2. Tiêu chuẩn đo lường Information Retrieval (IR)

Hệ thống đánh giá đo lường 3 chỉ số IR tiêu chuẩn:
- **Precision@K:** Tỷ lệ tài liệu liên quan trong top $K$ kết quả trả về.
  $$\text{Precision@}K = \frac{|\text{Retrieved}_K \cap \text{Relevant}|}{K}$$
- **Recall@K:** Tỷ lệ tài liệu liên quan tìm được trong top $K$ so với toàn bộ tập tài liệu liên quan đã biết.
  $$\text{Recall@}K = \frac{|\text{Retrieved}_K \cap \text{Relevant}|}{|\text{Relevant}|}$$
- **Mean Reciprocal Rank (MRR):** Giá trị trung bình nghịch đảo thứ hạng của tài liệu liên quan đầu tiên tìm được.
  $$\text{MRR} = \frac{1}{|Q|} \sum_{i=1}^{|Q|} \frac{1}{\text{rank}_i}$$

---

## 3. Quy trình gán nhãn Ground Truth (Annotation Workflow)

1. **Xác định truy vấn người dùng:** Soạn thảo truy vấn tiếng Việt có dấu chuẩn Unicode NFC mô phỏng câu hỏi thực tế của khách hàng hoặc thanh tra.
2. **Xác định ID bằng chứng liên quan (`relevant_evidence_ids`):** Truy xuất các `evidence_id` có trong cơ sở dữ liệu hoặc kho bằng chứng thật.
3. **Khai báo vào `manifest.json`:** Khai báo theo schema `RetrievalBenchmarkManifest` (`extra="forbid"`).
4. **Chạy đánh giá:**
   ```powershell
   python scripts/evaluate_retrieval.py --benchmark-file benchmarks/retrieval/manifest.json --output reports/retrieval_evaluation_results.json
   ```

