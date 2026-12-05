# PHASE A — BÁO CÁO KIỂM TOÁN KHO MÃ NGUỒN, PHẦN CỨNG & TẬP DỮ LIỆU COMPUTER VISION

- **Thời điểm kiểm toán (UTC):** `2026-12-05T10:16:30.341037+00:00`
- **Thư mục gốc Repository:** `D:\Terra_ai`
- **Đường dẫn Dataset:** `D:\Terra_ai\photo` (`tồn tại=True`)
- **Sẵn sàng huấn luyện có giám sát:** **`Chưa (Bị chặn)`** (`False`)

## 1. Thống kê Dataset (`photo`)

| Chỉ số | Giá trị thực đo |
|---|---|
| Thư mục con (`subdirs`) | `[]` (`0` thư mục) |
| Tổng số tệp | `44` |
| Ảnh đọc hợp lệ | `44` |
| Ảnh lỗi / không đọc được | `0` |
| Tệp phi-ảnh / Tệp nhãn & metadata | `0` / `0` (`[]`) |
| Dung lượng dataset | `9,691,788` bytes (`9.243 MiB`) |
| Số lượng theo thư mục | `{'.': 44}` |
| Định dạng & Hệ màu | Định dạng: `{'JPEG': 44}` \| Hệ màu: `{'RGB': 44}` |
| Kích thước (W×H) & Hướng ảnh | `{'960x1280': 35, '1280x960': 9}` \| `{'portrait': 35, 'landscape': 9}` |
| Chiều rộng min/mean/max (px) | `{'min': 960.0, 'max': 1280.0, 'mean': 1025.45}` |
| Chiều cao min/mean/max (px) | `{'min': 960.0, 'max': 1280.0, 'mean': 1214.55}` |
| Số ảnh có EXIF | `0` |
| Trùng lặp chính xác (SHA-256) | `0` nhóm |
| Gần trùng lặp (dHash <= 5) | `0` cặp |
| Trạng thái nhãn / cấu trúc lớp | `has_ground_truth_labels=False`, `has_class_directory_structure=False` |

## 2. Môi trường Phần cứng & Thư viện ML/CV

- **Python:** `3.14.8` (`C:\Users\Admin\AppData\Local\Python\pythoncore-3.14-64\python.exe`)
- **GPU (`nvidia-smi`):** `Quadro P2000, 512.36, 4096 MiB, 3030 MiB`
- **PyTorch CUDA khả dụng:** `False` (số thiết bị: `0`)
- **Tesseract OCR:** `True` (`tesseract v5.5.3.20260724`)
- **Thư viện đã kiểm tra:**
  - `torch`: `2.15.0+cpu`
  - `torchvision`: `CHƯA CÀI ĐẶT`
  - `timm`: `CHƯA CÀI ĐẶT`
  - `ultralytics`: `CHƯA CÀI ĐẶT`
  - `cv2`: `CHƯA CÀI ĐẶT`
  - `PIL`: `13.0.0`
  - `numpy`: `2.5.3`
  - `scipy`: `1.18.1`
  - `sklearn`: `1.9.1`
  - `albumentations`: `CHƯA CÀI ĐẶT`
  - `onnx`: `CHƯA CÀI ĐẶT`
  - `onnxruntime`: `CHƯA CÀI ĐẶT`
  - `pytesseract`: `0.3.13`
  - `pydantic`: `2.14.1`

## 3. Vấn đề Phát hiện & Điều kiện Chặn (Cổng Kiểm soát)

- **[CHẶN]** Dataset đang ở dạng thư mục phẳng chưa gán nhãn (0 thư mục con, 0 tệp nhãn JSON/CSV/TXT/XML). Phải xác định bài toán mục tiêu và nhãn chuẩn trước khi huấn luyện có giám sát.
- **[CHẶN]** PyTorch CUDA chưa khả dụng trong môi trường hiện tại (đang dùng bản CPU-only hoặc thiếu torchvision/ultralytics).
- **[CHẶN]** Thư viện torchvision chưa được cài đặt trong môi trường Python hiện tại.
