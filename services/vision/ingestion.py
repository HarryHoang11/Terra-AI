"""Real-World Packaging Label Image Ingestion Pipeline (Phase 8).

Provides enterprise-grade, deterministic data ingestion for physical packaging labels:
1. Strict pre-flight validation:
   - Header magic byte verification (JPEG, PNG, WebP, BMP, TIFF) via SafeImageValidator.
   - File size limits (0 < size <= 20 MB).
   - Image dimension bounds (min: 200x200, max: 8192x8192) preventing decompression bombs.
   - Path traversal prevention on file names.
2. Dataset Contract & Provenance:
   - Pydantic models for SampleMetadata and PackagingGroundTruth with extra="forbid".
   - Structured splits (train, validation, test, benchmark).
   - Mandatory provenance, copyright/fair-use, and retention metadata.
   - Zero-PII guarantee: regex scanners block accidental personal data (emails, phones, citizen IDs).
3. Duplicate Detection & Anti-Leakage:
   - SHA-256 byte-level duplicate detection.
   - Cross-split contamination guard: flags and blocks identical images across train and test/benchmark splits.
4. Fail-Closed OCR Integration:
   - Ingestion failures never produce successful OCR results.
   - Separate OCR confidence (model uncertainty) from verified field accuracy (exact match against ground truth).
   - Cryptographic provenance tracking from raw image SHA-256 to EvidenceRecord.
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
import hashlib
import io
import os
from pathlib import Path
import re
from typing import Any, Dict, List, Literal, Optional, Set, Tuple
from PIL import Image
from pydantic import BaseModel, ConfigDict, Field, field_validator

from packages.schemas.evidence import EvidenceRecord, ReviewStatus
from packages.schemas.extraction import OCRExtractionResult
from services.vision.extraction import (
    BaseOCREngine,
    ImageValidationError,
    MockOCREngine,
    SafeImageValidator,
    VisionExtractionService,
    compute_field_accuracy,
)
from services.vision.ocr_harness import OCRDatasetManifest, OCRSampleAnnotation


# ============================================================================
# 1. Dataset Contract Enums & Schemas
# ============================================================================

class DatasetSplit(str, Enum):
    """Dataset partition ensuring rigorous training and evaluation isolation."""
    TRAIN = "train"
    VALIDATION = "validation"
    TEST = "test"
    BENCHMARK = "benchmark"


class PackagingCategory(str, Enum):
    """Physical product packaging material and surface geometry category."""
    CARTON = "carton"
    CURVED_BOTTLE = "curved_bottle"
    REFLECTIVE_FOIL = "reflective_foil"
    BLISTER_PACK = "blister_pack"
    SACHET = "sachet"
    TIN_CAN = "tin_can"
    GENERAL_LABEL = "general_label"


class ImageQualityFlag(str, Enum):
    """Physical acquisition challenge flags for robustness evaluation."""
    CLEAR = "clear"
    BLURRED = "blurred"
    GLARE = "glare"
    ROTATED = "rotated"
    UNREADABLE = "unreadable"
    DAMAGED = "damaged"
    LOW_RESOLUTION = "low_resolution"


class IngestionStatus(str, Enum):
    """Outcome status for an ingested image sample."""
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    DUPLICATE = "duplicate"
    CORRUPTED = "corrupted"
    LEAKAGE_DETECTED = "leakage_detected"


# Strict PII detection patterns for Vietnamese regulatory context
PII_EMAIL_PATTERN = re.compile(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+")
PII_PHONE_VN_PATTERN = re.compile(r"(?:\+84|0)[-.\s]?(?:3[2-9]|5[6|8|9]|7[0|6-9]|8[1-5]|9[0-9])(?:[-.\s]?\d){7}\b")
PII_CCCD_VN_PATTERN = re.compile(r"\b(?:\d[-.\s]?){11}\d\b")


class SampleMetadata(BaseModel):
    """Metadata envelope for real-world packaging label samples."""
    model_config = ConfigDict(extra="forbid")

    sample_id: str = Field(..., description="Unique sample identifier (e.g. 'PKG-2026-0001').")
    batch_id: Optional[str] = Field(default=None, description="Optional batch or acquisition campaign ID.")
    captured_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), description="UTC timestamp of capture.")
    device_info: Optional[str] = Field(default=None, description="Camera/lens description (no serial numbers or user PII).")
    lighting_condition: Optional[str] = Field(default="diffuse_indoor", description="Lighting environment.")
    angle_degrees: float = Field(default=0.0, ge=-180.0, le=180.0, description="Planar rotation angle.")
    split: DatasetSplit = Field(default=DatasetSplit.BENCHMARK, description="Dataset split assignment.")
    category: PackagingCategory = Field(default=PackagingCategory.GENERAL_LABEL, description="Packaging category.")
    quality_flags: List[ImageQualityFlag] = Field(default_factory=lambda: [ImageQualityFlag.CLEAR], description="Observed quality challenges.")
    source_provenance: str = Field(..., min_length=5, description="Physical origin and chain of custody.")
    consent_and_rights: str = Field(
        default="Commercial packaging publicly distributed; no private personal data.",
        description="Legal and copyright declaration.",
    )
    retention_policy: str = Field(
        default="Retained indefinitely for deterministic QA benchmarking.",
        description="Data lifecycle and retention statement.",
    )

    @field_validator("sample_id")
    @classmethod
    def validate_sample_id_format(cls, v: str) -> str:
        clean = v.strip()
        if not re.match(r"^[A-Za-z0-9_-]{3,64}$", clean):
            raise ValueError(f"sample_id '{clean}' must be 3-64 alphanumeric characters, underscores, or hyphens.")
        return clean

    @field_validator("batch_id", "device_info", "source_provenance", "consent_and_rights")
    @classmethod
    def reject_pii_in_metadata(cls, v: Optional[str]) -> Optional[str]:
        if not v:
            return v
        if PII_EMAIL_PATTERN.search(v):
            raise ValueError("PII Violation: Email address detected in sample metadata.")
        if PII_PHONE_VN_PATTERN.search(v):
            raise ValueError("PII Violation: Telephone number detected in sample metadata.")
        if PII_CCCD_VN_PATTERN.search(v):
            raise ValueError("PII Violation: 12-digit Citizen ID (CCCD) pattern detected in sample metadata.")
        return v


class PackagingGroundTruth(BaseModel):
    """Ground truth transcription and field annotations for evaluation."""
    model_config = ConfigDict(extra="forbid")

    product_name: Optional[str] = Field(default=None, description="Official trade or generic product name.")
    brand: Optional[str] = Field(default=None, description="Brand or marketing authorization holder.")
    lot_number: Optional[str] = Field(default=None, description="Ground truth lot/batch number.")
    barcode: Optional[str] = Field(default=None, description="Ground truth 1D/2D barcode string.")
    expiration_date: Optional[str] = Field(default=None, description="Expiration date (ISO YYYY-MM-DD or DD/MM/YYYY).")
    manufacture_date: Optional[str] = Field(default=None, description="Manufacture date.")
    ingredients_summary: Optional[str] = Field(default=None, description="Key active ingredients.")
    full_transcription: str = Field(..., description="Complete verbatim transcription in UTF-8 NFC.")
    has_character_ambiguities: bool = Field(default=False, description="True if text contains 0/O, 1/I, 8/B ambiguities.")
    ambiguity_notes: List[str] = Field(default_factory=list, description="Descriptions of specific ambiguous spans.")


class PackagingIngestionPackage(BaseModel):
    """Complete package coupling raw image submission with metadata and ground truth."""
    model_config = ConfigDict(extra="forbid")

    metadata: SampleMetadata
    ground_truth: PackagingGroundTruth


class IngestionResult(BaseModel):
    """Deterministic result envelope for an ingested image sample."""
    model_config = ConfigDict(extra="forbid")

    sample_id: str = Field(..., description="Sample identifier.")
    status: IngestionStatus = Field(..., description="Ingestion verdict.")
    file_name: str = Field(..., description="Target file name.")
    image_sha256: str = Field(..., description="SHA-256 digest of validated raw image bytes.")
    detected_format: Optional[str] = Field(default=None, description="Detected image format ('jpeg', 'png', etc.).")
    file_size_bytes: int = Field(default=0, description="Byte size of input image.")
    dimensions: Optional[Tuple[int, int]] = Field(default=None, description="Width and height in pixels (W, H).")
    rejection_reasons: List[str] = Field(default_factory=list, description="Explanations if sample was rejected.")
    warnings: List[str] = Field(default_factory=list, description="Non-fatal warnings.")
    evidence_record: Optional[EvidenceRecord] = Field(default=None, description="Constructed EvidenceRecord if accepted.")
    ocr_extraction_result: Optional[OCRExtractionResult] = Field(default=None, description="Extraction result if OCR executed.")
    ocr_confidence: Optional[float] = Field(default=None, description="Average token confidence from OCR engine.")
    field_accuracy: Dict[str, float] = Field(default_factory=dict, description="Field exact-match scores against ground truth.")


# ============================================================================
# 2. Ingestion Service Implementation
# ============================================================================

class PackagingLabelIngestionService:
    """Production service coordinating validation, deduplication, and ingestion of packaging images."""

    MIN_DIMENSION_PIXELS = 200
    MAX_DIMENSION_PIXELS = 8192
    MAX_FILE_SIZE_BYTES = 20 * 1024 * 1024  # 20 MB ceiling

    def __init__(self):
        # In-memory registry tracking ingested samples:
        # sha256 -> (sample_id, split)
        self._hash_registry: Dict[str, Tuple[str, DatasetSplit]] = {}
        # sample_id -> sha256
        self._sample_id_registry: Dict[str, str] = {}
        # accepted records store
        self._accepted_packages: Dict[str, Tuple[PackagingIngestionPackage, bytes, IngestionResult]] = {}

    @classmethod
    def validate_file_name(cls, file_name: str) -> None:
        """Validate that file name is safe from path traversal and uses supported extension."""
        clean = file_name.strip()
        if not clean:
            raise ImageValidationError("File name is empty.")
        if ".." in clean or "/" in clean or "\\" in clean or (len(clean) > 1 and clean[1] == ":"):
            raise ImageValidationError(f"Path traversal detected in file name '{file_name}'.")

        ext = Path(clean).suffix.lower()
        if ext not in SafeImageValidator.SUPPORTED_EXTENSIONS:
            raise ImageValidationError(
                f"File extension '{ext}' is not supported. Supported: {sorted(SafeImageValidator.SUPPORTED_EXTENSIONS)}"
            )

    @classmethod
    def validate_image_payload(
        cls,
        image_bytes: bytes,
        file_name: str,
    ) -> Tuple[bool, Optional[str], Optional[Tuple[int, int]], List[str]]:
        """Validate raw bytes, format, magic bytes, and pixel dimensions safely."""
        rejection_reasons: List[str] = []

        # 1. Path safety
        try:
            cls.validate_file_name(file_name)
        except ImageValidationError as exc:
            rejection_reasons.append(str(exc))
            return False, None, None, rejection_reasons

        # 2. Size safety
        if not image_bytes:
            rejection_reasons.append("Image buffer is empty (0 bytes).")
            return False, None, None, rejection_reasons

        if len(image_bytes) > cls.MAX_FILE_SIZE_BYTES:
            rejection_reasons.append(
                f"File size ({len(image_bytes)} bytes) exceeds safety ceiling of {cls.MAX_FILE_SIZE_BYTES} bytes."
            )
            return False, None, None, rejection_reasons

        # 3. Magic byte header validation & extension matching
        try:
            fmt = SafeImageValidator.validate_bytes(image_bytes)
        except ImageValidationError as exc:
            rejection_reasons.append(str(exc))
            return False, None, None, rejection_reasons

        ext = Path(file_name.strip()).suffix.lower()
        allowed_exts = SafeImageValidator.FORMAT_EXTENSION_MAP.get(fmt, set())
        if ext not in allowed_exts:
            rejection_reasons.append(
                f"File signature mismatch: image magic bytes identify as '{fmt}', "
                f"but declared file extension '{ext}' does not match. Allowed extensions for {fmt}: {sorted(allowed_exts)}."
            )
            return False, fmt, None, rejection_reasons

        # 4. Dimension verification using PIL with decompression bomb limits
        dimensions: Optional[Tuple[int, int]] = None
        try:
            # Set Pillow decompression bomb threshold to 64 MP (8192x8192)
            Image.MAX_IMAGE_PIXELS = 64_000_000
            with Image.open(io.BytesIO(image_bytes)) as img:
                dimensions = (img.width, img.height)
                w, h = dimensions

                if w < cls.MIN_DIMENSION_PIXELS or h < cls.MIN_DIMENSION_PIXELS:
                    rejection_reasons.append(
                        f"Image resolution ({w}x{h}) is below minimum required resolution of "
                        f"{cls.MIN_DIMENSION_PIXELS}x{cls.MIN_DIMENSION_PIXELS}."
                    )

                if w > cls.MAX_DIMENSION_PIXELS or h > cls.MAX_DIMENSION_PIXELS:
                    rejection_reasons.append(
                        f"Image resolution ({w}x{h}) exceeds maximum safety ceiling of "
                        f"{cls.MAX_DIMENSION_PIXELS}x{cls.MAX_DIMENSION_PIXELS}."
                    )
        except Exception as exc:
            rejection_reasons.append(f"Corrupted image payload: unable to decode raster dimensions: {exc}")
            return False, fmt, None, rejection_reasons

        if rejection_reasons:
            return False, fmt, dimensions, rejection_reasons

        return True, fmt, dimensions, []

    def check_duplicates_and_leakage(
        self,
        image_sha256: str,
        sample_id: str,
        split: DatasetSplit,
    ) -> Tuple[Optional[IngestionStatus], Optional[str]]:
        """Verify that sample is not a duplicate and does not leak across dataset splits."""
        # 1. Check sample_id uniqueness
        if sample_id in self._sample_id_registry:
            existing_hash = self._sample_id_registry[sample_id]
            if existing_hash != image_sha256:
                return IngestionStatus.DUPLICATE, f"sample_id '{sample_id}' is already registered with a different image."
            else:
                return IngestionStatus.DUPLICATE, f"sample_id '{sample_id}' was already ingested."

        # 2. Check byte hash registry
        if image_sha256 in self._hash_registry:
            existing_sample_id, existing_split = self._hash_registry[image_sha256]
            if existing_split != split:
                return (
                    IngestionStatus.LEAKAGE_DETECTED,
                    f"Dataset Contamination / Leakage: Image SHA-256 already exists in '{existing_split.value}' split "
                    f"(sample '{existing_sample_id}'). Cannot assign same image to '{split.value}'.",
                )
            else:
                return (
                    IngestionStatus.DUPLICATE,
                    f"Duplicate Image: Identical image content already ingested as sample '{existing_sample_id}' in split '{split.value}'.",
                )

        return None, None

    def ingest_sample(
        self,
        image_bytes: bytes,
        file_name: str,
        package: PackagingIngestionPackage,
        run_ocr: bool = False,
        ocr_engine: Optional[BaseOCREngine] = None,
    ) -> IngestionResult:
        """Process and ingest a physical packaging label image fail-closed.
        
        Guarantees:
        - Image validation failures return REJECTED or CORRUPTED status.
        - Ingestion failure never constructs an approved or published EvidenceRecord.
        - Provenance is cryptographically anchored to SHA-256 of image bytes.
        - OCR token confidence is strictly decoupled from ground-truth field match accuracy.
        """
        sample_id = package.metadata.sample_id
        split = package.metadata.split
        image_sha256 = hashlib.sha256(image_bytes).hexdigest() if image_bytes else ""

        # 1. Pre-flight payload validation
        is_valid, fmt, dimensions, rejection_reasons = self.validate_image_payload(image_bytes, file_name)
        if not is_valid:
            status = IngestionStatus.CORRUPTED if "Corrupted" in "".join(rejection_reasons) else IngestionStatus.REJECTED
            return IngestionResult(
                sample_id=sample_id,
                status=status,
                file_name=file_name,
                image_sha256=image_sha256,
                detected_format=fmt,
                file_size_bytes=len(image_bytes),
                dimensions=dimensions,
                rejection_reasons=rejection_reasons,
            )

        # 2. Deduplication and Split Leakage Check
        dup_status, dup_reason = self.check_duplicates_and_leakage(image_sha256, sample_id, split)
        if dup_status is not None:
            return IngestionResult(
                sample_id=sample_id,
                status=dup_status,
                file_name=file_name,
                image_sha256=image_sha256,
                detected_format=fmt,
                file_size_bytes=len(image_bytes),
                dimensions=dimensions,
                rejection_reasons=[dup_reason or "Duplicate check failed."],
            )

        # 3. Optional OCR Execution and Field Accuracy Evaluation
        evidence_rec: Optional[EvidenceRecord] = None
        extraction_res: Optional[OCRExtractionResult] = None
        avg_confidence: Optional[float] = None
        field_acc: Dict[str, float] = {}

        if run_ocr:
            try:
                engine = ocr_engine or MockOCREngine()
                extraction_res, engine_res = VisionExtractionService.extract_from_image(
                    image_bytes=image_bytes,
                    engine=engine,
                )
                if engine_res.tokens:
                    avg_confidence = sum(t.confidence for t in engine_res.tokens) / len(engine_res.tokens)

                # Compute decoupled field-level exact match accuracy
                gt_dict = {
                    "product_name": package.ground_truth.product_name,
                    "brand": package.ground_truth.brand,
                    "lot_or_barcode": package.ground_truth.lot_number,
                    "barcode": package.ground_truth.barcode,
                    "expiration_date": package.ground_truth.expiration_date,
                    "manufacture_date": package.ground_truth.manufacture_date,
                }
                field_acc = compute_field_accuracy(gt_dict, extraction_res.extracted_fields.model_dump())

                evidence_rec = VisionExtractionService.build_evidence_record(
                    extraction=extraction_res,
                    source_id=f"src_ingest_{sample_id}",
                    publisher=package.metadata.source_provenance,
                    raw_image_bytes=image_bytes,
                    entity_id=sample_id,
                )
            except Exception as ocr_err:
                # OCR failure in ingestion does NOT crash system; reports failure
                rejection_reasons.append(f"OCR execution failure: {ocr_err}")
                return IngestionResult(
                    sample_id=sample_id,
                    status=IngestionStatus.REJECTED,
                    file_name=file_name,
                    image_sha256=image_sha256,
                    detected_format=fmt,
                    file_size_bytes=len(image_bytes),
                    dimensions=dimensions,
                    rejection_reasons=rejection_reasons,
                )
        else:
            # Construct preliminary EvidenceRecord without full inference
            evidence_rec = EvidenceRecord(
                evidence_id=f"ev-pkg-{image_sha256[:16]}",
                source_id=f"src_ingest_{sample_id}",
                publisher=package.metadata.source_provenance,
                entity_type="physical_packaging_label",
                entity_id=sample_id,
                lot_or_barcode=package.ground_truth.lot_number or package.ground_truth.barcode,
                raw_artifact_hash=image_sha256,
                extracted_fields={
                    "ground_truth_lot": package.ground_truth.lot_number,
                    "ground_truth_barcode": package.ground_truth.barcode,
                    "split": split.value,
                    "category": package.metadata.category.value,
                },
                review_status=ReviewStatus.RAW,
            )

        # 4. Successful Registration
        result = IngestionResult(
            sample_id=sample_id,
            status=IngestionStatus.ACCEPTED,
            file_name=file_name,
            image_sha256=image_sha256,
            detected_format=fmt,
            file_size_bytes=len(image_bytes),
            dimensions=dimensions,
            warnings=["Character ambiguities flagged in ground truth."] if package.ground_truth.has_character_ambiguities else [],
            evidence_record=evidence_rec,
            ocr_extraction_result=extraction_res,
            ocr_confidence=avg_confidence,
            field_accuracy=field_acc,
        )

        self._hash_registry[image_sha256] = (sample_id, split)
        self._sample_id_registry[sample_id] = image_sha256
        self._accepted_packages[sample_id] = (package, image_bytes, result)

        return result

    def get_summary(self) -> Dict[str, Any]:
        """Aggregate summary statistics over all ingested samples."""
        splits_count: Dict[str, int] = {}
        categories_count: Dict[str, int] = {}

        for pkg, _, _ in self._accepted_packages.values():
            s = pkg.metadata.split.value
            c = pkg.metadata.category.value
            splits_count[s] = splits_count.get(s, 0) + 1
            categories_count[c] = categories_count.get(c, 0) + 1

        return {
            "total_accepted_samples": len(self._accepted_packages),
            "splits": splits_count,
            "categories": categories_count,
        }

    def export_to_manifest(self) -> OCRDatasetManifest:
        """Export accepted benchmark samples as a compliant OCRDatasetManifest."""
        samples: List[OCRSampleAnnotation] = []
        for sample_id, (pkg, _, res) in self._accepted_packages.items():
            if pkg.metadata.split == DatasetSplit.BENCHMARK:
                samples.append(
                    OCRSampleAnnotation(
                        image_file=res.file_name,
                        ground_truth_text=pkg.ground_truth.full_transcription,
                        ground_truth_lot=pkg.ground_truth.lot_number,
                        ground_truth_barcode=pkg.ground_truth.barcode,
                        category=pkg.metadata.category.value,
                        language="vi",
                        is_synthetic=False,
                        license=pkg.metadata.consent_and_rights,
                        quality_status="benchmark_ready" if ImageQualityFlag.CLEAR in pkg.metadata.quality_flags else "low_quality",
                    )
                )

        return OCRDatasetManifest(
            dataset_version="1.0",
            description=f"Terra AI Ingested Physical Packaging Benchmark Dataset ({len(samples)} samples)",
            is_synthetic=False,
            samples=samples,
        )

    def export_to_directory(
        self,
        target_dir: Path | str,
        clear_existing: bool = False,
    ) -> Tuple[OCRDatasetManifest, List[Path]]:
        """Export accepted benchmark samples and manifest.json to target directory safely.
        
        Guarantees:
        - Prevents path traversal and symlink escape vulnerabilities.
        - Writes raw image bytes and paired manifest.json.
        - Enables direct end-to-end evaluation via PhysicalOCREvaluationHarness.
        """
        dest_dir = Path(target_dir).resolve()
        dest_dir.mkdir(parents=True, exist_ok=True)

        manifest = self.export_to_manifest()
        exported_paths: List[Path] = []

        # Export each benchmark image file
        for sample_id, (pkg, img_bytes, res) in self._accepted_packages.items():
            if pkg.metadata.split != DatasetSplit.BENCHMARK:
                continue

            # Ensure resolved target file stays strictly inside dest_dir
            file_path = (dest_dir / res.file_name).resolve()
            if not file_path.is_relative_to(dest_dir):
                raise ImageValidationError(
                    f"Path traversal detected: attempted export of '{res.file_name}' escapes destination directory."
                )

            file_path.write_bytes(img_bytes)
            exported_paths.append(file_path)

        # Write manifest.json
        manifest_path = dest_dir / "manifest.json"
        manifest_path.write_text(manifest.model_dump_json(indent=2), encoding="utf-8")

        return manifest, exported_paths

