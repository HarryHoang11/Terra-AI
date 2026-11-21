# Terra AI — Physical OCR Evaluation Dataset & Annotation Guidelines

## 1. Mục đích & Tiêu chuẩn Benchmark

Thư mục này được sử dụng để quản lý tập dữ liệu hình ảnh nhãn bao bì sản phẩm và tệp định nghĩa [`manifest.json`](manifest.json) phục vụ đánh giá chất lượng hệ thống OCR (Optical Character Recognition) của Terra AI theo **Phase 6A Benchmark Quality Gate**.

Hệ thống đánh giá đo lường 3 chỉ số cốt lõi:
- **Character Error Rate (CER):** Sai số cấp ký tự (Yêu cầu ngưỡng chuẩn $\le 5\%$).
- **Word Error Rate (WER):** Sai số cấp từ (Yêu cầu ngưỡng chuẩn $\le 15\%$).
- **Barcode / Lot Exact Match Rate:** Tỷ lệ trích xuất chính xác trường định danh số lô / mã vạch (Yêu cầu $\ge 98\%$).

---

## 2. Quy định An toàn, Đạo đức & Bảo mật Dữ liệu (Strict PII & Copyright)

1. **Tuyệt đối không lưu trữ PII (Personally Identifiable Information):**
   - Nghiêm cấm đưa vào hình ảnh khuôn mặt người, thẻ căn cước công dân (CCCD), hộ chiếu, thẻ ngân hàng, địa chỉ nhà riêng, hóa đơn cá nhân hoặc số điện thoại riêng tư.
   - Chỉ sử dụng nhãn bao bì thương mại đã lưu hành công khai trên thị trường hoặc mẫu in phòng thí nghiệm.
2. **Quyền sở hữu & Bản quyền (Provenance & Licensing):**
   - Mọi mẫu ảnh phải ghi rõ trường `license` (ví dụ: `In-house Photography / Fair Use Physical Packaging Benchmark`).
   - Ưu tiên ảnh chụp trực tiếp từ các sản phẩm hàng tiêu dùng phổ thông hoặc sản phẩm nhãn riêng của Terra AI.
3. **Phân định Tuyệt đối giữa Dữ liệu Thật (Physical) và Dữ liệu Tổng hợp (Synthetic):**
   - **Ảnh tổng hợp (`is_synthetic: true`):** Chỉ dùng cho smoke test, kiểm tra thuật toán harness trong CI nội bộ.
   - **Rào chắn an toàn (Safety Barrier):** Bất kỳ dataset nào mang cờ `is_synthetic: true` đều bị hệ thống đánh giá chặn ở trạng thái `SYNTHETIC_ONLY` $\rightarrow$ Release Gate **BLOCKED**. Không một ảnh tổng hợp nào được phép cấp chứng chỉ Production.

---

## 3. Quy chuẩn Annotation Chi tiết (Standard Annotation Guidelines)

Mọi ảnh trong thư mục bắt buộc phải được khai báo trong [`manifest.json`](manifest.json) tuân theo schema Pydantic `OCRDatasetManifest` (`extra="forbid"`):

### 3.1. Chuẩn hóa Tiếng Việt & Unicode NFC
- Toàn bộ nội dung phiên âm `ground_truth_text` bắt buộc phải sử dụng mã hóa **UTF-8 với chuẩn Unicode NFC (Canonical Composition)**.
- Không sử dụng ký tự tổ hợp rời rạc (NFD). Ví dụ: `Sữa` phải là ký tự NFC `\u0053\u1eefa`, không được để NFD `\u0053\u0075\u031b\u0303\u0061`.
- Giữ nguyên toàn bộ dấu câu, dấu cách, và ngắt dòng (`\n`) tương ứng với từng dòng in trên nhãn sản phẩm.

### 3.2. Quy tắc Bảo toàn Ký tự Mơ hồ (Ambiguity Preservation Rules)
- **Không tự ý đoán hoặc sửa ký tự:** Ghi lại chính xác ký tự in trên bao bì.
- **Mơ hồ $0$ (số không) vs $O$ (chữ O in hoa):** Nếu nhãn in chữ $O$ trong dãy số (ví dụ: `LOT-VN2O26-001`), ghi đúng chữ `O`. Trình trích xuất `VisionExtractionService` sẽ ghi nhận `raw_value = "LOT-VN2O26-001"`, đánh dấu cờ cảnh báo `ambiguities`, hạ mức tin cậy xuống `MEDIUM`, đặt `normalized_value = None` và yêu cầu người kiểm định phê duyệt (`needs_human_review = True`).
- **Mơ hồ $1$ (số một) vs $I$ (chữ I in hoa):** Nếu nhãn in `LOT-MED1I98`, phiên âm chính xác `1I`.
- **Mơ hồ $8$ (số tám) vs $B$ (chữ B in hoa):** Nếu in phun nhòe mực dạng `LOT-8B88B07`, phiên âm chính xác `8B88B07`.

### 3.3. Định dạng Ngày tháng & Mã vạch
- **Hạn sử dụng (`ground_truth_expiration_date` / `HSD:`):** Chuẩn hóa dạng ISO 8601 `YYYY-MM-DD` nếu rõ ràng, hoặc giữ nguyên chuỗi gốc nếu định dạng `DD/MM/YYYY`.
- **Mã vạch (`ground_truth_barcode`):** Dãy số nguyên không chứa khoảng trắng hoặc ký tự đặc biệt (ví dụ: `8935012345010`).

---

## 4. Phân loại Trạng thái Chất lượng Mẫu (`quality_status`)

Mỗi mẫu trong `manifest.json` có thể được gắn cờ trạng thái:
- **`benchmark_ready` (Mặc định):** Ảnh sắc nét, đầy đủ thông tin, đạt chuẩn đưa vào tính điểm CER/WER.
- **`low_quality`:** Ảnh chụp trong điều kiện thách thức (lóa sáng kim loại, bề mặt cong, ánh sáng yếu), vẫn dùng để đo độ bền bỉ của mô hình.
- **`corrupted`:** Ảnh lỗi cấu trúc tệp (bị từ chối bởi `SafeImageValidator`).
- **`unreadable`:** Nhãn bị rách, bong tróc hoặc che khuất hoàn toàn.

### Cờ Loại trừ khỏi Chấm điểm (`exclude_from_scoring`)
- Nếu một mẫu ảnh được đưa vào phục vụ nghiên cứu thử nghiệm hoặc chẩn đoán riêng mà không muốn ảnh hưởng đến tỷ lệ đạt chuẩn của Quality Gate, gắn `exclude_from_scoring: true`.
- Hệ thống đánh giá sẽ bỏ qua mẫu này khi tính trung bình CER và WER, nhưng vẫn kiểm tra tính toàn vẹn của tệp ảnh trên đĩa.

---

## 5. Rào chắn Chống Tấn công Đường dẫn (Path Traversal Protection)

- Trường `image_file` trong manifest chỉ được phép chứa tên tệp tương đối nội bộ (ví dụ: `sample_carton_01_clear.jpg`).
- **Nghiêm cấm:**
  - Không được chứa dấu lùi thư mục `..` (ví dụ: `../../etc/passwd` hoặc `../sample.jpg`).
  - Không được chứa đường dẫn tuyệt đối bắt đầu bằng `/`, `\` hoặc ký tự ổ đĩa `C:`.
- Mọi vi phạm đường dẫn sẽ bị `OCRSampleAnnotation` phát hiện ở tầng Pydantic schema validation và từ chối tải tệp.

---

## 6. Quy trình Đóng góp Dữ liệu & Đánh giá Độc lập (Phase 8.2 Evaluation Workflow)

Để đưa Stage 6 từ `BLOCKED [NO_IMAGES]` sang `PASS [BENCHMARK_PASSED]`:
1. **Thu thập ảnh thực tế:** Chụp ảnh 20 sản phẩm thực tế theo đúng danh sách tệp định nghĩa trong [`manifest.json`](manifest.json) hoặc sử dụng mẫu nhãn mới theo [`annotation_template.json`](annotation_template.json).
2. **Lưu trữ & Kiểm tra An toàn:** Lưu các tệp `.jpg` vào đúng thư mục `terra-trace/tests/fixtures/images/`.
3. **Chạy Công cụ Đánh giá Độc lập (Evaluation Runner):**
   ```powershell
   python terra-trace/scripts/evaluate_ocr.py --dataset-dir terra-trace/tests/fixtures/images --engine auto --output terra-trace/reports/ocr_evaluation_results.json
   ```
   Lệnh này tạo báo cáo bảng chi tiết từng mẫu (CER, WER, Lot match, Barcode match) và xuất tệp JSON kết quả chi tiết.
4. **Kiểm tra Release Gate:**
   ```powershell
   python terra-trace/scripts/release_gate.py
   ```
