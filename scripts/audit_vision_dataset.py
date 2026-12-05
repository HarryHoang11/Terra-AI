#!/usr/bin/env python3
"""Phase A CLI: Non-destructive Vision Dataset & ML Runtime Auditor for Terra AI."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys
from typing import List, Optional

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from training.vision.dataset_audit import VisionDatasetAuditor, VisionDatasetAuditReport


_ISSUE_TRANSLATIONS_VI = {
    "No valid images found in dataset directory.": "Không tìm thấy tệp ảnh hợp lệ nào trong thư mục dataset.",
    "Dataset is flat and unlabeled (0 subdirectories, 0 JSON/CSV/TXT/XML annotation files). Target task and ground-truth labels must be defined before supervised training.": "Dataset đang ở dạng thư mục phẳng chưa gán nhãn (0 thư mục con, 0 tệp nhãn JSON/CSV/TXT/XML). Phải xác định bài toán mục tiêu và nhãn chuẩn trước khi huấn luyện có giám sát.",
    "PyTorch CUDA is unavailable in active runtime (CPU-only PyTorch build or missing torchvision/ultralytics).": "PyTorch CUDA chưa khả dụng trong môi trường hiện tại (đang dùng bản CPU-only hoặc thiếu torchvision/ultralytics).",
    "torchvision is not installed in active Python environment.": "Thư viện torchvision chưa được cài đặt trong môi trường Python hiện tại.",
}


def _translate_issue_vi(issue: str) -> str:
    if issue in _ISSUE_TRANSLATIONS_VI:
        return _ISSUE_TRANSLATIONS_VI[issue]
    if issue.startswith("Found ") and "corrupted/unreadable image file" in issue:
        return f"Phát hiện tệp ảnh bị lỗi hoặc không đọc được ({issue})."
    if issue.startswith("Dataset directory does not exist: "):
        return f"Thư mục dataset không tồn tại: {issue.split(': ', 1)[1]}"
    return issue


def render_markdown_report(report: VisionDatasetAuditReport) -> str:
    s = report.summary
    e = report.environment
    lines: List[str] = [
        "# PHASE A — BÁO CÁO KIỂM TOÁN KHO MÃ NGUỒN, PHẦN CỨNG & TẬP DỮ LIỆU COMPUTER VISION",
        "",
        f"- **Thời điểm kiểm toán (UTC):** `{report.audit_timestamp_utc}`",
        f"- **Thư mục gốc Repository:** `{report.repo_root}`",
        f"- **Đường dẫn Dataset:** `{s.dataset_root_abs}` (`tồn tại={s.exists}`)",
        f"- **Sẵn sàng huấn luyện có giám sát:** **`{'Có' if s.supervised_training_ready else 'Chưa (Bị chặn)'}`** (`{s.supervised_training_ready}`)",
        "",
        "## 1. Thống kê Dataset (`photo`)",
        "",
        "| Chỉ số | Giá trị thực đo |",
        "|---|---|",
        f"| Thư mục con (`subdirs`) | `{s.subdirs}` (`{len(s.subdirs)}` thư mục) |",
        f"| Tổng số tệp | `{s.total_files}` |",
        f"| Ảnh đọc hợp lệ | `{s.total_valid_images}` |",
        f"| Ảnh lỗi / không đọc được | `{s.corrupted_count}` |",
        f"| Tệp phi-ảnh / Tệp nhãn & metadata | `{len(s.non_image_files)}` / `{len(s.metadata_or_label_files)}` (`{s.metadata_or_label_files}`) |",
        f"| Dung lượng dataset | `{s.total_size_bytes:,}` bytes (`{s.total_size_mb} MiB`) |",
        f"| Số lượng theo thư mục | `{s.files_per_folder}` |",
        f"| Định dạng & Hệ màu | Định dạng: `{s.image_format_counts}` \\| Hệ màu: `{s.color_mode_counts}` |",
        f"| Kích thước (W×H) & Hướng ảnh | `{s.dimension_counts}` \\| `{s.orientation_counts}` |",
        f"| Chiều rộng min/mean/max (px) | `{s.width_stats}` |",
        f"| Chiều cao min/mean/max (px) | `{s.height_stats}` |",
        f"| Số ảnh có EXIF | `{s.exif_images_count}` |",
        f"| Trùng lặp chính xác (SHA-256) | `{len(s.exact_duplicate_groups)}` nhóm |",
        f"| Gần trùng lặp (dHash <= 5) | `{len(s.near_duplicate_pairs)}` cặp |",
        f"| Trạng thái nhãn / cấu trúc lớp | `has_ground_truth_labels={s.has_ground_truth_labels}`, `has_class_directory_structure={s.has_class_directory_structure}` |",
        "",
        "## 2. Môi trường Phần cứng & Thư viện ML/CV",
        "",
        f"- **Python:** `{e.python_version}` (`{e.python_executable}`)",
        f"- **GPU (`nvidia-smi`):** `{e.nvidia_smi_summary or 'Không phát hiện'}`",
        f"- **PyTorch CUDA khả dụng:** `{e.torch_cuda_available}` (số thiết bị: `{e.torch_cuda_device_count}`)",
        f"- **Tesseract OCR:** `{e.tesseract_available}` (`{e.tesseract_version}`)",
        "- **Thư viện đã kiểm tra:**",
    ]
    for pkg, ver in e.packages.items():
        lines.append(f"  - `{pkg}`: `{ver if ver is not None else 'CHƯA CÀI ĐẶT'}`")

    lines.append("")
    lines.append("## 3. Vấn đề Phát hiện & Điều kiện Chặn (Cổng Kiểm soát)")
    lines.append("")
    if s.blocking_issues:
        for iss in s.blocking_issues:
            lines.append(f"- **[CHẶN]** {_translate_issue_vi(iss)}")
    else:
        lines.append("- Không có điều kiện chặn kỹ thuật.")

    return "\n".join(lines) + "\n"


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Audit Vision Dataset and ML Runtime for Terra AI.")
    parser.add_argument(
        "--dataset-dir",
        type=Path,
        default=REPO_ROOT / "photo",
        help="Target dataset directory to inspect (read-only).",
    )
    parser.add_argument(
        "--json-out",
        type=Path,
        default=REPO_ROOT / "reports" / "phase_vision" / "phase_a_dataset_audit.json",
        help="Path to write JSON audit evidence.",
    )
    parser.add_argument(
        "--md-out",
        type=Path,
        default=REPO_ROOT / "reports" / "phase_vision" / "PHASE_A_DATASET_AUDIT.md",
        help="Path to write Markdown summary report.",
    )
    args = parser.parse_args(argv)

    auditor = VisionDatasetAuditor()
    report = auditor.audit_directory(args.dataset_dir, repo_root=REPO_ROOT)

    args.json_out.parent.mkdir(parents=True, exist_ok=True)
    args.json_out.write_text(report.model_dump_json(indent=2), encoding="utf-8")

    args.md_out.parent.mkdir(parents=True, exist_ok=True)
    args.md_out.write_text(render_markdown_report(report), encoding="utf-8")

    print(f"Dataset audited: {report.summary.dataset_root_abs}")
    print(f"Valid images: {report.summary.total_valid_images}/{report.summary.total_files}, Corrupted: {report.summary.corrupted_count}")
    print(f"Supervised ready: {report.summary.supervised_training_ready}")
    print(f"Blocking issues: {len(report.summary.blocking_issues)}")
    for iss in report.summary.blocking_issues:
        print(f"  - {iss}")
    return 0 if report.summary.exists else 1


if __name__ == "__main__":
    raise SystemExit(main())
