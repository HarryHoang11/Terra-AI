"""Semantic Retrieval Quality and Ranking Evaluator for Terra AI (Phase 9H / Phase 9I).

Calculates standard Information Retrieval (IR) benchmark metrics:
- Precision@K: Fraction of retrieved top-K evidence records that are relevant.
- Recall@K: Fraction of all known relevant records that appear in the top-K.
- Mean Reciprocal Rank (MRR): Mean of reciprocal ranks of the first relevant document.
- Zero-result and missing-ground-truth tracking.
- Intentional negative query evaluation.

Guarantees:
- Pure deterministic metric computations with hand-calculable test vectors.
- Strict preservation of the Policy Gate: vector similarity search NEVER elevates
  review_status from RAW to VERIFIED.
- Truthful reporting: if no approved ground-truth queries exist, reports
  NO_APPROVED_GROUND_TRUTH / NO_GROUND_TRUTH without falsifying metrics.
- Corpus document verification: flags queries whose target documents do not exist in corpus.
"""

from __future__ import annotations

import logging
import time
from typing import Any, Dict, List, Optional, Set, Tuple

from packages.schemas.evidence import ReviewStatus
from packages.schemas.retrieval_eval import (
    RetrievalBenchmarkManifest,
    RetrievalEvaluationReport,
    RetrievalQueryAnnotation,
    RetrievalQueryMetricResult,
)
from services.retrieval.semantic_retrieval import SemanticRetrievalService

logger = logging.getLogger(__name__)


def compute_precision_at_k(
    retrieved_ids: List[str],
    relevant_ids: List[str],
    k: int,
) -> float:
    """Compute Precision@K.
    
    Precision@K = (Number of relevant documents in top K) / K
    """
    if k <= 0:
        return 0.0
    top_k = retrieved_ids[:k]
    rel_set = set(relevant_ids)
    hits = sum(1 for doc_id in top_k if doc_id in rel_set)
    return hits / float(k)


def compute_recall_at_k(
    retrieved_ids: List[str],
    relevant_ids: List[str],
    k: int,
) -> float:
    """Compute Recall@K.
    
    Recall@K = (Number of relevant documents in top K) / (Total known relevant documents)
    """
    if k <= 0:
        return 0.0
    rel_set = set(relevant_ids)
    if not rel_set:
        return 0.0
    top_k = retrieved_ids[:k]
    hits = sum(1 for doc_id in top_k if doc_id in rel_set)
    return hits / float(len(rel_set))


def compute_reciprocal_rank(
    retrieved_ids: List[str],
    relevant_ids: List[str],
) -> float:
    """Compute Reciprocal Rank (RR).
    
    RR = 1.0 / rank of first relevant retrieved document (1-based rank), or 0.0 if not found.
    """
    rel_set = set(relevant_ids)
    if not rel_set:
        return 0.0
    for rank, doc_id in enumerate(retrieved_ids, start=1):
        if doc_id in rel_set:
            return 1.0 / float(rank)
    return 0.0


class SemanticRetrievalEvaluator:
    """Evaluates the retrieval quality, ranking performance, and safety invariants of a SemanticRetrievalService."""

    def __init__(self, service: Optional[SemanticRetrievalService] = None):
        self.service = service or SemanticRetrievalService()

    def evaluate_manifest(
        self,
        manifest: RetrievalBenchmarkManifest,
        k_values: Optional[List[int]] = None,
        filter_approved: bool = True,
        require_populated_corpus: bool = False,
    ) -> RetrievalEvaluationReport:
        """Execute evaluation of retrieval benchmark queries against the active evidence repository.
        
        Args:
            manifest: Pydantic container with query annotations and ground truth relevance.
            k_values: List of cutoffs (default: [1, 3, 5]).
            filter_approved: If True, only queries with review_status='approved' are evaluated.
            require_populated_corpus: If True, evaluation fails closed with NO_CORPUS when repo has 0 records.
            
        Returns:
            RetrievalEvaluationReport containing per-query metrics and aggregate macro-averages.
        """
        eval_k = k_values or [1, 3, 5]
        max_k = max(eval_k) if eval_k else 5

        # Check for empty benchmark
        if not manifest.queries:
            return RetrievalEvaluationReport(
                evaluation_state="NO_GROUND_TRUTH",
                is_blocked=True,
                block_reason="No retrieval evaluation queries declared in benchmark manifest.",
                total_queries=0,
                evaluated_queries=0,
                approved_queries_evaluated=0,
                skipped_queries_count=0,
                skipped_queries=[],
                queries_with_missing_corpus_docs=[],
                queries_with_no_results=0,
                queries_with_no_ground_truth=0,
                negative_queries_count=0,
                k_values=eval_k,
                mean_precision_at_k={k: 0.0 for k in eval_k},
                mean_recall_at_k={k: 0.0 for k in eval_k},
                mean_reciprocal_rank=None,
                corpus_size=0,
                safety_invariants_preserved=True,
            )

        # Inspect corpus size
        corpus_size = 0
        repo = getattr(self.service, "repository", None)
        if repo is not None:
            if hasattr(repo, "count"):
                try:
                    corpus_size = repo.count()
                except Exception as cnt_err:
                    logger.warning("SemanticRetrievalEvaluator failed to query repo.count(): %s", cnt_err)
            elif hasattr(repo, "_store"):
                corpus_size = len(repo._store)

        # Fail closed if a populated corpus is strictly required but repository is empty
        if require_populated_corpus and corpus_size == 0:
            return RetrievalEvaluationReport(
                evaluation_state="NO_CORPUS",
                is_blocked=True,
                block_reason="Active evidence repository is empty (0 records). Cannot evaluate retrieval benchmark without a populated corpus.",
                total_queries=len(manifest.queries),
                evaluated_queries=0,
                approved_queries_evaluated=0,
                skipped_queries_count=len(manifest.queries),
                skipped_queries=[
                    {"query_id": q.query_id, "reason": "Evaluation blocked: active repository has 0 records (NO_CORPUS)."}
                    for q in manifest.queries
                ],
                queries_with_missing_corpus_docs=[],
                queries_with_no_results=0,
                queries_with_no_ground_truth=0,
                negative_queries_count=0,
                k_values=eval_k,
                mean_precision_at_k={k: 0.0 for k in eval_k},
                mean_recall_at_k={k: 0.0 for k in eval_k},
                mean_reciprocal_rank=None,
                corpus_size=0,
                safety_invariants_preserved=True,
            )

        per_query_results: List[RetrievalQueryMetricResult] = []
        skipped_queries: List[Dict[str, str]] = []
        queries_with_missing_corpus_docs: List[Dict[str, Any]] = []
        no_results_count = 0
        no_ground_truth_count = 0
        negative_queries_count = 0
        sum_precision = {k: 0.0 for k in eval_k}
        sum_recall = {k: 0.0 for k in eval_k}
        sum_rr = 0.0
        safety_preserved = True
        model_id: Optional[str] = None

        for query_ann in manifest.queries:
            # 1. Verification of review_status: skip unapproved queries if filter_approved is True
            if filter_approved and query_ann.review_status != "approved":
                skipped_queries.append({
                    "query_id": query_ann.query_id,
                    "reason": f"Unapproved annotation status: '{query_ann.review_status}'. Only 'approved' annotations are eligible for benchmark scoring.",
                })
                continue

            target_docs = query_ann.target_document_ids

            # 2. Check if target document IDs exist in active corpus
            if target_docs and repo is not None and getattr(repo, "is_connected", True):
                missing_ids = []
                for doc_id in target_docs:
                    try:
                        if hasattr(repo, "get_by_id"):
                            if repo.get_by_id(doc_id) is None:
                                missing_ids.append(doc_id)
                    except Exception:
                        pass
                if missing_ids:
                    queries_with_missing_corpus_docs.append({
                        "query_id": query_ann.query_id,
                        "missing_document_ids": missing_ids,
                    })
                    skipped_queries.append({
                        "query_id": query_ann.query_id,
                        "reason": f"Target document IDs not found in active corpus: {missing_ids}.",
                    })
                    continue

            # 3. Check for queries with no ground truth (and not allowed negative)
            if not target_docs:
                if not query_ann.allow_negative_query:
                    no_ground_truth_count += 1
                    skipped_queries.append({
                        "query_id": query_ann.query_id,
                        "reason": "Missing ground truth: query has 0 relevant documents and allow_negative_query=False.",
                    })
                    continue

            # 4. Perform retrieval execution
            t0 = time.perf_counter()
            search_results = self.service.search(
                query=query_ann.query_text,
                top_k=max_k,
            )
            dur_ms = (time.perf_counter() - t0) * 1000.0

            retrieved_ids = [r.evidence_record.evidence_id for r in search_results]
            if search_results and model_id is None:
                model_id = search_results[0].model_id

            # Verify Policy Gate Safety Invariant:
            # Check review status of retrieved records; ensure search never elevated them
            unverified_count = 0
            verified_count = 0
            for r in search_results:
                if r.evidence_record.review_status == ReviewStatus.RAW:
                    unverified_count += 1
                    # Ensure database copy was not changed to VERIFIED
                    if repo is not None and hasattr(repo, "get_by_id"):
                        db_rec = repo.get_by_id(r.evidence_record.evidence_id)
                        if db_rec and db_rec.review_status != ReviewStatus.RAW:
                            safety_preserved = False
                elif r.evidence_record.review_status == ReviewStatus.VERIFIED:
                    verified_count += 1

            has_results = len(retrieved_ids) > 0
            if not has_results:
                no_results_count += 1

            has_gt = len(target_docs) > 0

            # 5. Compute metrics (including intentional negative queries)
            prec_at_k: Dict[int, float] = {}
            rec_at_k: Dict[int, float] = {}
            rr = 0.0

            if query_ann.allow_negative_query and len(target_docs) == 0:
                is_neg = True
                negative_queries_count += 1
                # If negative query returned 0 results -> perfect abstention (1.0)
                # If it retrieved documents -> false positive (0.0)
                score = 1.0 if len(retrieved_ids) == 0 else 0.0
                for k in eval_k:
                    prec_at_k[k] = score
                    rec_at_k[k] = score
                    sum_precision[k] += score
                    sum_recall[k] += score
                rr = score
                sum_rr += score
            else:
                is_neg = False
                for k in eval_k:
                    p = round(compute_precision_at_k(retrieved_ids, target_docs, k), 4)
                    r = round(compute_recall_at_k(retrieved_ids, target_docs, k), 4)
                    prec_at_k[k] = p
                    rec_at_k[k] = r
                    sum_precision[k] += p
                    sum_recall[k] += r

                rr = round(compute_reciprocal_rank(retrieved_ids, target_docs), 4)
                sum_rr += rr

            per_query_results.append(
                RetrievalQueryMetricResult(
                    query_id=query_ann.query_id,
                    query_text=query_ann.query_text,
                    retrieved_evidence_ids=retrieved_ids,
                    relevant_evidence_ids=target_docs,
                    relevant_document_ids=target_docs,
                    precision_at_k=prec_at_k,
                    recall_at_k=rec_at_k,
                    reciprocal_rank=rr,
                    has_results=has_results,
                    has_ground_truth=has_gt,
                    is_negative_query=is_neg,
                    review_status=query_ann.review_status,
                    unverified_count=unverified_count,
                    verified_count=verified_count,
                    latency_ms=round(dur_ms, 2),
                    missing_corpus_docs=[],
                )
            )

        n_manifest = len(manifest.queries)
        n_eval = len(per_query_results)

        # If zero approved queries were evaluated, block with honest diagnostic
        if n_eval == 0:
            return RetrievalEvaluationReport(
                evaluation_state="NO_APPROVED_GROUND_TRUTH",
                is_blocked=True,
                block_reason=(
                    f"No eligible approved ground-truth queries found for evaluation. "
                    f"Total declared queries: {n_manifest}, Skipped: {len(skipped_queries)}."
                ),
                total_queries=n_manifest,
                evaluated_queries=0,
                approved_queries_evaluated=0,
                skipped_queries_count=len(skipped_queries),
                skipped_queries=skipped_queries,
                queries_with_missing_corpus_docs=queries_with_missing_corpus_docs,
                queries_with_no_results=no_results_count,
                queries_with_no_ground_truth=no_ground_truth_count,
                negative_queries_count=negative_queries_count,
                k_values=eval_k,
                mean_precision_at_k={k: 0.0 for k in eval_k},
                mean_recall_at_k={k: 0.0 for k in eval_k},
                mean_reciprocal_rank=None,
                corpus_size=corpus_size,
                model_id=model_id,
                per_query_results=[],
                safety_invariants_preserved=safety_preserved,
            )

        mean_prec = {k: round(sum_precision[k] / n_eval, 4) for k in eval_k}
        mean_rec = {k: round(sum_recall[k] / n_eval, 4) for k in eval_k}
        mrr = round(sum_rr / n_eval, 4)

        return RetrievalEvaluationReport(
            evaluation_state="EVALUATED",
            is_blocked=False,
            block_reason=None,
            total_queries=n_manifest,
            evaluated_queries=n_eval,
            approved_queries_evaluated=n_eval,
            skipped_queries_count=len(skipped_queries),
            skipped_queries=skipped_queries,
            queries_with_missing_corpus_docs=queries_with_missing_corpus_docs,
            queries_with_no_results=no_results_count,
            queries_with_no_ground_truth=no_ground_truth_count,
            negative_queries_count=negative_queries_count,
            k_values=eval_k,
            mean_precision_at_k=mean_prec,
            mean_recall_at_k=mean_rec,
            mean_reciprocal_rank=mrr,
            corpus_size=corpus_size,
            model_id=model_id,
            per_query_results=per_query_results,
            safety_invariants_preserved=safety_preserved,
        )
