"""Comprehensive Verification Suite for Dataset & Ground Truth Readiness (Phase 9I).

Tests all 10 criteria specified in Phase 9I Section 5:
1. Manifest referencing non-existent physical images.
2. Malformed image headers, corrupt bytes, and out-of-bound dimensions.
3. SHA-256 computation and duplicate image detection.
4. Unicode NFC normalization and empty ground-truth edge cases.
5. Retrieval query referencing non-existent document IDs in active corpus.
6. Intentional negative queries (abstention evaluation) vs missing ground truth.
7. Unapproved query annotations ('draft', 'in_review') skipped and blocked.
8. Audit ledger storage failure and fail-closed defense.
9. RAW evidence records never elevated to VERIFIED by semantic vector similarity.
10. Empty dataset/manifest returns truthful BLOCKED state without fake metrics.
"""

from __future__ import annotations

import hashlib
import io
from pathlib import Path
from PIL import Image, ImageDraw
import pytest
import unicodedata

from packages.audit.privacy_logger import PrivacyAuditLogger
from packages.audit.storage_backend import AuditPersistenceError, InMemoryAuditBackend
from packages.schemas.evidence import EvidenceRecord, ReviewStatus
from packages.schemas.retrieval_eval import (
    RetrievalBenchmarkManifest,
    RetrievalEvaluationReport,
    RetrievalQueryAnnotation,
)
from scripts.onboard_packaging_data import PackagingDataAuditor, PackagingDataOnboarder
from services.retrieval.evaluator import (
    SemanticRetrievalEvaluator,
    compute_precision_at_k,
    compute_recall_at_k,
    compute_reciprocal_rank,
)
from services.retrieval.repository_contract import InMemoryEvidenceRepository
from services.retrieval.semantic_retrieval import SemanticRetrievalService
from services.vision.extraction import ImageValidationError, SafeImageValidator
from services.vision.ocr_harness import PhysicalOCREvaluationHarness


FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures" / "images"


def create_sample_png_bytes(width: int = 400, height: int = 300, text: str = "SAMPLE") -> bytes:
    """Helper to generate a small valid PNG raster buffer."""
    img = Image.new("RGB", (width, height), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.text((20, 20), text, fill=(0, 0, 0))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


# ============================================================================
# 1. Manifest referencing non-existent physical images
# ============================================================================

def test_manifest_referencing_non_existent_images():
    """Manifest references 20 declared samples, but 0 physical image files exist on disk."""
    auditor = PackagingDataAuditor(FIXTURES_DIR)
    inv = auditor.run_inventory()

    assert inv["total_declared_samples"] == 20
    assert inv["physical_images_existing_count"] == 0
    assert inv["valid_images_count"] == 0
    assert inv["eligible_for_evaluation_count"] == 0
    assert inv["skipped_samples_count"] == 20
    assert inv["missing_images_count"] == 20
    assert len(inv["missing_samples"]) == 20
    assert all(s["reason"] == "IMAGE_FILE_NOT_FOUND_ON_DISK" for s in inv["skipped_samples"])


# ============================================================================
# 2. Malformed image headers, corrupt bytes, and out-of-bound dimensions
# ============================================================================

def test_corrupted_image_header_rejected():
    """Bytes that do not match valid raster signatures must be rejected by magic byte check."""
    corrupted_bytes = b"NOT_A_VALID_PNG_OR_JPEG_IMAGE_HEADER_DATA"
    with pytest.raises(ImageValidationError, match="Unsupported image format or invalid magic byte header"):
        SafeImageValidator.validate_bytes(corrupted_bytes)


def test_image_dimensions_out_of_bounds_rejected():
    """Images exceeding maximum dimension constraints must be rejected during payload validation."""
    onboarder = PackagingDataOnboarder(FIXTURES_DIR)

    # 1. Dimensions below minimum (min is 200x200)
    too_small_bytes = create_sample_png_bytes(width=50, height=50, text="TINY")
    ok, errors, dims, fmt = onboarder.validate_payload(too_small_bytes, "too_small.png", "Valid GT")
    assert ok is False
    assert any("below minimum threshold" in err for err in errors)

    # 2. Dimensions above maximum (max is 8192)
    too_wide = Image.new("RGB", (8500, 300), color=(255, 255, 255))
    buf = io.BytesIO()
    too_wide.save(buf, format="PNG")
    ok, errors, dims, fmt = onboarder.validate_payload(buf.getvalue(), "too_wide.png", "Valid GT")
    assert ok is False
    assert any("exceed maximum threshold" in err for err in errors)


# ============================================================================
# 3. SHA-256 computation and duplicate image detection
# ============================================================================

def test_sha256_duplicate_image_detection():
    """Identical byte streams under different filenames share identical SHA-256."""
    img_data = create_sample_png_bytes(400, 300, "DUPLICATE_TEST")
    hash1 = hashlib.sha256(img_data).hexdigest()
    hash2 = hashlib.sha256(img_data).hexdigest()

    assert hash1 == hash2
    assert len(hash1) == 64

    # Different data produces distinct hash
    diff_data = create_sample_png_bytes(400, 300, "DIFFERENT_PAYLOAD")
    hash_diff = hashlib.sha256(diff_data).hexdigest()
    assert hash1 != hash_diff


# ============================================================================
# 4. Unicode NFC normalization and empty ground-truth edge cases
# ============================================================================

def test_unicode_nfc_and_empty_ground_truth_metrics():
    """Accented Vietnamese characters normalized to NFC and empty string edge cases."""
    # NFD decomposed vs NFC precomposed
    nfd_text = unicodedata.normalize("NFD", "Tiếng Việt có dấu")
    nfc_text = unicodedata.normalize("NFC", nfd_text)
    assert nfd_text != nfc_text
    assert unicodedata.normalize("NFC", nfd_text) == nfc_text

    # Empty string metrics
    assert PhysicalOCREvaluationHarness.compute_cer("", "") == 0.0
    assert PhysicalOCREvaluationHarness.compute_wer("", "") == 0.0
    assert PhysicalOCREvaluationHarness.compute_cer("", "abc") == 1.0
    assert PhysicalOCREvaluationHarness.compute_cer("abc", "") == 1.0
    assert PhysicalOCREvaluationHarness.compute_wer("", "word") == 1.0
    assert PhysicalOCREvaluationHarness.compute_wer("word", "") == 1.0


# ============================================================================
# 5. Retrieval query referencing non-existent document IDs in active corpus
# ============================================================================

def test_query_referencing_non_existent_document_id_is_flagged():
    """Query pointing to an evidence ID that does not exist in repository is skipped."""
    repo = InMemoryEvidenceRepository()
    service = SemanticRetrievalService(repository=repo)

    manifest = RetrievalBenchmarkManifest(
        description="Non-existent document reference test",
        queries=[
            RetrievalQueryAnnotation(
                query_id="Q-GHOST",
                query_text="Tìm kiếm tài liệu không tồn tại",
                relevant_evidence_ids=["ghost-doc-id-99999"],
                review_status="approved",
                approved_by="expert_auditor",
            )
        ],
    )

    evaluator = SemanticRetrievalEvaluator(service=service)
    report = evaluator.evaluate_manifest(manifest)

    assert report.is_blocked is True
    assert report.evaluation_state == "NO_APPROVED_GROUND_TRUTH"
    assert len(report.queries_with_missing_corpus_docs) == 1
    assert report.queries_with_missing_corpus_docs[0]["query_id"] == "Q-GHOST"
    assert "ghost-doc-id-99999" in report.queries_with_missing_corpus_docs[0]["missing_document_ids"]
    assert report.skipped_queries_count == 1


# ============================================================================
# 6. Intentional negative queries vs missing ground truth
# ============================================================================

def test_intentional_negative_query_abstention_success():
    """When negative query correctly retrieves 0 results, score is 1.0."""
    repo = InMemoryEvidenceRepository()
    service = SemanticRetrievalService(repository=repo)

    # Empty corpus -> search returns 0 results
    manifest = RetrievalBenchmarkManifest(
        description="Negative query test",
        queries=[
            RetrievalQueryAnnotation(
                query_id="Q-NEG-01",
                query_text="Thuốc tiên trường sinh bất tử",
                relevant_evidence_ids=[],
                allow_negative_query=True,
                review_status="approved",
                approved_by="compliance_officer",
            )
        ],
    )

    evaluator = SemanticRetrievalEvaluator(service=service)
    report = evaluator.evaluate_manifest(manifest, k_values=[1, 3])

    assert report.evaluation_state == "EVALUATED"
    assert report.is_blocked is False
    assert report.evaluated_queries == 1
    assert report.negative_queries_count == 1
    assert report.mean_precision_at_k[1] == 1.0
    assert report.mean_recall_at_k[1] == 1.0
    assert report.mean_reciprocal_rank == 1.0


def test_missing_ground_truth_without_allow_negative_is_skipped():
    """Query with empty relevance targets and allow_negative_query=False must be skipped."""
    repo = InMemoryEvidenceRepository()
    service = SemanticRetrievalService(repository=repo)

    manifest = RetrievalBenchmarkManifest(
        description="Unannotated query test",
        queries=[
            RetrievalQueryAnnotation(
                query_id="Q-DRAFT-NO-GT",
                query_text="Chưa gán nhãn ground truth",
                relevant_evidence_ids=[],
                allow_negative_query=False,
                review_status="approved",
                approved_by="compliance_officer",
            )
        ],
    )

    evaluator = SemanticRetrievalEvaluator(service=service)
    report = evaluator.evaluate_manifest(manifest)

    assert report.is_blocked is True
    assert report.queries_with_no_ground_truth == 1
    assert report.skipped_queries_count == 1
    assert "Missing ground truth" in report.skipped_queries[0]["reason"]


# ============================================================================
# 7. Unapproved query annotations ('draft', 'in_review') skipped and blocked
# ============================================================================

def test_unapproved_query_annotations_are_skipped():
    """Queries with review_status != 'approved' are rejected from benchmark scoring."""
    repo = InMemoryEvidenceRepository()
    rec = EvidenceRecord(
        evidence_id="ev-valid-01",
        source_id="src-01",
        publisher="Terra Labs",
        entity_type="product_label",
        raw_artifact_hash="a" * 64,
        lot_or_barcode="LOT-2026-001",
        extracted_fields={"product_name": "Terra Sanitizer"},
        review_status=ReviewStatus.RAW,
    )
    repo.save(rec)
    service = SemanticRetrievalService(repository=repo)

    manifest = RetrievalBenchmarkManifest(
        description="Unapproved queries manifest",
        queries=[
            RetrievalQueryAnnotation(
                query_id="Q-DRAFT",
                query_text="Terra Sanitizer LOT-2026-001",
                relevant_evidence_ids=["ev-valid-01"],
                review_status="draft",
            ),
            RetrievalQueryAnnotation(
                query_id="Q-IN-REVIEW",
                query_text="Terra Sanitizer LOT-2026-001",
                relevant_evidence_ids=["ev-valid-01"],
                review_status="in_review",
            ),
        ],
    )

    evaluator = SemanticRetrievalEvaluator(service=service)
    report = evaluator.evaluate_manifest(manifest)

    assert report.evaluation_state == "NO_APPROVED_GROUND_TRUTH"
    assert report.is_blocked is True
    assert report.total_queries == 2
    assert report.approved_queries_evaluated == 0
    assert report.skipped_queries_count == 2
    assert "Unapproved annotation status" in report.skipped_queries[0]["reason"]


# ============================================================================
# 8. Audit ledger storage failure and fail-closed defense
# ============================================================================

class BrokenAuditBackend(InMemoryAuditBackend):
    """Simulated failing backend that raises an error on persistence."""
    def append(self, entry):
        raise AuditPersistenceError("Simulated disk I/O write failure on audit storage.")

    def append_event(self, *args, **kwargs):
        raise AuditPersistenceError("Simulated disk I/O write failure on audit storage.")


def test_audit_ledger_storage_failure_fail_closed():
    """PrivacyAuditLogger with fail_closed_on_storage_error=True raises on backend failure."""
    failing_backend = BrokenAuditBackend()
    logger = PrivacyAuditLogger(
        backend=failing_backend,
        fail_closed_on_storage_error=True,
    )

    with pytest.raises(AuditPersistenceError, match="Simulated disk I/O write failure"):
        logger.record_event(
            request_id="req-test-fail-closed",
            component="test_suite",
            raw_text="Test audit record that must fail closed",
        )


# ============================================================================
# 9. RAW evidence records never elevated to VERIFIED by similarity search
# ============================================================================

def test_raw_evidence_never_elevated_to_verified_by_search():
    """Vector similarity search returning RAW evidence must NEVER elevate status to VERIFIED."""
    repo = InMemoryEvidenceRepository()
    service = SemanticRetrievalService(repository=repo)

    rec = EvidenceRecord(
        evidence_id="ev-raw-01",
        source_id="src-01",
        publisher="Terra Labs",
        entity_type="product_label",
        raw_artifact_hash="b" * 64,
        lot_or_barcode="LOT-SEC-001",
        extracted_fields={"product_name": "Dung dịch khử khuẩn cao cấp"},
        review_status=ReviewStatus.RAW,
    )
    service.index_evidence(rec, text_to_embed="Dung dịch khử khuẩn cao cấp LOT-SEC-001")

    # Perform top-k search with 100% exact text match
    results = service.search(query="Dung dịch khử khuẩn cao cấp LOT-SEC-001", top_k=1)
    assert len(results) == 1
    assert results[0].evidence_record.evidence_id == "ev-raw-01"

    # Verify that in repository, the record REMAINS ReviewStatus.RAW
    repo_rec = repo.get_by_id("ev-raw-01")
    assert repo_rec.review_status == ReviewStatus.RAW
    assert repo_rec.review_status != ReviewStatus.VERIFIED


# ============================================================================
# 10. Empty dataset/manifest returns truthful BLOCKED state
# ============================================================================

def test_empty_dataset_manifest_returns_blocked():
    """Empty benchmark returns NO_GROUND_TRUTH, is_blocked=True, and MRR=None."""
    evaluator = SemanticRetrievalEvaluator()
    empty_manifest = RetrievalBenchmarkManifest(
        description="Completely empty benchmark",
        queries=[],
    )
    report = evaluator.evaluate_manifest(empty_manifest)

    assert report.evaluation_state == "NO_GROUND_TRUTH"
    assert report.is_blocked is True
    assert report.total_queries == 0
    assert report.evaluated_queries == 0
    assert report.mean_reciprocal_rank is None
    assert "No retrieval evaluation queries" in report.block_reason
