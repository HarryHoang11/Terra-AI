"""Unit and Integration Tests for Advanced RAG with BM25 Lexical Scorer & RRF (Phase 17.2.5).

Verifies:
1. Pure-Python BM25Scorer tokenization, IDF weighting, and scoring accuracy.
2. Reciprocal Rank Fusion (RRF) multi-list aggregation and weighting.
3. CrossSourceContradictionDetector catches contradictory safety claims across publishers.
4. HybridRetrievalPipeline integrates lexical scoring and surfaces contradictions.
"""

import pytest
from packages.schemas.domain import DomainID
from packages.schemas.evidence import EvidenceRecord, ReviewStatus
from packages.schemas.unified_evidence import UnifiedEvidenceRecord
from services.retrieval.hybrid_retrieval import (
    BM25Scorer,
    CrossSourceContradictionDetector,
    HybridRetrievalPipeline,
    HybridRetrievalRequest,
    RetrievalMode,
    reciprocal_rank_fusion,
)
from services.retrieval.repository_contract import InMemoryEvidenceRepository


def test_bm25_scorer_weighting():
    """Verify BM25 scorer ranks relevant documents higher than irrelevant ones."""
    scorer = BM25Scorer(k1=1.5, b=0.75)
    docs = [
        ("doc_1", "Sản phẩm sữa chua Vinamilk bị thu hồi do nhiễm khuẩn E.coli nghiêm trọng."),
        ("doc_2", "Tiêu chuẩn kiểm nghiệm độ ẩm của bột mì trong nhà máy thực phẩm."),
        ("doc_3", "Cảnh báo thu hồi khẩn cấp lô sữa bột có độc tố nấm men."),
    ]
    scorer.index_documents(docs)

    scores = scorer.score("thu hồi sữa")
    assert scores["doc_1"] > scores["doc_2"]
    assert scores["doc_3"] > scores["doc_2"]
    assert scores["doc_2"] == 0.0  # Zero matching terms


def test_reciprocal_rank_fusion():
    """Verify RRF merges multiple ranking lists with proper weights."""
    lexical_ranks = ["doc_a", "doc_b", "doc_c"]
    vector_ranks = ["doc_b", "doc_d", "doc_a"]

    # doc_b is rank 2 in lexical, rank 1 in vector -> should have highest fused rank
    fused = reciprocal_rank_fusion([
        (lexical_ranks, 1.0),
        (vector_ranks, 1.0),
    ], k=60)

    top_doc = fused[0][0]
    assert top_doc == "doc_b"

    # doc_a is rank 1 in lexical, rank 3 in vector
    assert any(doc == "doc_a" for doc, _ in fused)


def test_cross_source_contradiction_detection():
    """Verify contradiction detector catches conflicting recall and safe records."""
    detector = CrossSourceContradictionDetector()

    rec_recall = EvidenceRecord(
        evidence_id="ev_rec_1",
        source_id="src_fda",
        publisher="FDA",
        entity_type="product",
        lot_or_barcode="LOT-CONFLICT-101",
        extracted_fields={"excerpt": "Quyết định thu hồi lô sữa LOT-CONFLICT-101 do nhiễm khuẩn."},
        raw_artifact_hash="hash1",
        review_status=ReviewStatus.PUBLISHED,
    )
    rec_safe = EvidenceRecord(
        evidence_id="ev_safe_1",
        source_id="src_mfg",
        publisher="Manufacturer QA",
        entity_type="product",
        lot_or_barcode="LOT-CONFLICT-101",
        extracted_fields={"excerpt": "Chứng nhận sản phẩm LOT-CONFLICT-101 đạt chuẩn an toàn vệ sinh."},
        raw_artifact_hash="hash2",
        review_status=ReviewStatus.PUBLISHED,
    )

    contradictions = detector.detect_contradictions([rec_recall, rec_safe])
    assert len(contradictions) == 1
    c = contradictions[0]
    assert c.conflict_type == "RECALL_STATUS_CONTRADICTION"
    assert "ev_rec_1" in c.conflicting_evidence_ids
    assert "ev_safe_1" in c.conflicting_evidence_ids


def test_hybrid_pipeline_with_bm25_and_contradictions():
    """Verify end-to-end HybridRetrievalPipeline executes BM25 ranking and flags contradictions."""
    repo = InMemoryEvidenceRepository()

    rec1 = UnifiedEvidenceRecord(
        evidence_id="rec_001",
        source_id="cpsc_api",
        domain=DomainID.PRODUCT,
        publisher="CPSC",
        entity_type="product",
        lot_or_barcode="LOT-888",
        review_status=ReviewStatus.PUBLISHED,
        extracted_fields={"title": "Thu hồi khẩn cấp sản phẩm LOT-888 nhiễm khuẩn."},
        raw_artifact_hash="hash_001",
    )
    rec2 = UnifiedEvidenceRecord(
        evidence_id="rec_002",
        source_id="producer_cert",
        domain=DomainID.PRODUCT,
        publisher="Nhà máy Sữa",
        entity_type="product",
        lot_or_barcode="LOT-888",
        review_status=ReviewStatus.PUBLISHED,
        extracted_fields={"title": "Kết quả kiểm nghiệm đạt chuẩn an toàn cho LOT-888."},
        raw_artifact_hash="hash_002",
    )
    repo.save(rec1)
    repo.save(rec2)

    pipeline = HybridRetrievalPipeline(repository=repo)
    req = HybridRetrievalRequest(
        query="thu hồi sản phẩm",
        domains=[DomainID.PRODUCT],
        lot_or_barcodes=["LOT-888"],
        retrieval_modes=[RetrievalMode.EXACT_IDENTIFIER, RetrievalMode.LEXICAL],
    )

    res = pipeline.retrieve(req)
    assert len(res.evidence_records) == 2
    assert RetrievalMode.LEXICAL in res.retrieval_methods_used
    assert len(res.contradictions_detected) == 1
    assert res.contradictions_detected[0].conflict_type == "RECALL_STATUS_CONTRADICTION"
