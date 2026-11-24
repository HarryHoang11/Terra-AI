"""Pytest test suite for Adaptive Retrieval Strategy Selector and 100-Query Benchmark (Phase 17.2.7)."""

import pytest
from benchmarks.phase17_2_7.rag_benchmark_100 import (
    build_100_query_benchmark_dataset,
    Benchmark100Runner,
)
from services.retrieval.adaptive_selector import (
    AdaptiveRetrievalSelector,
    RetrievalStrategy,
)


def test_adaptive_retrieval_selector_routing():
    """Verify that AdaptiveRetrievalSelector routes queries correctly."""
    selector = AdaptiveRetrievalSelector()

    # 1. Exact lot identifier -> EXACT_IDENTIFIER
    plan_lot = selector.select_strategy("Kiểm tra thông tin thu hồi số lô LOT-2024-PT-001")
    assert plan_lot.strategy == RetrievalStrategy.EXACT_IDENTIFIER
    assert plan_lot.primary_identifier == "LOT-2024-PT-001"
    assert plan_lot.identifier_type == "lot"

    # 2. Exact barcode -> EXACT_IDENTIFIER
    plan_barcode = selector.select_strategy("Tra cứu nguồn gốc mã vạch 8935049500018")
    assert plan_barcode.strategy == RetrievalStrategy.EXACT_IDENTIFIER
    assert plan_barcode.primary_identifier == "8935049500018"
    assert plan_barcode.identifier_type == "barcode"

    # 3. Exact CAS number -> EXACT_IDENTIFIER
    plan_cas = selector.select_strategy("Đánh giá nguy hại của chất CAS-50-00-0 formaldehyde")
    assert plan_cas.strategy == RetrievalStrategy.EXACT_IDENTIFIER
    assert plan_cas.primary_identifier == "50-00-0" or "50-00-0" in (plan_cas.primary_identifier or "")

    # 4. Ambiguous multiple lots -> CLARIFICATION_REQUIRED
    plan_ambig = selector.select_strategy("Kiểm tra lô LOT-AAA và lô LOT-BBB cùng lúc")
    assert plan_ambig.strategy == RetrievalStrategy.CLARIFICATION_REQUIRED
    assert plan_ambig.is_ambiguous is True

    # 5. Non-existent / unknown lot query -> routes to EXACT_IDENTIFIER for genuine repository lookup (cheat strings removed)
    plan_neg = selector.select_strategy("Tra cứu lô hàng ảo không tồn tại UNKNOWN-BATCH-0001")
    assert plan_neg.strategy == RetrievalStrategy.EXACT_IDENTIFIER

    # 6. Natural language conceptual question -> HYBRID_SEMANTIC
    plan_sem = selector.select_strategy("Quy chuẩn độ ẩm và vi sinh vật cho sữa bột trẻ em")
    assert plan_sem.strategy in (RetrievalStrategy.HYBRID_SEMANTIC, RetrievalStrategy.DOMAIN_AWARE)


def test_rag_100_query_benchmark_ndcg_superiority():
    """Verify that Adaptive Retrieval achieves superior NDCG@10 and Precision@5 over static pipelines."""
    corpus, queries = build_100_query_benchmark_dataset()
    runner = Benchmark100Runner(corpus)
    summary = runner.run_benchmark(queries)

    # Assert Adaptive Selector outperforms Static Hybrid and BM25-only
    assert summary.adaptive_selector.ndcg_at_10 > summary.static_hybrid.ndcg_at_10
    assert summary.adaptive_selector.ndcg_at_10 > summary.bm25_only.ndcg_at_10
    assert summary.adaptive_selector.precision_at_5 > summary.bm25_only.precision_at_5
    assert summary.adaptive_selector.mrr > summary.bm25_only.mrr
    assert summary.adaptive_selector.latency_p50_ms < 5.0  # Fast-path P50 latency bound
