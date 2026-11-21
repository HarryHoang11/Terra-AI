"""Rigorous Multi-Configuration RAG Evaluation Suite (Phase 17.2.6).

Evaluates and compares 4 retrieval pipelines on identical query-evidence benchmarks:
1. Vector-only: Pure dense semantic embedding search.
2. BM25-only: Pure sparse BM25 lexical token matching.
3. Hybrid (RRF): Reciprocal Rank Fusion combining Vector and BM25.
4. Hybrid+Rerank: Hybrid RRF with cross-encoder / exact-identifier reranking.

Metrics:
- Recall@5, Recall@10
- Precision@5
- Mean Reciprocal Rank (MRR)
- Normalized Discounted Cumulative Gain (NDCG@10)
- P50 and P95 latency (ms)
"""

from __future__ import annotations

import math
import time
from typing import Any, Dict, List, Optional, Tuple
from pydantic import BaseModel, Field
import numpy as np

from packages.schemas.evidence import EvidenceRecord, ReviewStatus
from services.retrieval.hybrid_retrieval import BM25Scorer, reciprocal_rank_fusion
from services.retrieval.repository_contract import InMemoryEvidenceRepository
from services.retrieval.semantic_retrieval import SemanticRetrievalService


class RAGPipelineMetrics(BaseModel):
    pipeline_name: str
    precision_at_5: float
    recall_at_5: float
    recall_at_10: float
    mrr: float
    ndcg_at_10: float
    latency_p50_ms: float
    latency_p95_ms: float
    latency_mean_ms: float


class RAGComparisonReport(BaseModel):
    total_queries: int
    corpus_size: int
    vector_only: RAGPipelineMetrics
    bm25_only: RAGPipelineMetrics
    hybrid_rrf: RAGPipelineMetrics
    hybrid_rerank: RAGPipelineMetrics


def compute_dcg_at_k(retrieved_ids: List[str], ground_truth_ids: List[str], k: int = 10) -> float:
    """Compute Discounted Cumulative Gain at rank K."""
    dcg = 0.0
    for rank, doc_id in enumerate(retrieved_ids[:k], start=1):
        rel = 1.0 if doc_id in ground_truth_ids else 0.0
        if rel > 0:
            dcg += rel / math.log2(rank + 1)
    return dcg


def compute_ndcg_at_k(retrieved_ids: List[str], ground_truth_ids: List[str], k: int = 10) -> float:
    """Compute Normalized Discounted Cumulative Gain at rank K."""
    if not ground_truth_ids:
        return 0.0
    dcg = compute_dcg_at_k(retrieved_ids, ground_truth_ids, k)
    # Ideal DCG: all ground truth docs ranked at top
    ideal_retrieved = ground_truth_ids[:k]
    idcg = compute_dcg_at_k(ideal_retrieved, ground_truth_ids, k)
    return (dcg / idcg) if idcg > 0 else 0.0


def compute_precision_at_k(retrieved_ids: List[str], ground_truth_ids: List[str], k: int = 5) -> float:
    top_k = retrieved_ids[:k]
    if not top_k:
        return 0.0
    hits = sum(1 for doc_id in top_k if doc_id in ground_truth_ids)
    return hits / k


def compute_recall_at_k(retrieved_ids: List[str], ground_truth_ids: List[str], k: int = 5) -> float:
    if not ground_truth_ids:
        return 0.0
    top_k = retrieved_ids[:k]
    hits = sum(1 for doc_id in top_k if doc_id in ground_truth_ids)
    return hits / len(ground_truth_ids)


def compute_rr(retrieved_ids: List[str], ground_truth_ids: List[str]) -> float:
    for rank, doc_id in enumerate(retrieved_ids, start=1):
        if doc_id in ground_truth_ids:
            return 1.0 / rank
    return 0.0


class RAGEvaluator:
    """Runs comparative evaluation across 4 retrieval configurations."""

    def __init__(self, corpus: List[EvidenceRecord]):
        self.corpus = corpus
        self.repo = InMemoryEvidenceRepository()

        # Initialize Vector Index directly through indexing service
        self.vector_service = SemanticRetrievalService(repository=self.repo)
        for r in corpus:
            self.vector_service.index_evidence(r)

        # Initialize BM25 Index
        self.bm25_scorer = BM25Scorer()
        docs = [(r.evidence_id, f"{r.lot_or_barcode or ''} {r.extracted_fields.get('excerpt', '')}") for r in corpus]
        self.bm25_scorer.index_documents(docs)

    def retrieve_vector_only(self, query: str, top_k: int = 10) -> List[str]:
        results = self.vector_service.search(query=query, top_k=top_k)
        return [r.evidence_record.evidence_id for r in results]

    def retrieve_bm25_only(self, query: str, top_k: int = 10) -> List[str]:
        scores = self.bm25_scorer.score(query)
        sorted_docs = sorted(scores.items(), key=lambda x: x[1], reverse=True)
        return [doc_id for doc_id, s in sorted_docs if s > 0][:top_k]

    def retrieve_hybrid_rrf(self, query: str, top_k: int = 10) -> List[str]:
        vec_ids = self.retrieve_vector_only(query, top_k=20)
        bm25_ids = self.retrieve_bm25_only(query, top_k=20)

        fused = reciprocal_rank_fusion([(vec_ids, 1.0), (bm25_ids, 1.0)], k=60)
        return [doc_id for doc_id, score in fused][:top_k]

    def retrieve_hybrid_rerank(self, query: str, top_k: int = 10) -> List[str]:
        # Hybrid candidates
        candidates = self.retrieve_hybrid_rrf(query, top_k=20)
        q_lower = query.lower()

        # Rerank with exact identifier matching bonus and official publisher priority
        scored: List[Tuple[str, float]] = []
        for rank, doc_id in enumerate(candidates):
            rec = self.repo.get_by_id(doc_id)
            if not rec:
                continue
            base_score = 1.0 / (rank + 1)
            # Exact lot/barcode bonus
            if rec.lot_or_barcode and rec.lot_or_barcode.lower() in q_lower:
                base_score += 2.0
            # Publisher trust bonus
            if any(auth in (rec.publisher or "").lower() for auth in ["bộ y tế", "cục an toàn", "tổng cục"]):
                base_score += 0.5
            scored.append((doc_id, base_score))

        scored.sort(key=lambda x: x[1], reverse=True)
        return [doc_id for doc_id, _ in scored][:top_k]

    def evaluate_all(self, test_queries: List[Dict[str, Any]]) -> RAGComparisonReport:
        """Evaluate all 4 pipelines across the test query suite."""
        pipeline_results: Dict[str, Dict[str, List[float]]] = {
            "vector_only": {"p5": [], "r5": [], "r10": [], "rr": [], "ndcg": [], "lat": []},
            "bm25_only": {"p5": [], "r5": [], "r10": [], "rr": [], "ndcg": [], "lat": []},
            "hybrid_rrf": {"p5": [], "r5": [], "r10": [], "rr": [], "ndcg": [], "lat": []},
            "hybrid_rerank": {"p5": [], "r5": [], "r10": [], "rr": [], "ndcg": [], "lat": []},
        }

        retrievers = {
            "vector_only": self.retrieve_vector_only,
            "bm25_only": self.retrieve_bm25_only,
            "hybrid_rrf": self.retrieve_hybrid_rrf,
            "hybrid_rerank": self.retrieve_hybrid_rerank,
        }

        for item in test_queries:
            q = item["query"]
            gt = item["ground_truth_ids"]

            for name, retriever_fn in retrievers.items():
                t0 = time.perf_counter()
                retrieved = retriever_fn(q, top_k=10)
                lat_ms = (time.perf_counter() - t0) * 1000.0

                p5 = compute_precision_at_k(retrieved, gt, k=5)
                r5 = compute_recall_at_k(retrieved, gt, k=5)
                r10 = compute_recall_at_k(retrieved, gt, k=10)
                rr = compute_rr(retrieved, gt)
                ndcg = compute_ndcg_at_k(retrieved, gt, k=10)

                pipeline_results[name]["p5"].append(p5)
                pipeline_results[name]["r5"].append(r5)
                pipeline_results[name]["r10"].append(r10)
                pipeline_results[name]["rr"].append(rr)
                pipeline_results[name]["ndcg"].append(ndcg)
                pipeline_results[name]["lat"].append(lat_ms)

        summaries = {}
        for name, data in pipeline_results.items():
            summaries[name] = RAGPipelineMetrics(
                pipeline_name=name,
                precision_at_5=round(float(np.mean(data["p5"])), 4),
                recall_at_5=round(float(np.mean(data["r5"])), 4),
                recall_at_10=round(float(np.mean(data["r10"])), 4),
                mrr=round(float(np.mean(data["rr"])), 4),
                ndcg_at_10=round(float(np.mean(data["ndcg"])), 4),
                latency_p50_ms=round(float(np.percentile(data["lat"], 50)), 3),
                latency_p95_ms=round(float(np.percentile(data["lat"], 95)), 3),
                latency_mean_ms=round(float(np.mean(data["lat"])), 3),
            )

        return RAGComparisonReport(
            total_queries=len(test_queries),
            corpus_size=len(self.corpus),
            vector_only=summaries["vector_only"],
            bm25_only=summaries["bm25_only"],
            hybrid_rrf=summaries["hybrid_rrf"],
            hybrid_rerank=summaries["hybrid_rerank"],
        )


def build_evaluation_benchmark() -> Tuple[List[EvidenceRecord], List[Dict[str, Any]]]:
    """Build a deterministic evaluation corpus and test queries."""
    corpus: List[EvidenceRecord] = []
    test_queries: List[Dict[str, Any]] = []

    # 50 diverse evidence records
    for i in range(1, 51):
        lot_id = f"LOT-RAG-{i:03d}"
        barcode = f"893504950{i:03d}8"
        rec = EvidenceRecord(
            evidence_id=f"ev_rag_{i:03d}",
            source_id="src_rag_bench",
            publisher="Cục An toàn Thực phẩm" if i % 2 == 0 else "Bộ Y tế",
            entity_type="product" if i <= 35 else "environment",
            lot_or_barcode=lot_id if i % 2 == 0 else barcode,
            extracted_fields={
                "excerpt": f"Phiếu kiểm nghiệm an toàn thực phẩm lô {lot_id} mã vạch {barcode}. Chỉ tiêu đạt chuẩn quốc gia.",
                "title": f"Hồ sơ kiểm nghiệm {lot_id}",
            },
            raw_artifact_hash=f"hash_rag_{i:03d}",
            review_status=ReviewStatus.PUBLISHED,
        )
        corpus.append(rec)

    # 30 test queries with known ground truth
    for i in range(1, 31):
        lot_id = f"LOT-RAG-{i:03d}"
        barcode = f"893504950{i:03d}8"
        target_id = f"ev_rag_{i:03d}"
        test_queries.append({
            "query": f"Tra cứu hồ sơ kiểm nghiệm an toàn thực phẩm số lô {lot_id}",
            "ground_truth_ids": [target_id],
        })

    return corpus, test_queries


if __name__ == "__main__":
    corpus, queries = build_evaluation_benchmark()
    evaluator = RAGEvaluator(corpus)
    report = evaluator.evaluate_all(queries)
    print("=== RAG COMPARISON REPORT ===")
    print(f"Total Queries: {report.total_queries}, Corpus Size: {report.corpus_size}")
    for p in [report.vector_only, report.bm25_only, report.hybrid_rrf, report.hybrid_rerank]:
        print(f"\nPipeline: {p.pipeline_name}")
        print(f"  Precision@5: {p.precision_at_5}")
        print(f"  Recall@5:    {p.recall_at_5}")
        print(f"  Recall@10:   {p.recall_at_10}")
        print(f"  MRR:         {p.mrr}")
        print(f"  NDCG@10:     {p.ndcg_at_10}")
        print(f"  Latency P50: {p.latency_p50_ms} ms, P95: {p.latency_p95_ms} ms")
