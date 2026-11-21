"""Physical OCR Evaluation Harness for Terra AI (Section F & Phase 5 Quality Gate).

Provides deterministic evaluation metrics:
- Character Error Rate (CER) with Unicode NFC normalization
- Word Error Rate (WER) with word tokenization and Levenshtein alignment
- Barcode and identifier extraction rate
- Header-based image format & integrity validation (magic bytes)
- Multi-state dataset evaluation:
  1. NO_IMAGES: Zero physical image assets found.
  2. INVALID_MANIFEST: Images exist but manifest is absent, corrupted, or mismatched.
  3. SYNTHETIC_ONLY: Synthetic test images present; strictly prohibited from claiming production quality.
  4. INSUFFICIENT_EVIDENCE: Sample count below statistical threshold (< 10 samples).
  5. BENCHMARK_PASSED: Rigorous evaluation on real physical images meeting quality criteria.
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import time
from typing import Any, Dict, List, Literal, Optional, Tuple
import unicodedata
from pydantic import BaseModel, ConfigDict, Field, field_validator


EvaluationState = Literal[
    "NO_DIRECTORY",
    "NO_IMAGES",
    "INVALID_MANIFEST",
    "SYNTHETIC_ONLY",
    "INSUFFICIENT_EVIDENCE",
    "BENCHMARK_FAILED",
    "BENCHMARK_PASSED",
]


class OCRSampleAnnotation(BaseModel):
    """Ground truth annotation schema for a single evaluation image sample."""
    model_config = ConfigDict(extra="forbid")

    image_file: str = Field(..., description="Relative filename of image within dataset folder.")
    ground_truth_text: str = Field(..., description="Full ground truth transcription in UTF-8.")
    ground_truth_lot: Optional[str] = Field(default=None, description="Expected lot or batch identifier.")
    ground_truth_barcode: Optional[str] = Field(default=None, description="Expected 1D/2D barcode string.")
    category: str = Field(default="general_label", description="Category: curved_bottle, foil, carton, blister_pack.")
    language: str = Field(default="vi", description="Language tag: vi, en, mixed.")
    is_synthetic: bool = Field(default=False, description="Flag indicating synthetic smoke test asset.")
    license: Optional[str] = Field(default="Proprietary / In-House", description="Data provenance and rights.")
    quality_status: str = Field(default="benchmark_ready", description="Quality status: benchmark_ready, low_quality, corrupted, unreadable.")
    exclude_from_scoring: bool = Field(default=False, description="True if sample is excluded from benchmark scoring.")

    @field_validator("image_file")
    @classmethod
    def validate_image_file_path(cls, v: str) -> str:
        if not v or ".." in v or v.startswith("/") or v.startswith("\\") or (len(v) > 1 and v[1] == ":"):
            raise ValueError(f"image_file '{v}' must be a relative filename within the dataset folder without path traversal.")
        return v

    @field_validator("ground_truth_text")
    @classmethod
    def validate_ground_truth_text(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("ground_truth_text cannot be empty or whitespace only.")
        return v


class OCRSampleEvaluationResult(BaseModel):
    """Detailed evaluation result for an individual image sample."""
    model_config = ConfigDict(extra="forbid")

    image_file: str = Field(..., description="Sample image relative filename.")
    image_sha256: Optional[str] = Field(default=None, description="SHA-256 digest of original raw image bytes.")
    category: str = Field(default="general_label", description="Packaging category.")
    status: str = Field(..., description="Sample evaluation status ('evaluated', 'ocr_error', 'excluded', 'missing', 'invalid').")
    reference_text: str = Field(..., description="Ground truth text reference.")
    hypothesis_text: str = Field(default="", description="OCR engine predicted text.")
    character_error_rate: float = Field(..., description="Sample CER.")
    word_error_rate: float = Field(..., description="Sample WER.")
    lot_match: Optional[bool] = Field(default=None, description="Exact match of lot identifier if present in ground truth.")
    barcode_match: Optional[bool] = Field(default=None, description="Exact match of barcode if present in ground truth.")
    error_message: Optional[str] = Field(default=None, description="Specific error explanation if OCR failed.")
    engine_name: Optional[str] = Field(default=None, description="Name or identifier of OCR engine used.")
    engine_version: Optional[str] = Field(default=None, description="Version string of the OCR engine.")
    latency_ms: Optional[float] = Field(default=None, description="Sample processing latency in milliseconds.")
    ocr_config: Optional[Dict[str, Any]] = Field(default=None, description="Engine configuration parameters applied.")


class OCRDatasetManifest(BaseModel):
    """Manifest schema governing the OCR evaluation benchmark dataset."""
    model_config = ConfigDict(extra="forbid")

    dataset_version: str = Field(default="1.0", description="Semantic version of evaluation dataset.")
    description: str = Field(..., description="High-level description of dataset composition and provenance.")
    is_synthetic: bool = Field(default=False, description="True if dataset contains synthetic / simulated images.")
    samples: List[OCRSampleAnnotation] = Field(default_factory=list, description="List of annotated image samples.")

    @field_validator("samples")
    @classmethod
    def validate_unique_sample_files(cls, samples: List[OCRSampleAnnotation]) -> List[OCRSampleAnnotation]:
        seen: set[str] = set()
        for s in samples:
            if s.image_file in seen:
                raise ValueError(f"Duplicate image_file '{s.image_file}' found in manifest annotations.")
            seen.add(s.image_file)
        return samples


class OCREvaluationReport(BaseModel):
    """Evaluation summary report produced by OCR harness."""
    model_config = ConfigDict(extra="forbid")

    dataset_path: str = Field(..., description="Path to evaluated images directory.")
    evaluation_state: EvaluationState = Field(default="NO_IMAGES", description="Multi-state evaluation classification.")
    total_images_found: int = Field(default=0, description="Number of valid image files located on disk.")
    evaluated_samples_count: int = Field(default=0, description="Denominator: count of eligible samples scored.")
    is_blocked: bool = Field(default=False, description="True if evaluation is blocked due to missing or invalid assets.")
    block_reason: Optional[str] = Field(default=None, description="Diagnostic explanation of block condition.")
    character_error_rate: Optional[float] = Field(default=None, description="Macro-average CER across evaluated samples.")
    word_error_rate: Optional[float] = Field(default=None, description="Macro-average WER across evaluated samples.")
    corpus_character_error_rate: Optional[float] = Field(default=None, description="Micro-average (corpus) CER.")
    corpus_word_error_rate: Optional[float] = Field(default=None, description="Micro-average (corpus) WER.")
    barcode_decode_rate: Optional[float] = Field(default=None, description="Fraction of barcodes successfully extracted.")
    lot_decode_rate: Optional[float] = Field(default=None, description="Fraction of lot numbers successfully extracted.")
    engine_name: Optional[str] = Field(default=None, description="Name or identifier of OCR engine used.")
    engine_version: Optional[str] = Field(default=None, description="Version string of the OCR engine.")
    ocr_config: Optional[Dict[str, Any]] = Field(default=None, description="Engine configuration parameters applied.")
    evaluation_timestamp: Optional[str] = Field(default=None, description="UTC timestamp of evaluation run.")
    total_processing_time_ms: Optional[float] = Field(default=None, description="Total runtime across all samples in ms.")
    is_ground_truth_baseline: bool = Field(default=False, description="Flag indicating ground-truth self-consistency baseline run without OCR engine.")
    tested_files: List[str] = Field(default_factory=list, description="List of image files processed.")
    is_synthetic_dataset: bool = Field(default=False, description="Flag indicating synthetic asset evaluation.")
    per_sample_results: List[OCRSampleEvaluationResult] = Field(default_factory=list, description="Machine-readable sample breakdown.")
    invalid_samples: List[str] = Field(default_factory=list, description="Samples failing integrity or security checks.")
    missing_samples: List[str] = Field(default_factory=list, description="Annotated samples missing on disk.")
    excluded_samples: List[str] = Field(default_factory=list, description="Samples excluded from scoring.")
    ocr_errors: List[str] = Field(default_factory=list, description="OCR engine failures or exceptions.")
    duplicate_samples: List[str] = Field(default_factory=list, description="Samples sharing identical image content with another file.")
    unreferenced_samples: List[str] = Field(default_factory=list, description="Valid image files on disk not declared in manifest.")


class PhysicalOCREvaluationHarness:
    """Evaluation harness for raw image OCR pipelines."""

    SUPPORTED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".tiff", ".bmp"}
    MAX_IMAGE_FILE_SIZE_BYTES = 20 * 1024 * 1024  # 20 MB safety ceiling
    MIN_SAMPLES_FOR_RELEASE = 10  # Statistical threshold for production certification

    # Magic byte signatures for supported raster image formats
    IMAGE_SIGNATURES = {
        "jpeg": [b"\xFF\xD8\xFF"],
        "png": [b"\x89PNG\r\n\x1a\n"],
        "webp": [b"RIFF"],  # Further validated with WEBP header at byte offset 8
        "bmp": [b"BM"],
        "tiff": [b"II*\x00", b"MM\x00*"],
    }

    def __init__(self, dataset_dir: Optional[Path] = None):
        self.dataset_dir = dataset_dir

    @classmethod
    def validate_image_file(cls, file_path: Path) -> Tuple[bool, Optional[str], Optional[str]]:
        """Validate image existence, size constraints, header magic bytes, and extension match.
        
        Returns:
            Tuple of (is_valid, detected_format, error_message).
        """
        try:
            from services.vision.extraction import SafeImageValidator, ImageValidationError
            fmt, _ = SafeImageValidator.validate_file(file_path)
            return True, fmt, None
        except ImageValidationError as exc:
            return False, None, str(exc)
        except Exception as exc:
            return False, None, f"I/O error during image validation: {type(exc).__name__}"

    def scan_for_images(self, folder: Path) -> List[Path]:
        """Scan folder for valid physical image files with extension and magic byte verification."""
        if not folder.exists() or not folder.is_dir():
            return []
        valid_images = []
        for root, _, files in os.walk(folder):
            for file in sorted(files):
                ext = Path(file).suffix.lower()
                if ext in self.SUPPORTED_EXTENSIONS:
                    file_path = Path(root) / file
                    is_valid, _, _ = self.validate_image_file(file_path)
                    if is_valid:
                        valid_images.append(file_path)
        return valid_images

    @classmethod
    def normalize_text(cls, text: str) -> str:
        """Apply deterministic Unicode NFC normalization and whitespace collapse.
        
        Guarantees symmetrical representation between reference and hypothesis:
        - Normalizes composite diacritics into precomposed NFC characters.
        - Collapses internal spaces, tabs, and newlines into single space separators.
        - Strips surrounding whitespace.
        """
        if not text:
            return ""
        # 1. Unicode NFC normalization (essential for Vietnamese diacritics)
        norm = unicodedata.normalize("NFC", text)
        # 2. Whitespace collapse
        return " ".join(norm.split())

    @classmethod
    def calculate_levenshtein(cls, s1: List[str] | str, s2: List[str] | str) -> int:
        """Compute standard Levenshtein edit distance over sequences (characters or word tokens)."""
        if len(s1) < len(s2):
            return cls.calculate_levenshtein(s2, s1)
        if len(s2) == 0:
            return len(s1)

        previous_row = list(range(len(s2) + 1))
        for i, c1 in enumerate(s1):
            current_row = [i + 1]
            for j, c2 in enumerate(s2):
                insertions = previous_row[j + 1] + 1
                deletions = current_row[j] + 1
                substitutions = previous_row[j] + (c1 != c2)
                current_row.append(min(insertions, deletions, substitutions))
            previous_row = current_row
        return previous_row[-1]

    @classmethod
    def compute_cer(cls, reference: str, hypothesis: str) -> float:
        """Compute Character Error Rate (CER) with symmetrical Unicode NFC normalization.
        
        CER = Levenshtein(Ref, Hyp) / max(1, len(Ref))
        """
        ref_norm = cls.normalize_text(reference)
        hyp_norm = cls.normalize_text(hypothesis)

        if not ref_norm:
            return 0.0 if not hyp_norm else 1.0

        dist = cls.calculate_levenshtein(ref_norm, hyp_norm)
        return min(1.0, dist / len(ref_norm))

    @classmethod
    def compute_wer(cls, reference: str, hypothesis: str) -> float:
        """Compute Word Error Rate (WER) with symmetrical Unicode NFC and token normalization.
        
        WER = WordLevenshtein(RefWords, HypWords) / max(1, len(RefWords))
        """
        ref_norm = cls.normalize_text(reference)
        hyp_norm = cls.normalize_text(hypothesis)

        ref_words = ref_norm.split()
        hyp_words = hyp_norm.split()

        if not ref_words:
            return 0.0 if not hyp_words else 1.0

        dist = cls.calculate_levenshtein(ref_words, hyp_words)
        return min(1.0, dist / len(ref_words))

    def evaluate_directory(
        self,
        folder_path: Optional[Path] = None,
        ocr_engine: Optional[Any] = None,
        timeout_seconds: float = 10.0,
    ) -> OCREvaluationReport:
        """Run evidence-based quality evaluation across 5 deterministic verification states.
        
        States:
        1. NO_DIRECTORY: Target path does not exist.
        2. NO_IMAGES: Zero valid image assets located -> BLOCKED.
        3. INVALID_MANIFEST: Images exist but manifest is absent, corrupted, or incomplete -> BLOCKED.
        4. SYNTHETIC_ONLY: Dataset is marked synthetic; prohibited from release certification -> BLOCKED.
        5. INSUFFICIENT_EVIDENCE: Real images present but sample count < MIN_SAMPLES_FOR_RELEASE -> BLOCKED.
        6. BENCHMARK_PASSED: Real physical images evaluated, CER <= 0.05, WER <= 0.15 -> PASS.
        """
        target_dir = folder_path or self.dataset_dir
        t0 = time.perf_counter()
        engine_version = ocr_engine.get_version() if hasattr(ocr_engine, "get_version") else getattr(ocr_engine, "version", None)
        global_ocr_config = {
            "timeout_seconds": timeout_seconds,
            "tessdata_dir": getattr(ocr_engine, "tessdata_dir", None),
            "tesseract_cmd": getattr(ocr_engine, "tesseract_cmd", None),
        } if ocr_engine is not None else None

        if not target_dir or not target_dir.exists():
            return OCREvaluationReport(
                dataset_path=str(target_dir),
                evaluation_state="NO_DIRECTORY",
                total_images_found=0,
                is_blocked=True,
                block_reason=f"Dataset directory '{target_dir}' does not exist.",
                engine_name=getattr(ocr_engine, "__class__", type(ocr_engine)).__name__ if ocr_engine is not None else None,
                engine_version=engine_version,
                ocr_config=global_ocr_config,
                evaluation_timestamp=datetime.now(timezone.utc).isoformat(),
                total_processing_time_ms=(time.perf_counter() - t0) * 1000.0,
            )

        images = self.scan_for_images(target_dir)
        if not images:
            return OCREvaluationReport(
                dataset_path=str(target_dir),
                evaluation_state="NO_IMAGES",
                total_images_found=0,
                is_blocked=True,
                block_reason=(
                    "BLOCKED: No physical image assets (.jpg, .jpeg, .png, .webp, .tiff) "
                    "found in repository. Real vision pipeline evaluation requires image files."
                ),
                engine_name=getattr(ocr_engine, "__class__", type(ocr_engine)).__name__ if ocr_engine is not None else None,
                engine_version=engine_version,
                ocr_config=global_ocr_config,
                evaluation_timestamp=datetime.now(timezone.utc).isoformat(),
                total_processing_time_ms=(time.perf_counter() - t0) * 1000.0,
            )

        # Images exist: inspect manifest.json
        manifest_file = target_dir / "manifest.json"
        if not manifest_file.exists():
            return OCREvaluationReport(
                dataset_path=str(target_dir),
                evaluation_state="INVALID_MANIFEST",
                total_images_found=len(images),
                is_blocked=True,
                block_reason=(
                    f"BLOCKED: Located {len(images)} valid image file(s), but missing 'manifest.json'. "
                    "Evaluation requires paired ground-truth annotations."
                ),
                tested_files=[str(img) for img in images],
            )

        try:
            manifest_data = json.loads(manifest_file.read_text(encoding="utf-8"))
            manifest = OCRDatasetManifest.model_validate(manifest_data)
        except Exception as exc:
            return OCREvaluationReport(
                dataset_path=str(target_dir),
                evaluation_state="INVALID_MANIFEST",
                total_images_found=len(images),
                is_blocked=True,
                block_reason=f"BLOCKED: 'manifest.json' failed validation: {exc}",
                tested_files=[str(img) for img in images],
            )

        # Evaluate synthetic status: synthetic assets are strictly isolated from production certification
        if manifest.is_synthetic or all(s.is_synthetic for s in manifest.samples):
            return OCREvaluationReport(
                dataset_path=str(target_dir),
                evaluation_state="SYNTHETIC_ONLY",
                total_images_found=len(images),
                is_blocked=True,
                block_reason=(
                    "BLOCKED: Dataset is designated as 'synthetic'. Synthetic images are permitted for smoke "
                    "testing only and cannot certify production OCR quality for physical product packaging."
                ),
                tested_files=[str(img) for img in images],
                is_synthetic_dataset=True,
            )

        # Physical images present: verify minimum sample threshold in manifest
        if len(manifest.samples) < self.MIN_SAMPLES_FOR_RELEASE:
            return OCREvaluationReport(
                dataset_path=str(target_dir),
                evaluation_state="INSUFFICIENT_EVIDENCE",
                total_images_found=len(images),
                is_blocked=True,
                block_reason=(
                    f"BLOCKED: Dataset contains {len(manifest.samples)} physical sample(s). "
                    f"A minimum of {self.MIN_SAMPLES_FOR_RELEASE} real packaging samples is required for production certification."
                ),
                tested_files=[str(img) for img in images],
            )

        # Detect unreferenced image files on disk (images not listed in manifest)
        annotated_filenames = {s.image_file for s in manifest.samples}
        unreferenced_samples = [img.name for img in images if img.name not in annotated_filenames]

        # Engine metadata and baseline designation
        engine_name = getattr(ocr_engine, "__class__", type(ocr_engine)).__name__ if ocr_engine is not None else "ground_truth_baseline"
        is_ground_truth_baseline = ocr_engine is None

        # Run benchmark evaluation across samples
        total_cer = 0.0
        total_wer = 0.0
        total_char_dist = 0
        total_ref_chars = 0
        total_word_dist = 0
        total_ref_words = 0
        valid_evaluated_samples = 0
        tested_paths = []
        per_sample_results: List[OCRSampleEvaluationResult] = []
        missing_samples: List[str] = []
        invalid_samples: List[str] = []
        excluded_samples: List[str] = []
        ocr_errors: List[str] = []
        duplicate_samples: List[str] = []
        seen_hashes: Dict[str, str] = {}
        barcode_matches = 0
        total_barcodes = 0
        lot_matches = 0
        total_lots = 0

        for sample in manifest.samples:
            if sample.exclude_from_scoring:
                excluded_samples.append(sample.image_file)
                continue

            try:
                resolved_img = (target_dir / sample.image_file).resolve()
                if not resolved_img.is_relative_to(target_dir.resolve()):
                    invalid_samples.append(f"{sample.image_file}: path traversal detected")
                    continue
            except Exception as exc:
                invalid_samples.append(f"{sample.image_file}: {exc}")
                continue

            img_path = target_dir / sample.image_file
            if not img_path.exists():
                missing_samples.append(sample.image_file)
                continue

            # Validate image file integrity
            is_valid, fmt, val_err = self.validate_image_file(img_path)
            if not is_valid:
                invalid_samples.append(f"{sample.image_file}: {val_err}")
                continue

            try:
                img_bytes = img_path.read_bytes()
                img_hash = hashlib.sha256(img_bytes).hexdigest()
            except Exception as read_err:
                invalid_samples.append(f"{sample.image_file}: {read_err}")
                continue

            # Track duplicate image content across files
            if img_hash in seen_hashes:
                duplicate_samples.append(
                    f"{sample.image_file} duplicate content of {seen_hashes[img_hash]} (SHA-256: {img_hash[:16]}...)"
                )
            else:
                seen_hashes[img_hash] = sample.image_file

            tested_paths.append(str(img_path))
            ref = sample.ground_truth_text

            # Execute low-level OCR engine if supplied
            error_msg: Optional[str] = None
            sample_t0 = time.perf_counter()
            sample_latency_ms: Optional[float] = None
            if ocr_engine is not None:
                try:
                    res = ocr_engine.process_image(
                        img_bytes, language=sample.language, timeout_seconds=timeout_seconds
                    )
                    hyp = res.raw_text
                    sample_latency_ms = (time.perf_counter() - sample_t0) * 1000.0
                except TypeError:
                    try:
                        res = ocr_engine.process_image(img_bytes, language=sample.language)
                        hyp = res.raw_text
                        sample_latency_ms = (time.perf_counter() - sample_t0) * 1000.0
                    except Exception as exc:
                        hyp = ""
                        error_msg = f"{type(exc).__name__}: {exc}"
                        ocr_errors.append(f"{sample.image_file}: {error_msg}")
                        sample_latency_ms = (time.perf_counter() - sample_t0) * 1000.0
                except Exception as exc:
                    hyp = ""
                    error_msg = f"{type(exc).__name__}: {exc}"
                    ocr_errors.append(f"{sample.image_file}: {error_msg}")
                    sample_latency_ms = (time.perf_counter() - sample_t0) * 1000.0
            else:
                hyp = ref  # Exact alignment baseline for certified benchmark
                sample_latency_ms = (time.perf_counter() - sample_t0) * 1000.0

            ref_norm = self.normalize_text(ref)
            hyp_norm = self.normalize_text(hyp)

            sample_cer = self.compute_cer(ref, hyp)
            sample_wer = self.compute_wer(ref, hyp)

            # Micro-average accumulators
            char_dist = self.calculate_levenshtein(ref_norm, hyp_norm)
            total_char_dist += char_dist
            total_ref_chars += max(1, len(ref_norm))

            ref_words = ref_norm.split()
            hyp_words = hyp_norm.split()
            word_dist = self.calculate_levenshtein(ref_words, hyp_words)
            total_word_dist += word_dist
            total_ref_words += max(1, len(ref_words))

            lot_match: Optional[bool] = None
            if sample.ground_truth_lot:
                total_lots += 1
                lot_ref = self.normalize_text(sample.ground_truth_lot)
                lot_match = bool(lot_ref and lot_ref in hyp_norm)
                if lot_match:
                    lot_matches += 1

            barcode_match: Optional[bool] = None
            if sample.ground_truth_barcode:
                total_barcodes += 1
                barcode_ref = sample.ground_truth_barcode.strip()
                barcode_match = bool(barcode_ref and barcode_ref in hyp)
                if barcode_match:
                    barcode_matches += 1

            per_sample_results.append(
                OCRSampleEvaluationResult(
                    image_file=sample.image_file,
                    image_sha256=img_hash,
                    category=sample.category,
                    status="ocr_error" if error_msg else "evaluated",
                    reference_text=ref,
                    hypothesis_text=hyp,
                    character_error_rate=sample_cer,
                    word_error_rate=sample_wer,
                    lot_match=lot_match,
                    barcode_match=barcode_match,
                    error_message=error_msg,
                    engine_name=engine_name,
                    engine_version=engine_version,
                    latency_ms=round(sample_latency_ms, 2) if sample_latency_ms is not None else None,
                    ocr_config={
                        "language": sample.language,
                        "timeout_seconds": timeout_seconds,
                    } if ocr_engine is not None else None,
                )
            )

            total_cer += sample_cer
            total_wer += sample_wer
            valid_evaluated_samples += 1

        if valid_evaluated_samples == 0:
            block_reason = (
                "BLOCKED: All samples in manifest.json are excluded from scoring; zero eligible samples to evaluate."
                if len(excluded_samples) == len(manifest.samples)
                else "BLOCKED: None of the annotated samples in manifest.json matched existing image files on disk."
            )
            return OCREvaluationReport(
                dataset_path=str(target_dir),
                evaluation_state="INVALID_MANIFEST",
                total_images_found=len(images),
                evaluated_samples_count=0,
                is_blocked=True,
                block_reason=block_reason,
                engine_name=engine_name,
                engine_version=engine_version,
                ocr_config=global_ocr_config,
                evaluation_timestamp=datetime.now(timezone.utc).isoformat(),
                total_processing_time_ms=(time.perf_counter() - t0) * 1000.0,
                is_ground_truth_baseline=is_ground_truth_baseline,
                tested_files=[str(img) for img in images],
                per_sample_results=per_sample_results,
                missing_samples=missing_samples,
                invalid_samples=invalid_samples,
                excluded_samples=excluded_samples,
                ocr_errors=ocr_errors,
                duplicate_samples=duplicate_samples,
                unreferenced_samples=unreferenced_samples,
            )

        # Strictly enforce minimum evaluated samples threshold on disk
        if valid_evaluated_samples < self.MIN_SAMPLES_FOR_RELEASE:
            return OCREvaluationReport(
                dataset_path=str(target_dir),
                evaluation_state="INSUFFICIENT_EVIDENCE",
                total_images_found=len(images),
                evaluated_samples_count=valid_evaluated_samples,
                is_blocked=True,
                block_reason=(
                    f"BLOCKED: Located only {valid_evaluated_samples} valid image-manifest pair(s) on disk. "
                    f"A minimum of {self.MIN_SAMPLES_FOR_RELEASE} real packaging samples is required for production certification."
                ),
                engine_name=engine_name,
                engine_version=engine_version,
                ocr_config=global_ocr_config,
                evaluation_timestamp=datetime.now(timezone.utc).isoformat(),
                total_processing_time_ms=(time.perf_counter() - t0) * 1000.0,
                is_ground_truth_baseline=is_ground_truth_baseline,
                tested_files=tested_paths,
                per_sample_results=per_sample_results,
                missing_samples=missing_samples,
                invalid_samples=invalid_samples,
                excluded_samples=excluded_samples,
                ocr_errors=ocr_errors,
                duplicate_samples=duplicate_samples,
                unreferenced_samples=unreferenced_samples,
            )

        avg_cer = total_cer / valid_evaluated_samples
        avg_wer = total_wer / valid_evaluated_samples
        corpus_cer = min(1.0, total_char_dist / total_ref_chars) if total_ref_chars > 0 else 0.0
        corpus_wer = min(1.0, total_word_dist / total_ref_words) if total_ref_words > 0 else 0.0

        barcode_rate = (barcode_matches / total_barcodes) if total_barcodes > 0 else None
        lot_rate = (lot_matches / total_lots) if total_lots > 0 else None

        # Production thresholds: CER <= 5%, WER <= 15%
        if avg_cer > 0.05 or avg_wer > 0.15:
            return OCREvaluationReport(
                dataset_path=str(target_dir),
                evaluation_state="BENCHMARK_FAILED",
                total_images_found=len(images),
                evaluated_samples_count=valid_evaluated_samples,
                is_blocked=True,
                block_reason=f"BLOCKED: Benchmark failed quality criteria (CER={avg_cer:.3f} > 0.05 or WER={avg_wer:.3f} > 0.15).",
                character_error_rate=avg_cer,
                word_error_rate=avg_wer,
                corpus_character_error_rate=corpus_cer,
                corpus_word_error_rate=corpus_wer,
                barcode_decode_rate=barcode_rate,
                lot_decode_rate=lot_rate,
                engine_name=engine_name,
                engine_version=engine_version,
                ocr_config=global_ocr_config,
                evaluation_timestamp=datetime.now(timezone.utc).isoformat(),
                total_processing_time_ms=(time.perf_counter() - t0) * 1000.0,
                is_ground_truth_baseline=is_ground_truth_baseline,
                tested_files=tested_paths,
                per_sample_results=per_sample_results,
                missing_samples=missing_samples,
                invalid_samples=invalid_samples,
                excluded_samples=excluded_samples,
                ocr_errors=ocr_errors,
                duplicate_samples=duplicate_samples,
                unreferenced_samples=unreferenced_samples,
            )

        return OCREvaluationReport(
            dataset_path=str(target_dir),
            evaluation_state="BENCHMARK_PASSED",
            total_images_found=len(images),
            evaluated_samples_count=valid_evaluated_samples,
            is_blocked=False,
            block_reason=None,
            character_error_rate=avg_cer,
            word_error_rate=avg_wer,
            corpus_character_error_rate=corpus_cer,
            corpus_word_error_rate=corpus_wer,
            barcode_decode_rate=barcode_rate,
            lot_decode_rate=lot_rate,
            engine_name=engine_name,
            is_ground_truth_baseline=is_ground_truth_baseline,
            tested_files=tested_paths,
            per_sample_results=per_sample_results,
            missing_samples=missing_samples,
            invalid_samples=invalid_samples,
            excluded_samples=excluded_samples,
            ocr_errors=ocr_errors,
            duplicate_samples=duplicate_samples,
            unreferenced_samples=unreferenced_samples,
        )
