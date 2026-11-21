"""Unit and integration test suite for Semantic Retrieval Quality Evaluation (Phase 9H).

Validates:
1. Exact mathematical precision of IR metrics:
   - Precision@K
   - Recall@K
   - Reciprocal Rank (RR) and Mean Reciprocal Rank (MRR)
2. Edge cases (empty relevant list, empty retrieved list, K larger than retrieved length, K <= 0).
3. Schema constraints with extra="forbid" and duplicate query ID rejection.
4. End-to-end evaluation against SemanticRetrievalService.
5. Critical safety invariant: high semantic similarity never elevates ReviewStatus.RAW to VERIFIED.
6. Fail-closed handling when no benchmark ground truth is present.
"""

from typing import List
import pytest

from packages.schemas.evidence import EvidenceRecord, ReviewStatus
from packages.schemas.retrieval_eval import (
    RetrievalBenchmarkManifest,
    RetrievalEvaluationReport,
    RetrievalQueryAnnotation,
)
from services.retrieval.evaluator import (
    SemanticRetrievalEvaluator,
    compute_precision_at_k,
    compute_recall_at_k,
    compute_reciprocal_rank,
)
from services.retrieval.repository_contract import InMemoryEvidenceRepository
from services.retrieval.semantic_retrieval import SemanticRetrievalService


# ============================================================================
# 1. Hand-Calculated Mathematical Precision of IR Metrics
# ============================================================================

def test_hand_calculated_precision_at_k():
    """Verify Precision@K with exact hand-calculated test vectors.
    
    Retrieved: ['D1', 'D2', 'D3', 'D4', 'D5']
    Relevant : ['D2', 'D5', 'D9']
    
    Top 1: ['D1']                -> hits = 0 -> P@1 = 0 / 1 = 0.0
    Top 2: ['D1', 'D2']          -> hits = 1 -> P@2 = 1 / 2 = 0.50
    Top 3: ['D1', 'D2', 'D3']    -> hits = 1 -> P@3 = 1 / 3 = 0.333333...
    Top 4: ['D1', 'D2', 'D3', 'D4'] -> hits = 1 -> P@4 = 1 / 4 = 0.25
    Top 5: ['D1', 'D2', 'D3', 'D4', 'D5'] -> hits = 2 -> P@5 = 2 / 5 = 0.40
    """
    retrieved = ["D1", "D2", "D3", "D4", "D5"]
    relevant = ["D2", "D5", "D9"]

    assert compute_precision_at_k(retrieved, relevant, k=1) == 0.0
    assert compute_precision_at_k(retrieved, relevant, k=2) == 0.50
    assert pytest.approx(compute_precision_at_k(retrieved, relevant, k=3), 1e-4) == 1.0 / 3.0
    assert compute_precision_at_k(retrieved, relevant, k=4) == 0.25
    assert compute_precision_at_k(retrieved, relevant, k=5) == 0.40


def test_hand_calculated_recall_at_k():
    """Verify Recall@K with exact hand-calculated test vectors.
    
    Retrieved: ['D1', 'D2', 'D3', 'D4', 'D5']
    Relevant : ['D2', 'D5', 'D9'] (Total relevant = 3)
    
    Top 1: hits = 0 -> R@1 = 0 / 3 = 0.0
    Top 2: hits = 1 -> R@2 = 1 / 3 = 0.333333...
    Top 3: hits = 1 -> R@3 = 1 / 3 = 0.333333...
    Top 4: hits = 1 -> R@4 = 1 / 3 = 0.333333...
    Top 5: hits = 2 -> R@5 = 2 / 3 = 0.666666...
    """
    retrieved = ["D1", "D2", "D3", "D4", "D5"]
    relevant = ["D2", "D5", "D9"]

    assert compute_recall_at_k(retrieved, relevant, k=1) == 0.0
    assert pytest.approx(compute_recall_at_k(retrieved, relevant, k=2), 1e-4) == 1.0 / 3.0
    assert pytest.approx(compute_recall_at_k(retrieved, relevant, k=3), 1e-4) == 1.0 / 3.0
    assert pytest.approx(compute_recall_at_k(retrieved, relevant, k=4), 1e-4) == 1.0 / 3.0
    assert pytest.approx(compute_recall_at_k(retrieved, relevant, k=5), 1e-4) == 2.0 / 3.0


def test_hand_calculated_reciprocal_rank():
    """Verify Reciprocal Rank with exact hand-calculated test vectors.
    
    Case 1: First relevant at rank 1 -> RR = 1/1 = 1.0
    Case 2: First relevant at rank 2 -> RR = 1/2 = 0.50
    Case 3: First relevant at rank 4 -> RR = 1/4 = 0.25
    Case 4: No relevant item retrieved -> RR = 0.0
    """
    relevant = ["TARGET-DOC"]

    assert compute_reciprocal_rank(["TARGET-DOC", "OTHER-1"], relevant) == 1.0
    assert compute_reciprocal_rank(["OTHER-1", "TARGET-DOC"], relevant) == 0.50
    assert compute_reciprocal_rank(["OTHER-1", "OTHER-2", "OTHER-3", "TARGET-DOC"], relevant) == 0.25
    assert compute_reciprocal_rank(["OTHER-1", "OTHER-2", "OTHER-3"], relevant) == 0.0


# ============================================================================
# 2. Boundary Cases (Empty sets, out-of-bounds K)
# ============================================================================

def test_retrieval_metrics_empty_relevant_set():
    """When query has zero known relevant documents, Precision, Recall, and RR must be 0.0."""
    retrieved = ["D1", "D2", "D3"]
    assert compute_precision_at_k(retrieved, [], k=3) == 0.0
    assert compute_recall_at_k(retrieved, [], k=3) == 0.0
    assert compute_reciprocal_rank(retrieved, []) == 0.0


def test_retrieval_metrics_empty_retrieved_set():
    """When retrieval returns zero results, Precision, Recall, and RR must be 0.0."""
    relevant = ["D1", "D2"]
    assert compute_precision_at_k([], relevant, k=3) == 0.0
    assert compute_recall_at_k([], relevant, k=3) == 0.0
    assert compute_reciprocal_rank([], relevant) == 0.0


def test_retrieval_metrics_k_zero_or_negative():
    """Non-positive K returns 0.0 gracefully."""
    assert compute_precision_at_k(["D1"], ["D1"], k=0) == 0.0
    assert compute_precision_at_k(["D1"], ["D1"], k=-1) == 0.0
    assert compute_recall_at_k(["D1"], ["D1"], k=0) == 0.0
    assert compute_recall_at_k(["D1"], ["D1"], k=-1) == 0.0


def test_retrieval_metrics_k_greater_than_retrieved_count():
    """When K exceeds retrieved list length, precision denominator remains K."""
    retrieved = ["D1"]
    relevant = ["D1"]
    # Top 5 requested, but only 1 doc returned -> hits = 1, P@5 = 1 / 5 = 0.20
    assert compute_precision_at_k(retrieved, relevant, k=5) == 0.20
    assert compute_recall_at_k(retrieved, relevant, k=5) == 1.0


# ============================================================================
# 3. Schema Contracts & Validation
# ============================================================================

def test_retrieval_manifest_rejects_duplicate_queries():
    """Duplicate query_id in benchmark manifest must be rejected."""
    with pytest.raises(ValueError, match="Duplicate query_id 'Q-01'"):
        RetrievalBenchmarkManifest(
            description="Test benchmark",
            queries=[
                RetrievalQueryAnnotation(query_id="Q-01", query_text="Text 1"),
                RetrievalQueryAnnotation(query_id="Q-01", query_text="Text 2"),
            ],
        )


def test_retrieval_query_rejects_empty_fields():
    """Empty query_id or query_text must raise ValueError."""
    with pytest.raises(ValueError, match="query_id cannot be empty"):
        RetrievalQueryAnnotation(query_id="   ", query_text="Valid text")

    with pytest.raises(ValueError, match="query_text cannot be empty"):
        RetrievalQueryAnnotation(query_id="Q-01", query_text="   ")


# ============================================================================
# 4. End-to-End Evaluator Integration & Safety Invariant Preservation
# ============================================================================

def test_semantic_retrieval_evaluator_end_to_end_and_safety_invariant():
    """Evaluate SemanticRetrievalEvaluator on an in-memory repository and verify RAW preservation."""
    repo = InMemoryEvidenceRepository()
    service = SemanticRetrievalService(repository=repo)

    # Ingest 3 evidence records with ReviewStatus.RAW
    rec1 = EvidenceRecord(
        evidence_id="ev-01",
        source_id="src-01",
        publisher="Công ty Dược Terra",
        entity_type="product_label",
        raw_artifact_hash="1" * 64,
        lot_or_barcode="LOT-TG2026-001",
        extracted_fields={"product_name": "Dung dịch sát khuẩn TerraGuard"},
        review_status=ReviewStatus.RAW,
    )
    rec2 = EvidenceRecord(
        evidence_id="ev-02",
        source_id="src-02",
        publisher="Công ty Sữa Terra",
        entity_type="product_label",
        raw_artifact_hash="2" * 64,
        lot_or_barcode="LOT-MK1-2026-44",
        extracted_fields={"product_name": "Sữa bột dinh dưỡng Terra Milk"},
        review_status=ReviewStatus.RAW,
    )
    rec3 = EvidenceRecord(
        evidence_id="ev-03",
        source_id="src-03",
        publisher="Công ty Trà Terra",
        entity_type="product_label",
        raw_artifact_hash="3" * 64,
        lot_or_barcode="LOT-TEA-9909",
        extracted_fields={"product_name": "Trà thảo mộc thanh nhiệt Terra Detox"},
        review_status=ReviewStatus.RAW,
    )

    service.index_evidence(rec1, text_to_embed="Dung dịch sát khuẩn TerraGuard LOT-TG2026-001")
    service.index_evidence(rec2, text_to_embed="Sữa bột dinh dưỡng Terra Milk LOT-MK1-2026-44")
    service.index_evidence(rec3, text_to_embed="Trà thảo mộc thanh nhiệt Terra Detox LOT-TEA-9909")

    # Define benchmark queries:
    # Query 1 targets rec1 ("ev-01")
    # Query 2 targets rec2 ("ev-02")
    manifest = RetrievalBenchmarkManifest(
        dataset_version="1.0",
        description="End-to-end integration retrieval benchmark",
        queries=[
            RetrievalQueryAnnotation(
                query_id="Q-01",
                query_text="Dung dịch sát khuẩn TerraGuard LOT-TG2026-001",
                relevant_evidence_ids=["ev-01"],
                review_status="approved",
                approved_by="expert_auditor",
            ),
            RetrievalQueryAnnotation(
                query_id="Q-02",
                query_text="Sữa bột dinh dưỡng Terra Milk LOT-MK1-2026-44",
                relevant_evidence_ids=["ev-02"],
                review_status="approved",
                approved_by="expert_auditor",
            ),
        ],
    )

    evaluator = SemanticRetrievalEvaluator(service=service)
    report = evaluator.evaluate_manifest(manifest, k_values=[1, 3])

    assert report.evaluation_state == "EVALUATED"
    assert report.is_blocked is False
    assert report.total_queries == 2
    assert report.evaluated_queries == 2
    assert report.corpus_size == 3
    assert report.queries_with_no_results == 0
    assert report.queries_with_no_ground_truth == 0

    # With deterministic mock embeddings matching identical text, top-1 match is exact
    assert report.mean_precision_at_k[1] == 1.0
    assert report.mean_recall_at_k[1] == 1.0
    assert report.mean_reciprocal_rank == 1.0

    # CRITICAL SECURITY INVARIANT:
    # Ensure all retrieved records in the repository retained ReviewStatus.RAW
    assert report.safety_invariants_preserved is True
    assert repo.get_by_id("ev-01").review_status == ReviewStatus.RAW
    assert repo.get_by_id("ev-02").review_status == ReviewStatus.RAW
    assert repo.get_by_id("ev-03").review_status == ReviewStatus.RAW


def test_semantic_retrieval_evaluator_empty_manifest_returns_blocked():
    """Empty benchmark queries returns NO_GROUND_TRUTH state without falsifying metrics."""
    evaluator = SemanticRetrievalEvaluator()
    manifest = RetrievalBenchmarkManifest(
        description="Empty benchmark",
        queries=[],
    )
    report = evaluator.evaluate_manifest(manifest)
    assert report.evaluation_state == "NO_GROUND_TRUTH"
    assert report.is_blocked is True
    assert "No retrieval evaluation queries" in report.block_reason
    assert report.mean_reciprocal_rank is None
