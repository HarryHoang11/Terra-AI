"""Phase A Computer Vision Dataset & Environment Auditor for Terra AI.

Integrates directly with `services.vision.extraction.SafeImageValidator` without mutating
source image directories or fabricating labels/synthetic samples.
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
import hashlib
import importlib
import os
from pathlib import Path
import shutil
import statistics
import subprocess
import sys
from typing import Dict, List, Optional, Set, Tuple

import numpy as np
from PIL import ExifTags, Image, ImageOps
from pydantic import BaseModel, ConfigDict, Field

from services.vision.extraction import ImageValidationError, SafeImageValidator

IMAGE_EXTENSIONS: Set[str] = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tiff", ".tif", ".gif"}
METADATA_EXTENSIONS: Set[str] = {".json", ".csv", ".tsv", ".txt", ".xml", ".yaml", ".yml", ".parquet"}


class ImageAuditRecord(BaseModel):
    """Per-image read-only audit telemetry record."""

    model_config = ConfigDict(extra="forbid")

    relative_path: str
    folder: str
    size_bytes: int = Field(..., ge=0)
    image_format: str
    color_mode: str
    width: int = Field(..., ge=1)
    height: int = Field(..., ge=1)
    aspect_ratio: float = Field(..., gt=0.0)
    orientation: str
    sha256: str
    dhash_64: str
    has_exif: bool
    exif_keys: List[str] = Field(default_factory=list)
    mean_luma: float
    glare_pct: float
    dark_pct: float
    sharpness_laplacian_var: float


class DuplicatePair(BaseModel):
    """Exact or perceptual duplicate pair discovered during audit."""

    model_config = ConfigDict(extra="forbid")

    kind: str
    file_a: str
    file_b: str
    hamming_distance: int = Field(..., ge=0)


class MLEnvironmentInfo(BaseModel):
    """Detected Python ML/CV dependencies and GPU/CUDA capabilities."""

    model_config = ConfigDict(extra="forbid")

    python_executable: str
    python_version: str
    packages: Dict[str, Optional[str]]
    torch_cuda_available: bool = False
    torch_cuda_device_count: int = 0
    cuda_device_name: Optional[str] = None
    cuda_vram_mb: Optional[int] = None
    nvidia_smi_summary: Optional[str] = None
    tesseract_available: bool = False
    tesseract_version: Optional[str] = None


class DatasetAuditSummary(BaseModel):
    """Aggregate Phase A statistics and readiness gates for an image directory."""

    model_config = ConfigDict(extra="forbid")

    dataset_root_abs: str
    exists: bool
    subdirs: List[str] = Field(default_factory=list)
    total_files: int = 0
    total_valid_images: int = 0
    corrupted_count: int = 0
    corrupted_files: List[Dict[str, str]] = Field(default_factory=list)
    non_image_files: List[str] = Field(default_factory=list)
    metadata_or_label_files: List[str] = Field(default_factory=list)
    total_size_bytes: int = 0
    total_size_mb: float = 0.0
    files_per_folder: Dict[str, int] = Field(default_factory=dict)
    extension_counts: Dict[str, int] = Field(default_factory=dict)
    image_format_counts: Dict[str, int] = Field(default_factory=dict)
    color_mode_counts: Dict[str, int] = Field(default_factory=dict)
    dimension_counts: Dict[str, int] = Field(default_factory=dict)
    orientation_counts: Dict[str, int] = Field(default_factory=dict)
    width_stats: Dict[str, float] = Field(default_factory=dict)
    height_stats: Dict[str, float] = Field(default_factory=dict)
    exif_images_count: int = 0
    exact_duplicate_groups: Dict[str, List[str]] = Field(default_factory=dict)
    near_duplicate_pairs: List[DuplicatePair] = Field(default_factory=list)
    has_ground_truth_labels: bool = False
    has_class_directory_structure: bool = False
    supervised_training_ready: bool = False
    blocking_issues: List[str] = Field(default_factory=list)


class VisionDatasetAuditReport(BaseModel):
    """Complete machine-readable Phase A audit report."""

    model_config = ConfigDict(extra="forbid")

    audit_timestamp_utc: str
    repo_root: str
    environment: MLEnvironmentInfo
    summary: DatasetAuditSummary
    records: List[ImageAuditRecord] = Field(default_factory=list)


def _compute_dhash_64(img: Image.Image, hash_size: int = 8) -> str:
    gray = ImageOps.exif_transpose(img).convert("L").resize(
        (hash_size + 1, hash_size),
        Image.Resampling.LANCZOS,
    )
    if hasattr(gray, "get_flattened_data"):
        pixels = list(gray.get_flattened_data())
    else:
        pixels = list(gray.getdata())
    bits: List[str] = []
    for row in range(hash_size):
        offset = row * (hash_size + 1)
        for col in range(hash_size):
            bits.append("1" if pixels[offset + col] > pixels[offset + col + 1] else "0")
    return f"{int(''.join(bits), 2):016x}"


def _hamming_distance(hex_a: str, hex_b: str) -> int:
    return (int(hex_a, 16) ^ int(hex_b, 16)).bit_count()


def _compute_image_quality(img: Image.Image) -> Tuple[float, float, float, float]:
    rgb = np.asarray(ImageOps.exif_transpose(img).convert("RGB"), dtype=np.float32)
    gray = 0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]
    mean_luma = float(np.mean(gray))
    glare_pct = float(np.mean(gray > 245.0) * 100.0)
    dark_pct = float(np.mean(gray < 20.0) * 100.0)
    if gray.shape[0] >= 3 and gray.shape[1] >= 3:
        lap = (
            gray[:-2, 1:-1]
            + gray[2:, 1:-1]
            + gray[1:-1, :-2]
            + gray[1:-1, 2:]
            - 4.0 * gray[1:-1, 1:-1]
        )
        sharp_var = float(np.var(lap))
    else:
        sharp_var = 0.0
    return round(mean_luma, 2), round(glare_pct, 2), round(dark_pct, 2), round(sharp_var, 2)


class VisionDatasetAuditor:
    """Performs non-destructive audit of vision datasets and local ML runtime."""

    def __init__(self, near_duplicate_hamming_threshold: int = 5) -> None:
        self.near_duplicate_hamming_threshold = near_duplicate_hamming_threshold

    @staticmethod
    def probe_environment() -> MLEnvironmentInfo:
        packages: Dict[str, Optional[str]] = {}
        for mod_name in (
            "torch",
            "torchvision",
            "timm",
            "ultralytics",
            "cv2",
            "PIL",
            "numpy",
            "scipy",
            "sklearn",
            "albumentations",
            "onnx",
            "onnxruntime",
            "pytesseract",
            "pydantic",
        ):
            try:
                mod = importlib.import_module(mod_name)
                packages[mod_name] = str(getattr(mod, "__version__", "installed"))
            except Exception:
                packages[mod_name] = None

        cuda_ok = False
        cuda_count = 0
        cuda_name: Optional[str] = None
        cuda_vram: Optional[int] = None
        if packages.get("torch") is not None:
            try:
                import torch

                cuda_ok = bool(torch.cuda.is_available())
                cuda_count = int(torch.cuda.device_count())
                if cuda_ok and cuda_count > 0:
                    props = torch.cuda.get_device_properties(0)
                    cuda_name = torch.cuda.get_device_name(0)
                    cuda_vram = int(props.total_memory // (1024 * 1024))
            except Exception:
                cuda_ok = False

        nvsmi_summary: Optional[str] = None
        nvsmi_bin = shutil.which("nvidia-smi")
        if nvsmi_bin:
            try:
                proc = subprocess.run(
                    [
                        nvsmi_bin,
                        "--query-gpu=name,driver_version,memory.total,memory.free",
                        "--format=csv,noheader",
                    ],
                    capture_output=True,
                    text=True,
                    timeout=5,
                )
                if proc.returncode == 0:
                    nvsmi_summary = proc.stdout.strip()
            except Exception:
                nvsmi_summary = None

        tess_ok = False
        tess_ver: Optional[str] = None
        try:
            from services.vision.extraction import TesseractOCREngine

            tess = TesseractOCREngine()
            tess_ok = tess.is_available
            if tess_ok:
                tess_ver = tess.get_version()
        except Exception:
            tess_ok = False

        return MLEnvironmentInfo(
            python_executable=sys.executable,
            python_version=sys.version.split()[0],
            packages=packages,
            torch_cuda_available=cuda_ok,
            torch_cuda_device_count=cuda_count,
            cuda_device_name=cuda_name,
            cuda_vram_mb=cuda_vram,
            nvidia_smi_summary=nvsmi_summary,
            tesseract_available=tess_ok,
            tesseract_version=tess_ver,
        )

    def audit_directory(self, dataset_dir: Path, repo_root: Optional[Path] = None) -> VisionDatasetAuditReport:
        resolved_dir = Path(dataset_dir).resolve()
        resolved_root = Path(repo_root).resolve() if repo_root else Path(__file__).resolve().parent.parent.parent
        env_info = self.probe_environment()

        if not resolved_dir.exists() or not resolved_dir.is_dir():
            summary = DatasetAuditSummary(
                dataset_root_abs=str(resolved_dir),
                exists=False,
                blocking_issues=[f"Dataset directory does not exist: {resolved_dir}"],
            )
            return VisionDatasetAuditReport(
                audit_timestamp_utc=datetime.now(timezone.utc).isoformat(),
                repo_root=str(resolved_root),
                environment=env_info,
                summary=summary,
                records=[],
            )

        subdirs: List[str] = []
        all_files: List[Path] = []
        for root, dirnames, filenames in os.walk(resolved_dir):
            dirnames.sort()
            for d in dirnames:
                rel_d = str((Path(root) / d).relative_to(resolved_dir)).replace("\\", "/")
                subdirs.append(rel_d)
            for fn in sorted(filenames):
                all_files.append(Path(root) / fn)

        dir_counts: Counter[str] = Counter()
        ext_counts: Counter[str] = Counter()
        format_counts: Counter[str] = Counter()
        mode_counts: Counter[str] = Counter()
        dim_counts: Counter[str] = Counter()
        orient_counts: Counter[str] = Counter()
        widths: List[int] = []
        heights: List[int] = []
        total_bytes = 0

        corrupted_files: List[Dict[str, str]] = []
        non_image_files: List[str] = []
        metadata_files: List[str] = []
        sha_map: Dict[str, List[str]] = {}
        records: List[ImageAuditRecord] = []
        exif_count = 0

        for fp in all_files:
            rel_path = str(fp.relative_to(resolved_dir)).replace("\\", "/")
            folder_key = str(fp.parent.relative_to(resolved_dir)).replace("\\", "/")
            dir_counts[folder_key] += 1
            fsize = fp.stat().st_size
            total_bytes += fsize
            ext = fp.suffix.lower()
            ext_counts[ext or "<none>"] += 1

            if ext not in IMAGE_EXTENSIONS:
                non_image_files.append(rel_path)
                if ext in METADATA_EXTENSIONS:
                    metadata_files.append(rel_path)
                continue

            raw_bytes = fp.read_bytes()
            sha = hashlib.sha256(raw_bytes).hexdigest()

            try:
                SafeImageValidator.validate_bytes(raw_bytes)
                with Image.open(fp) as im:
                    im.verify()
                with Image.open(fp) as im:
                    fmt = str(im.format or ext.lstrip(".").upper())
                    mode = str(im.mode)
                    trans = ImageOps.exif_transpose(im)
                    trans.load()
                    w, h = trans.size
                    dh = _compute_dhash_64(im)
                    mean_luma, glare_pct, dark_pct, sharp_var = _compute_image_quality(im)
                    exif_raw = im.getexif()
                    exif_keys: List[str] = []
                    if exif_raw and len(exif_raw) > 0:
                        exif_count += 1
                        exif_keys = sorted(str(ExifTags.TAGS.get(k, k)) for k in exif_raw.keys())
            except (ImageValidationError, Exception) as exc:
                corrupted_files.append({"file": rel_path, "error": f"{type(exc).__name__}: {exc}"})
                continue

            orient = "portrait" if h > w else ("landscape" if w > h else "square")
            format_counts[fmt] += 1
            mode_counts[mode] += 1
            dim_counts[f"{w}x{h}"] += 1
            orient_counts[orient] += 1
            widths.append(w)
            heights.append(h)
            sha_map.setdefault(sha, []).append(rel_path)

            records.append(
                ImageAuditRecord(
                    relative_path=rel_path,
                    folder=folder_key,
                    size_bytes=fsize,
                    image_format=fmt,
                    color_mode=mode,
                    width=w,
                    height=h,
                    aspect_ratio=round(w / float(h), 4),
                    orientation=orient,
                    sha256=sha,
                    dhash_64=dh,
                    has_exif=bool(exif_keys),
                    exif_keys=exif_keys,
                    mean_luma=mean_luma,
                    glare_pct=glare_pct,
                    dark_pct=dark_pct,
                    sharpness_laplacian_var=sharp_var,
                )
            )

        exact_dups = {sha: paths for sha, paths in sha_map.items() if len(paths) > 1}
        near_dups: List[DuplicatePair] = []
        for idx_a, sha_paths in exact_dups.items():
            for j in range(1, len(sha_paths)):
                near_dups.append(
                    DuplicatePair(kind="exact_sha256", file_a=sha_paths[0], file_b=sha_paths[j], hamming_distance=0)
                )
        for i in range(len(records)):
            for j in range(i + 1, len(records)):
                if records[i].sha256 == records[j].sha256:
                    continue
                dist = _hamming_distance(records[i].dhash_64, records[j].dhash_64)
                if dist <= self.near_duplicate_hamming_threshold:
                    near_dups.append(
                        DuplicatePair(
                            kind="perceptual_dhash",
                            file_a=records[i].relative_path,
                            file_b=records[j].relative_path,
                            hamming_distance=dist,
                        )
                    )

        has_labels = len(metadata_files) > 0
        has_class_dirs = len(subdirs) >= 2 and dir_counts.get(".", 0) == 0
        blocking_issues: List[str] = []
        if len(records) == 0:
            blocking_issues.append("No valid images found in dataset directory.")
        if corrupted_files:
            blocking_issues.append(f"Found {len(corrupted_files)} corrupted/unreadable image file(s).")
        if not has_labels and not has_class_dirs:
            blocking_issues.append(
                "Dataset is flat and unlabeled (0 subdirectories, 0 JSON/CSV/TXT/XML annotation files). "
                "Target task and ground-truth labels must be defined before supervised training."
            )
        if not env_info.torch_cuda_available:
            blocking_issues.append(
                "PyTorch CUDA is unavailable in active runtime (CPU-only PyTorch build or missing torchvision/ultralytics)."
            )
        if env_info.packages.get("torchvision") is None:
            blocking_issues.append("torchvision is not installed in active Python environment.")

        supervised_ready = bool(len(records) > 0 and (has_labels or has_class_dirs) and len(corrupted_files) == 0)

        summary = DatasetAuditSummary(
            dataset_root_abs=str(resolved_dir),
            exists=True,
            subdirs=subdirs,
            total_files=len(all_files),
            total_valid_images=len(records),
            corrupted_count=len(corrupted_files),
            corrupted_files=corrupted_files,
            non_image_files=non_image_files,
            metadata_or_label_files=metadata_files,
            total_size_bytes=total_bytes,
            total_size_mb=round(total_bytes / (1024 * 1024), 3),
            files_per_folder=dict(dir_counts),
            extension_counts=dict(ext_counts),
            image_format_counts=dict(format_counts),
            color_mode_counts=dict(mode_counts),
            dimension_counts=dict(dim_counts),
            orientation_counts=dict(orient_counts),
            width_stats={
                "min": float(min(widths)) if widths else 0.0,
                "max": float(max(widths)) if widths else 0.0,
                "mean": round(statistics.mean(widths), 2) if widths else 0.0,
            },
            height_stats={
                "min": float(min(heights)) if heights else 0.0,
                "max": float(max(heights)) if heights else 0.0,
                "mean": round(statistics.mean(heights), 2) if heights else 0.0,
            },
            exif_images_count=exif_count,
            exact_duplicate_groups=exact_dups,
            near_duplicate_pairs=near_dups,
            has_ground_truth_labels=has_labels,
            has_class_directory_structure=has_class_dirs,
            supervised_training_ready=supervised_ready,
            blocking_issues=blocking_issues,
        )

        return VisionDatasetAuditReport(
            audit_timestamp_utc=datetime.now(timezone.utc).isoformat(),
            repo_root=str(resolved_root),
            environment=env_info,
            summary=summary,
            records=records,
        )
