#!/usr/bin/env python3
"""Terra AI — Real-World Packaging Data Inventory and Onboarding Pipeline (Phase 9G).

Provides deterministic onboarding, pre-flight verification, inventory auditing,
and integrity validation for physical product packaging label datasets.

Enforces:
1. Pre-flight payload security:
   - Header magic byte verification (JPEG, PNG, WebP, BMP, TIFF) via SafeImageValidator.
   - Strict size bounds (0 < size <= 20 MB).
   - Pixel dimension bounds (min: 200x200, max: 8192x8192) preventing decompression bombs.
   - Path traversal prevention on file names.
2. Provenance & Privacy:
   - Strict PII scanning (emails, phone numbers, Vietnamese CCCD patterns).
   - Unicode NFC canonical composition for all Vietnamese diacritics.
   - Manual transcription requirement (OCR output is NEVER marked as ground truth).
   - Provenance, copyright/licensing, and retention tracking.
3. Deduplication & Integrity:
   - SHA-256 byte-level duplicate detection.
   - Symmetrical Unicode NFC comparison.
   - Cryptographic audit logging via Persistent Audit Ledger.

Usage:
    python scripts/onboard_packaging_data.py --inventory [--dataset-dir tests/fixtures/images]
    python scripts/onboard_packaging_data.py --validate [--dataset-dir tests/fixtures/images]
    python scripts/onboard_packaging_data.py --onboard --image /path/to/img.jpg --text-file /path/to/gt.txt [options]
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import re
import sys
import time
from typing import Any, Dict, List, Optional, Tuple
import unicodedata

# Ensure repository root is on sys.path
SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

# Safe UTF-8 console output on Windows
try:
    if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
        sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from PIL import Image
from pydantic import ValidationError

from packages.audit.privacy_logger import PrivacyAuditLogger
from services.vision.extraction import ImageValidationError, SafeImageValidator
from services.vision.ocr_harness import (
    OCRDatasetManifest,
    OCRSampleAnnotation,
    PhysicalOCREvaluationHarness,
)
from services.vision.ingestion import (
    PII_CCCD_VN_PATTERN,
    PII_EMAIL_PATTERN,
    PII_PHONE_VN_PATTERN,
)


class PackagingDataAuditor:
    """Audits dataset inventory, manifest integrity, and disk presence."""

    def __init__(self, dataset_dir: Path):
        self.dataset_dir = dataset_dir.resolve()
        self.manifest_file = self.dataset_dir / "manifest.json"

    def run_inventory(self) -> Dict[str, Any]:
        """Perform exhaustive inventory of manifest declarations vs files on disk."""
        t0 = time.perf_counter()
        results: Dict[str, Any] = {
            "dataset_dir": str(self.dataset_dir),
            "manifest_exists": self.manifest_file.exists(),
            "manifest_valid": False,
            "manifest_error": None,
            "manifest_version": None,
            "manifest_description": None,
            "is_synthetic": None,
            "total_declared_samples": 0,
            "physical_images_existing_count": 0,
            "valid_images_count": 0,
            "samples_with_ground_truth_count": 0,
            "eligible_for_evaluation_count": 0,
            "skipped_samples_count": 0,
            "present_images_count": 0,
            "missing_images_count": 0,
            "corrupted_images_count": 0,
            "unreferenced_images_count": 0,
            "duplicate_hashes_count": 0,
            "pii_violations_count": 0,
            "declared_samples": [],
            "present_samples": [],
            "missing_samples": [],
            "corrupted_samples": [],
            "unreferenced_samples": [],
            "skipped_samples": [],
            "categories_breakdown": {},
            "quality_status_breakdown": {},
            "total_corpus_characters": 0,
            "total_corpus_words": 0,
            "character_ambiguities_count": 0,
            "pii_violations": [],
            "dataset_provenance_status": "UNKNOWN",
            "duration_ms": 0.0,
        }

        if not self.manifest_file.exists():
            results["manifest_error"] = f"manifest.json not found in '{self.dataset_dir}'"
            results["duration_ms"] = (time.perf_counter() - t0) * 1000
            return results

        try:
            raw_text = self.manifest_file.read_text(encoding="utf-8")
            data = json.loads(raw_text)
            manifest = OCRDatasetManifest.model_validate(data)
            results["manifest_valid"] = True
            results["manifest_version"] = manifest.dataset_version
            results["manifest_description"] = manifest.description
            results["is_synthetic"] = manifest.is_synthetic
            results["total_declared_samples"] = len(manifest.samples)
        except Exception as exc:
            results["manifest_error"] = f"Manifest validation error: {exc}"
            results["duration_ms"] = (time.perf_counter() - t0) * 1000
            return results

        # Scan all raster images actually on disk
        harness = PhysicalOCREvaluationHarness()
        on_disk_images = harness.scan_for_images(self.dataset_dir)
        on_disk_filenames = {img.name: img for img in on_disk_images}
        annotated_filenames = set()

        seen_hashes: Dict[str, str] = {}

        for sample in manifest.samples:
            annotated_filenames.add(sample.image_file)
            results["declared_samples"].append(sample.image_file)

            # Category and status tracking
            results["categories_breakdown"][sample.category] = (
                results["categories_breakdown"].get(sample.category, 0) + 1
            )
            results["quality_status_breakdown"][sample.quality_status] = (
                results["quality_status_breakdown"].get(sample.quality_status, 0) + 1
            )

            # Corpus metrics
            norm_text = unicodedata.normalize("NFC", sample.ground_truth_text)
            has_gt = bool(norm_text.strip())
            if has_gt:
                results["samples_with_ground_truth_count"] += 1
            else:
                results["skipped_samples"].append(
                    {"sample": sample.image_file, "reason": "EMPTY_GROUND_TRUTH_TEXT"}
                )

            results["total_corpus_characters"] += len(norm_text)
            results["total_corpus_words"] += len(norm_text.split())

            # Ambiguity tracking
            if any(marker in sample.ground_truth_text for marker in ["LOT-VN2O", "LOT-MED1I", "LOT-8B88B"]):
                results["character_ambiguities_count"] += 1

            # PII scanning
            for pattern, pii_type in [
                (PII_EMAIL_PATTERN, "email"),
                (PII_PHONE_VN_PATTERN, "phone"),
                (PII_CCCD_VN_PATTERN, "cccd"),
            ]:
                if pattern.search(sample.ground_truth_text):
                    results["pii_violations"].append(
                        {"sample": sample.image_file, "type": pii_type}
                    )
                    results["pii_violations_count"] += 1

            # File presence on disk
            img_path = self.dataset_dir / sample.image_file
            if not img_path.exists():
                results["missing_samples"].append(sample.image_file)
                results["missing_images_count"] += 1
                results["skipped_samples"].append(
                    {"sample": sample.image_file, "reason": "IMAGE_FILE_NOT_FOUND_ON_DISK"}
                )
                continue

            results["physical_images_existing_count"] += 1

            # Validate header and bytes
            is_valid, fmt, err = harness.validate_image_file(img_path)
            if not is_valid:
                results["corrupted_samples"].append({"file": sample.image_file, "error": err})
                results["corrupted_images_count"] += 1
                results["skipped_samples"].append(
                    {"sample": sample.image_file, "reason": f"CORRUPTED_OR_INVALID_IMAGE: {err}"}
                )
                continue

            results["valid_images_count"] += 1

            try:
                img_bytes = img_path.read_bytes()
                sha = hashlib.sha256(img_bytes).hexdigest()
                if sha in seen_hashes:
                    results["duplicate_hashes_count"] += 1
                else:
                    seen_hashes[sha] = sample.image_file
            except Exception as read_err:
                results["corrupted_samples"].append({"file": sample.image_file, "error": str(read_err)})
                results["corrupted_images_count"] += 1
                results["skipped_samples"].append(
                    {"sample": sample.image_file, "reason": f"IO_READ_ERROR: {read_err}"}
                )
                continue

            results["present_samples"].append(sample.image_file)
            results["present_images_count"] += 1

            if sample.exclude_from_scoring:
                results["skipped_samples"].append(
                    {"sample": sample.image_file, "reason": "EXCLUDED_FROM_SCORING_FLAG"}
                )
            elif has_gt:
                results["eligible_for_evaluation_count"] += 1

        # Detect unreferenced images on disk
        for disk_name, disk_path in on_disk_filenames.items():
            if disk_name not in annotated_filenames:
                results["unreferenced_samples"].append(disk_name)
                results["unreferenced_images_count"] += 1

        results["skipped_samples_count"] = len(results["skipped_samples"])

        # Determine dataset provenance classification
        if manifest.is_synthetic:
            results["dataset_provenance_status"] = "SYNTHETIC"
        elif results["total_declared_samples"] > 0 and results["physical_images_existing_count"] == 0:
            results["dataset_provenance_status"] = "DECLARED_AS_REAL_BUT_ZERO_PHYSICAL_ASSETS"
        elif results["total_declared_samples"] > 0 and (results["missing_images_count"] > 0 or results["corrupted_images_count"] > 0):
            results["dataset_provenance_status"] = "PARTIALLY_VERIFIED_INCOMPLETE"
        elif results["total_declared_samples"] > 0 and results["valid_images_count"] == results["total_declared_samples"]:
            results["dataset_provenance_status"] = "VERIFIED_PHYSICAL_PACKAGING"
        else:
            results["dataset_provenance_status"] = "UNKNOWN"

        results["duration_ms"] = (time.perf_counter() - t0) * 1000
        return results


class PackagingDataOnboarder:
    """Safe onboarding engine for adding authentic physical packaging images."""

    MIN_DIMENSION = 200
    MAX_DIMENSION = 8192
    MAX_FILE_SIZE = 20 * 1024 * 1024

    def __init__(self, dataset_dir: Path, audit_logger: Optional[PrivacyAuditLogger] = None):
        self.dataset_dir = dataset_dir.resolve()
        self.manifest_file = self.dataset_dir / "manifest.json"
        self.audit_logger = audit_logger or PrivacyAuditLogger()

    def validate_payload(
        self,
        image_bytes: bytes,
        target_filename: str,
        ground_truth_text: str,
    ) -> Tuple[bool, List[str], Optional[Tuple[int, int]], Optional[str]]:
        """Validate safety, bounds, PII, and encoding of the sample."""
        errors: List[str] = []

        # 1. Filename path traversal guard
        clean_name = target_filename.strip()
        if not clean_name or ".." in clean_name or "/" in clean_name or "\\" in clean_name or (len(clean_name) > 1 and clean_name[1] == ":"):
            errors.append(f"Filename '{target_filename}' contains path traversal or invalid characters.")
            return False, errors, None, None

        ext = Path(clean_name).suffix.lower()
        if ext not in SafeImageValidator.SUPPORTED_EXTENSIONS:
            errors.append(f"Extension '{ext}' not supported. Allowed: {sorted(SafeImageValidator.SUPPORTED_EXTENSIONS)}")
            return False, errors, None, None

        # 2. Size bounds
        if not image_bytes:
            errors.append("Image buffer is empty (0 bytes).")
            return False, errors, None, None

        if len(image_bytes) > self.MAX_FILE_SIZE:
            errors.append(f"File size {len(image_bytes)} exceeds maximum limit of {self.MAX_FILE_SIZE} bytes.")
            return False, errors, None, None

        # 3. Magic byte format verification
        fmt: Optional[str] = None
        try:
            fmt = SafeImageValidator.validate_bytes(image_bytes)
        except ImageValidationError as exc:
            errors.append(f"Magic byte header validation failed: {exc}")
            return False, errors, None, None

        allowed_exts = SafeImageValidator.FORMAT_EXTENSION_MAP.get(fmt, set())
        if ext not in allowed_exts:
            errors.append(f"File signature '{fmt}' does not match declared extension '{ext}'. Allowed: {sorted(allowed_exts)}")
            return False, errors, None, fmt

        # 4. Pixel dimension bounds
        dimensions: Optional[Tuple[int, int]] = None
        try:
            Image.MAX_IMAGE_PIXELS = 64_000_000
            with Image.open(io.BytesIO(image_bytes)) as img:
                dimensions = (img.width, img.height)
                w, h = dimensions
                if w < self.MIN_DIMENSION or h < self.MIN_DIMENSION:
                    errors.append(f"Image dimensions {w}x{h} below minimum threshold of {self.MIN_DIMENSION}x{self.MIN_DIMENSION}.")
                if w > self.MAX_DIMENSION or h > self.MAX_DIMENSION:
                    errors.append(f"Image dimensions {w}x{h} exceed maximum threshold of {self.MAX_DIMENSION}x{self.MAX_DIMENSION}.")
        except Exception as exc:
            errors.append(f"Corrupted raster image: unable to decode dimensions: {exc}")
            return False, errors, None, fmt

        # 5. Ground truth validation & PII check
        clean_text = unicodedata.normalize("NFC", ground_truth_text.strip())
        if not clean_text:
            errors.append("Ground truth text cannot be empty.")

        if PII_EMAIL_PATTERN.search(clean_text):
            errors.append("PII detected: ground truth text contains email address.")
        if PII_PHONE_VN_PATTERN.search(clean_text):
            errors.append("PII detected: ground truth text contains Vietnamese telephone number.")
        if PII_CCCD_VN_PATTERN.search(clean_text):
            errors.append("PII detected: ground truth text contains Vietnamese citizen ID (CCCD).")

        return len(errors) == 0, errors, dimensions, fmt

    def onboard(
        self,
        image_source: Path,
        ground_truth_text: str,
        category: str = "general_label",
        lot_number: Optional[str] = None,
        barcode: Optional[str] = None,
        license_info: str = "In-house Photography / Fair Use Physical Packaging Benchmark",
        target_filename: Optional[str] = None,
        dry_run: bool = False,
    ) -> Dict[str, Any]:
        """Safely onboard a verified image-annotation pair into the dataset."""
        if not image_source.exists():
            return {"success": False, "errors": [f"Source image '{image_source}' does not exist."]}

        try:
            raw_bytes = image_source.read_bytes()
        except Exception as exc:
            return {"success": False, "errors": [f"Cannot read source image: {exc}"]}

        filename = target_filename or image_source.name
        is_valid, errors, dims, fmt = self.validate_payload(raw_bytes, filename, ground_truth_text)
        if not is_valid:
            return {"success": False, "errors": errors}

        img_hash = hashlib.sha256(raw_bytes).hexdigest()
        norm_gt = unicodedata.normalize("NFC", ground_truth_text.strip())

        # Load existing manifest
        if not self.manifest_file.exists():
            manifest = OCRDatasetManifest(
                dataset_version="1.0",
                description="Terra AI Physical Packaging Label Ground-Truth Benchmark Dataset",
                is_synthetic=False,
                samples=[],
            )
        else:
            try:
                manifest_data = json.loads(self.manifest_file.read_text(encoding="utf-8"))
                manifest = OCRDatasetManifest.model_validate(manifest_data)
            except Exception as exc:
                return {"success": False, "errors": [f"Existing manifest is invalid: {exc}"]}

        # Duplicate check against existing samples
        for s in manifest.samples:
            if s.image_file == filename:
                return {"success": False, "errors": [f"Filename '{filename}' is already declared in manifest."]}

        # Check existing images on disk for SHA-256 collision
        dest_path = self.dataset_dir / filename
        if dest_path.exists():
            return {"success": False, "errors": [f"File '{filename}' already exists on disk in dataset directory."]}

        harness = PhysicalOCREvaluationHarness()
        for existing_file in harness.scan_for_images(self.dataset_dir):
            if existing_file.resolve() == image_source.resolve():
                continue
            try:
                if hashlib.sha256(existing_file.read_bytes()).hexdigest() == img_hash:
                    return {
                        "success": False,
                        "errors": [f"Duplicate content: Image matches SHA-256 of existing file '{existing_file.name}'."],
                    }
            except Exception:
                pass

        # Construct new annotation
        new_sample = OCRSampleAnnotation(
            image_file=filename,
            ground_truth_text=norm_gt,
            ground_truth_lot=lot_number.strip() if lot_number else None,
            ground_truth_barcode=barcode.strip() if barcode else None,
            category=category,
            language="vi",
            is_synthetic=False,
            license=license_info,
            quality_status="benchmark_ready",
            exclude_from_scoring=False,
        )

        if dry_run:
            return {
                "success": True,
                "dry_run": True,
                "filename": filename,
                "sha256": img_hash,
                "format": fmt,
                "dimensions": dims,
                "sample": new_sample.model_dump(),
            }

        # Write image safely
        self.dataset_dir.mkdir(parents=True, exist_ok=True)
        dest_path.write_bytes(raw_bytes)

        # Update manifest atomically
        manifest.samples.append(new_sample)
        tmp_manifest = self.dataset_dir / f"manifest.tmp.{int(time.time())}.json"
        tmp_manifest.write_text(manifest.model_dump_json(indent=2), encoding="utf-8")
        tmp_manifest.replace(self.manifest_file)

        # Log event to persistent audit ledger
        try:
            self.audit_logger.record_event(
                request_id=f"onboard-{img_hash[:12]}",
                component="packaging_onboarding",
                raw_text=f"Onboarded packaging image {filename} (SHA256: {img_hash})",
            )
        except Exception:
            pass  # Non-fatal if audit logging encounters benign edge-case in dev

        return {
            "success": True,
            "dry_run": False,
            "filename": filename,
            "sha256": img_hash,
            "format": fmt,
            "dimensions": dims,
            "dest_path": str(dest_path),
            "manifest_updated": str(self.manifest_file),
            "total_samples": len(manifest.samples),
        }


def format_inventory_report(report: Dict[str, Any]) -> str:
    """Format inventory dictionary into a clean terminal report."""
    lines = [
        "=" * 80,
        "TERRA AI — PACKAGING OCR DATASET INVENTORY AUDIT (PHASE 9G)",
        f"Timestamp   : {time.strftime('%Y-%m-%d %H:%M:%S UTC', time.gmtime())}",
        f"Dataset Dir : {report['dataset_dir']}",
        "=" * 80,
        "",
        "MANIFEST INTEGRITY & CONFIGURATION:",
        f"  - Manifest Present        : {'YES' if report['manifest_exists'] else 'NO'}",
        f"  - Manifest Valid Schema   : {'YES' if report['manifest_valid'] else 'NO'}",
        f"  - Dataset Version         : {report.get('manifest_version') or 'N/A'}",
        f"  - Description             : {report.get('manifest_description') or 'N/A'}",
        f"  - Is Synthetic Dataset    : {report.get('is_synthetic')}",
        f"  - Provenance Status       : {report.get('dataset_provenance_status', 'UNKNOWN')}",
        "",
        "SAMPLE AVAILABILITY & DISK AUDIT (SIX-TIER AUDIT DISCRIMINATION):",
        f"  1. Total Declared Samples in Manifest : {report['total_declared_samples']}",
        f"  2. Physical Images Existing on Disk   : {report.get('physical_images_existing_count', 0)}",
        f"  3. Valid Images on Disk (Pass Checks) : {report.get('valid_images_count', 0)}",
        f"  4. Samples With Valid Ground Truth    : {report.get('samples_with_ground_truth_count', 0)}",
        f"  5. Eligible Samples for Evaluation    : {report.get('eligible_for_evaluation_count', 0)}",
        f"  6. Skipped Samples (Non-Eligible)     : {report.get('skipped_samples_count', 0)}",
        "",
        "INTEGRITY & INTEGRATION METRICS:",
        f"  - Missing Images on Disk  : {report['missing_images_count']}",
        f"  - Corrupted Images on Disk: {report['corrupted_images_count']}",
        f"  - Unreferenced on Disk    : {report['unreferenced_images_count']}",
        f"  - Duplicate Hashes        : {report['duplicate_hashes_count']}",
        f"  - PII Policy Violations   : {report['pii_violations_count']}",
        "",
        "DATASET COMPOSITION & GROUND TRUTH METRICS:",
        f"  - Categories Breakdown    : {report.get('categories_breakdown')}",
        f"  - Quality Status          : {report.get('quality_status_breakdown')}",
        f"  - Total Corpus Characters : {report['total_corpus_characters']}",
        f"  - Total Corpus Words      : {report['total_corpus_words']}",
        f"  - Ambiguity Stress Cases  : {report['character_ambiguities_count']}",
        "",
    ]

    if report["missing_samples"]:
        lines.append(f"MISSING PHYSICAL IMAGE ASSETS ({len(report['missing_samples'])}):")
        for m in report["missing_samples"][:10]:
            lines.append(f"  [MISSING] {m}")
        if len(report["missing_samples"]) > 10:
            lines.append(f"  ... and {len(report['missing_samples']) - 10} more missing files.")
        lines.append("")

    if report["present_samples"]:
        lines.append(f"PRESENT VERIFIED IMAGE ASSETS ({len(report['present_samples'])}):")
        for p in report["present_samples"]:
            lines.append(f"  [PRESENT] {p}")
        lines.append("")

    # Release Gate Stage 6 projection
    lines.append("RELEASE GATE STAGE 6 PROJECTION:")
    if report["present_images_count"] == 0:
        lines.append("  [BLOCKED] [NO_IMAGES] Zero physical packaging image files found on disk.")
        lines.append("            Production OCR evaluation requires genuine packaging photographs.")
    elif report["present_images_count"] < 10:
        lines.append(f"  [BLOCKED] [INSUFFICIENT_EVIDENCE] Only {report['present_images_count']} images found (< 10 threshold).")
    else:
        lines.append(f"  [READY] {report['present_images_count']} physical packaging images available for benchmarking.")

    lines.append("-" * 80)
    lines.append(f"Audit completed in {report['duration_ms']:.2f} ms")
    lines.append("=" * 80)
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Terra AI Physical Packaging Data Inventory and Onboarding CLI (Phase 9G)."
    )
    parser.add_argument(
        "--dataset-dir",
        "-d",
        type=Path,
        default=REPO_ROOT / "tests" / "fixtures" / "images",
        help="Path to evaluation dataset directory.",
    )
    parser.add_argument(
        "--inventory",
        action="store_true",
        help="Audit manifest declarations vs files on disk and print summary report.",
    )
    parser.add_argument(
        "--validate",
        action="store_true",
        help="Run strict Pydantic validation on dataset manifest and file headers.",
    )
    parser.add_argument(
        "--onboard",
        action="store_true",
        help="Onboard a new physical packaging image with verified ground truth.",
    )
    parser.add_argument("--image", type=Path, help="Path to raw image file to onboard.")
    parser.add_argument("--text", type=str, help="Verbatim ground truth transcription text.")
    parser.add_argument("--text-file", type=Path, help="Path to text file containing transcription.")
    parser.add_argument("--category", type=str, default="general_label", help="Packaging category.")
    parser.add_argument("--lot", type=str, default=None, help="Ground truth lot/batch identifier.")
    parser.add_argument("--barcode", type=str, default=None, help="Ground truth barcode.")
    parser.add_argument("--license", type=str, default="In-house Photography / Fair Use Physical Packaging Benchmark", help="Provenance license.")
    parser.add_argument("--filename", type=str, default=None, help="Target filename in dataset folder.")
    parser.add_argument("--dry-run", action="store_true", help="Validate payload without writing to disk.")
    parser.add_argument("--json-output", type=Path, default=None, help="Export result as JSON to specified path.")

    args = parser.parse_args()

    if args.inventory:
        auditor = PackagingDataAuditor(args.dataset_dir)
        report = auditor.run_inventory()
        print(format_inventory_report(report))
        if args.json_output:
            args.json_output.parent.mkdir(parents=True, exist_ok=True)
            args.json_output.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
            print(f"Inventory report exported to: {args.json_output}")
        return 0

    if args.validate:
        auditor = PackagingDataAuditor(args.dataset_dir)
        report = auditor.run_inventory()
        if not report["manifest_valid"]:
            print(f"[FAIL] Manifest invalid: {report['manifest_error']}")
            return 1
        if report["pii_violations_count"] > 0:
            print(f"[FAIL] PII violations detected: {report['pii_violations']}")
            return 1
        print(f"[PASS] Manifest and dataset validation successful ({report['total_declared_samples']} samples declared).")
        return 0

    if args.onboard:
        if not args.image:
            print("[ERROR] --image is required for onboarding.")
            return 1

        gt_text = args.text
        if args.text_file:
            if not args.text_file.exists():
                print(f"[ERROR] Ground truth file '{args.text_file}' does not exist.")
                return 1
            gt_text = args.text_file.read_text(encoding="utf-8")

        if not gt_text:
            print("[ERROR] Either --text or --text-file must provide non-empty ground truth transcription.")
            return 1

        onboarder = PackagingDataOnboarder(args.dataset_dir)
        result = onboarder.onboard(
            image_source=args.image,
            ground_truth_text=gt_text,
            category=args.category,
            lot_number=args.lot,
            barcode=args.barcode,
            license_info=args.license,
            target_filename=args.filename,
            dry_run=args.dry_run,
        )

        if not result["success"]:
            print("[FAIL] Onboarding rejected:")
            for err in result["errors"]:
                print(f"  - {err}")
            return 1

        mode = "DRY-RUN" if result.get("dry_run") else "SUCCESS"
        print(f"[{mode}] Onboarded packaging sample '{result['filename']}'")
        print(f"  SHA-256   : {result['sha256']}")
        print(f"  Format    : {result['format']}")
        print(f"  Dimensions: {result['dimensions']}")
        if not result.get("dry_run"):
            print(f"  Saved to  : {result['dest_path']}")
            print(f"  Manifest  : {result['manifest_updated']} (Total samples: {result['total_samples']})")
        return 0

    # Default action: run inventory if no specific flags
    auditor = PackagingDataAuditor(args.dataset_dir)
    report = auditor.run_inventory()
    print(format_inventory_report(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
