# PHASE A — BÁO CÁO PHÂN TÍCH SÂU DATASET, OCR DIAGNOSTICS & ĐỀ XUẤT PHASE B

> Tài liệu bổ sung cho [PHASE_A_DATASET_AUDIT.md](file:///D:/Terra_ai/reports/phase_vision/PHASE_A_DATASET_AUDIT.md) và [phase_a_dataset_audit.json](file:///D:/Terra_ai/reports/phase_vision/phase_a_dataset_audit.json), ghi nhận toàn bộ kết quả kiểm tra bằng mắt thường + đo đạc thực nghiệm OCR trước khi đề xuất sang Phase B.

---

## 1. Nội dung Thực tế của 44 Ảnh trong `D:\Terra_ai\photo\`

Qua kiểm tra toàn bộ **44/44 ảnh** bằng contact sheet kết hợp với thống kê từ `VisionDatasetAuditor`:
- **Chủ đề thực tế:** 100% là **ảnh chụp bằng điện thoại ngoài thực tế tại siêu thị/cửa hàng đối với bao bì thực phẩm & đồ uống** (cả sản phẩm Việt Nam và nhập khẩu có tem nhãn phụ tiếng Việt: *Kinh Do, Vinamilk, CP-Meiji, Lotte Yukimi, Ông Kim's, Ichiban, Lee Kum Kee, Facely, TH true TEA, Cung Đình, Welna Karaage, Golden Farm, Tấn Lộc, TitSi, Coop Select, Marigold, Ông Bầu, Pocky*, v.v.).
- **Đặc điểm ghép cặp & chia nhóm thời gian:** Tên file có định dạng `<timestamp>_<id>_<id>_<hex>.jpg` không có EXIF, chia làm 3 cụm thời gian chụp (`#01–#07`, `#08–#20`, `#21–#44`), trong đó **phần lớn là các cặp mặt trước & mặt sau/nhãn thành phần của cùng một sản phẩm** (ví dụ: `#08/#09`, `#10/#11`, `#13/#14`, `#15/#16`, `#17/#18`, `#19/#20`, `#22/#23`, `#24/#25`, `#26/#27`, `#28/#29`, `#31/#32`, `#33/#34`, `#35/#36`, `#37/#38`, `#39/#40`, `#41/#42`, `#43/#44`).
- **Thách thức vật lý thực tế:**
  - `9/44` ảnh ở hướng ngang (`1280x960`) thực chất là ảnh chụp bao bì bị xoay 90° (`#04, #07, #08, #09, #12, #20, #36, #39, #41`).
  - Nhiều bề mặt là chai/hũ cong (`#15–#18, #24–#29, #31–#34, #37–#38`), túi nilon/bạc lóa sáng (`#06, #21, #30`), có tay cầm che một phần chữ (`#01, #02, #20`), và độ sắc nét (`lap_var`) trải rộng từ `15.8` đến `1063.7` (trung vị `157.5`).
- **Tình trạng nhãn (`Labels`):**
  - Không khớp bất kỳ mẫu nào trong `tests/fixtures/images/manifest.json` (`0/20`).
  - **Không có thư mục con**, **không có file `.json`/`.csv`/`.txt`/`.xml`** chứa nhãn lớp hay bounding box. Do đó theo Nguyên tắc 2, 3 và 11, **CHƯA ĐỦ ĐIỀU KIỆN để huấn luyện có giám sát ngay**.

---

## 2. Thử nghiệm Thực chứng Baseline Tesseract OCR Hiện có của Terra AI

Khi chạy `TesseractOCREngine.process_image(language="vi")` (`tesseract v5.5.3.20260724`, ngôn ngữ `eng/osd/vie`) trên 5 ảnh mẫu:

| Ảnh thử nghiệm | Kích thước | Số token OCR | Kết quả thực tế | Nguyên nhân vật lý |
|---|---|:---:|---|---|
| `#01` Kinh Do (mặt sau túi xanh) | `960x1280` | **0** | `""` (rỗng) | Chữ đen trên nền xanh lá đậm + phản quang túi nilon |
| `#04` Vinamilk Nha Đam | `1280x960` | 185 | Nhiễu ký tự (`TỊIJ(PHÂMBÍ9INU-...`) | Ảnh nằm ngang (xoay 90°), Tesseract đọc sai hướng |
| `#08` Lotte Yukimi (mặt trước) | `1280x960` | 5 | Rác (`_BSS%4GG%.as WEYF...`) | Nền đồ họa đậm + xoay 90° |
| `#21` Welna Karaage (túi đen bóng) | `960x1280` | **0** | `""` (rỗng) | Bề mặt foil đen lóa sáng đèn siêu thị |
| `#44` Pocky (tem nhãn phụ trắng) | `960x1280` | **364** | Đọc được khá rõ nội dung tiếng Việt | Nền tem trắng tương phản cao, chữ thẳng đứng |

**Kết luận kỹ thuật từ phép thử:** Pipeline OCR hiện tại của Terra AI thất bại hoàn toàn (`0–5 tokens`) khi thiếu bước **phát hiện hướng xoay (`0°/90°/180°/270°`)**, **phân loại bề mặt/chất lượng ảnh**, và/hoặc **khoanh vùng nhãn phụ/bảng thành phần (ROI)** trước khi đưa vào Tesseract.

---

## 3. Tác động Phát hiện lên Bộ Kiểm thử Hiện có (Regression Guard)

Chạy trước kiểm thử baseline (`68` items) cho kết quả **`67 PASSED, 1 FAILED`**:
- **Test bị FAIL:** `tests/test_ocr_harness.py::test_ocr_harness_reports_blocked_on_repo_root` (`assert 44 == 0`).
- **Nguyên nhân gốc:** Bài test gọi `PhysicalOCREvaluationHarness().evaluate_directory(repo_root)` và khẳng định repo root (`D:\Terra_ai`) chứa `0` file ảnh hợp lệ. Vì `D:\Terra_ai\photo\` vừa được thêm chứa `44` ảnh `.jpg`, `scan_for_images(repo_root)` quét đệ quy toàn `D:\Terra_ai` và tìm ra cả `44` ảnh này → báo `INVALID_MANIFEST` thay vì `NO_IMAGES`.
- **Chưa sửa tự động** để bảo tồn dữ liệu gốc và không làm yếu test; cần chủ dự án quyết định quy ước đặt dữ liệu (`photo/` vs loại trừ/tách thư mục dữ liệu raw trong harness/test).

---

## 4. Vấn đề Toolchain Phần cứng & Phần mềm cho Phase B–E

- **GPU thực tế:** `NVIDIA Quadro P2000` (`4096 MiB` VRAM), Driver **`512.36`** (CUDA tối đa theo driver là **`11.6`**).
- **Python Environment hiện tại (`Python 3.14.8`):** Đang cài `torch 2.15.0+cpu` (`torch.cuda.is_available() == False`), **THIẾU `torchvision`, `timm`, `ultralytics`, `cv2`, `albumentations`, `onnxruntime`**.
- **Hệ quả:** Muốn train thật bằng PyTorch cần xác nhận:
  1. Cài bổ sung thư viện CV (`torchvision`, `timm`/`ultralytics`) trong môi trường cô lập (`.venv_vision`) hay trực tiếp vào Python hiện tại mà không làm nhiễu `requirements.lock` runtime;
  2. Chấp nhận train **CPU** (rất nhanh cho ~44–200 ảnh với `MobileNetV3-Small`/`ResNet18`) hay nâng cấp Driver NVIDIA để dùng PyTorch CUDA trên Quadro P2000 4 GB.

---

## 5. Đề xuất Kiến trúc & Phương án Bài toán cho Phase B (Chờ Phê duyệt)

### 5.1. Vị trí tích hợp đúng chuẩn Terra AI (Mục 7 prompt)
Thay vì tạo thư mục gốc trùng lặp `src/vision/` (không khớp `pyproject.toml` dùng `pythonpath = [".", "packages"]`), đề xuất cấu trúc gắn liền vào kiến trúc hiện có:
- **Huấn luyện & Dataset pipeline:** `training/vision/` (`datasets/`, `models/`, `trainer/`, `evaluation/`, `inference/`) — **đã khởi tạo bước đầu `training/vision/dataset_audit.py`**.
- **Dịch vụ runtime tích hợp:** kết nối kết quả sang `services/vision/` (`SafeImageValidator`, `PackagingCategory`, `VisionExtractionService`).
- **Script CLI:** `scripts/` (`scripts/audit_vision_dataset.py`).
- **Tests & Artifacts:** `tests/test_vision_*.py` (hoặc `tests/vision/`) và `artifacts/vision/` (khai báo trong `.gitignore` để không đẩy checkpoint nhị phân lớn vào Git).

### 5.2. So sánh các Bài toán ML Phù hợp với 44 Ảnh Hiện có

| Phương án bài toán | Yêu cầu nhãn bổ sung | Khả thi với `N = 44` ảnh? | Giá trị thực tế cho Terra AI |
|---|---|---|---|
| **Option 1: Coarse Packaging / Side / Orientation Classification** (`MobileNetV3-Small` / `ResNet18`) | Cần **file nhãn CSV/JSON** xác nhận của chủ dự án (VD: `front` vs `back_label`, hoặc `carton`/`bottle`/`pouch` theo `PackagingCategory`, hoặc `orientation`) | **Trung bình–Hạn chế** (~30 train / 7 val / 7 test → bắt buộc transfer learning đóng băng backbone, dễ có phương sai cao trên test nhỏ) | Tự động lọc mặt nhãn dinh dưỡng & xoay đúng chiều trước khi chạy Tesseract OCR |
| **Option 2: Similarity Learning / Visual Embedding Extraction** (`MobileNetV3` / `EfficientNet-B0` metric learning) | Dùng nhóm cặp sản phẩm (`front ↔ back` cùng 1 sản phẩm, ~17 cặp hiện diện rõ) hoặc self-supervised | **Khả thi ngay sau khi chốt group sản phẩm** (giữ nguyên nhóm front/back không tách cắt lẻ gây leakage) | Tra cứu/ghép nối bao bì sản phẩm trực quan |
| **Option 3: Object Detection (`YOLOv8n`) khoanh vùng Nhãn phụ / Thành phần / Barcode / HSD** | Bắt buộc có **bounding boxes** (YOLO `.txt` hoặc COCO `.json`) | **Không đủ nếu `N=44` chưa có bbox** (chỉ khả thi sau khi annotate bbox) | Giải quyết tận gốc lỗi OCR đọc 0 chữ ở `#01, #08, #21` |
| **Option 4: SKU / Product Name Multi-class Classification** | Tên sản phẩm riêng lẻ (~25+ loại) | **KHÔNG KHẢ THI** (mỗi lớp chỉ 1–2 ảnh, không thể chia train/val/test) | Không khuyến nghị |
