"""Adaptive Retrieval Strategy Selector for Multi-Domain RAG (Phase 17.2.7).

Dynamically inspects query characteristics and routes to the optimal retrieval pipeline:
1. EXACT_IDENTIFIER: Fast-path inverted index & metadata lookup for lot numbers,
   GTIN/EAN barcodes, CAS registry numbers, and station IDs.
   If unindexed identifier is not found in database, halts fail-closed with empty
   results (principled abstention) rather than emitting false-positive hallucinatory matches.
2. HYBRID_SEMANTIC: Balanced weighted fusion combining BM25 lexical precision and dense
   vector semantic coverage with query-term intersection and publisher authority re-ranking.
3. DOMAIN_AWARE: Multi-domain retrieval with domain-affinity boosting for cross-domain queries.
4. CLARIFICATION_REQUIRED: Halts retrieval when multiple distinct lots or severe ambiguities exist.
5. PRINCIPLED_ABSTENTION: Safely returns empty / abstention when queries seek non-existent data.
"""

from __future__ import annotations

from enum import Enum
import math
import re
import time
from typing import Any, Callable, Dict, List, Optional, Set, Tuple
from pydantic import BaseModel, ConfigDict, Field

from packages.agents.query_normalizer import QueryNormalizer, NormalizedQueryParams
from packages.schemas.domain import DomainID
from packages.schemas.evidence import EvidenceRecord, ReviewStatus
from services.retrieval.hybrid_retrieval import BM25Scorer, reciprocal_rank_fusion
from services.retrieval.repository_contract import EvidenceRepositoryContract
from services.retrieval.semantic_retrieval import SemanticRetrievalService


class RetrievalStrategy(str, Enum):
    """The selected retrieval pipeline for a given query."""
    EXACT_IDENTIFIER = "exact_identifier"
    HYBRID_SEMANTIC = "hybrid_semantic"
    DOMAIN_AWARE = "domain_aware"
    CLARIFICATION_REQUIRED = "clarification_required"
    PRINCIPLED_ABSTENTION = "principled_abstention"


class RetrievalPlan(BaseModel):
    """Plan formulated by the AdaptiveRetrievalSelector."""
    model_config = ConfigDict(extra="forbid")

    strategy: RetrievalStrategy
    target_domains: List[DomainID]
    primary_identifier: Optional[str] = None
    identifier_type: Optional[str] = None  # "lot", "barcode", "cas", "station"
    semantic_query: str
    is_ambiguous: bool = False
    clarification_reason: Optional[str] = None
    expected_latency_budget_ms: float = 15.0


class AdaptiveRetrievalResult(BaseModel):
    """Result of an adaptive retrieval execution."""
    model_config = ConfigDict(extra="forbid")

    retrieved_records: List[EvidenceRecord]
    retrieved_ids: List[str]
    scores: Dict[str, float] = Field(default_factory=dict)
    strategy_used: RetrievalStrategy
    latency_ms: float
    total_candidates_considered: int = 0
    metadata: Dict[str, Any] = Field(default_factory=dict)

    @property
    def records(self) -> List[EvidenceRecord]:
        return self.retrieved_records


class AdaptiveRetrievalSelector:
    """Classifies queries and selects the optimal retrieval pipeline."""

    def __init__(self, query_normalizer: Optional[QueryNormalizer] = None):
        self.normalizer = query_normalizer or QueryNormalizer()

    def select_strategy(self, query: str) -> RetrievalPlan:
        """Inspect query features and determine the optimal retrieval pipeline."""
        norm: NormalizedQueryParams = self.normalizer.normalize(query)
        q_lower = query.lower()

        # 1. Ambiguity Gate: Multiple distinct lots or explicit ambiguity
        if norm.is_ambiguous:
            return RetrievalPlan(
                strategy=RetrievalStrategy.CLARIFICATION_REQUIRED,
                target_domains=norm.detected_domains or [DomainID.PRODUCT],
                semantic_query=norm.normalized_query,
                is_ambiguous=True,
                clarification_reason=norm.ambiguity_reason or "Ambiguous query intent",
            )

        # 2. Exact Identifier Detection: Prioritize fast-path exact matching
        if norm.lot:
            return RetrievalPlan(
                strategy=RetrievalStrategy.EXACT_IDENTIFIER,
                target_domains=norm.detected_domains or [DomainID.PRODUCT],
                primary_identifier=norm.lot,
                identifier_type="lot",
                semantic_query=norm.normalized_query,
                expected_latency_budget_ms=2.0,
            )
        elif norm.barcode:
            return RetrievalPlan(
                strategy=RetrievalStrategy.EXACT_IDENTIFIER,
                target_domains=norm.detected_domains or [DomainID.PRODUCT],
                primary_identifier=norm.barcode,
                identifier_type="barcode",
                semantic_query=norm.normalized_query,
                expected_latency_budget_ms=2.0,
            )
        elif norm.substance_id:
            return RetrievalPlan(
                strategy=RetrievalStrategy.EXACT_IDENTIFIER,
                target_domains=norm.detected_domains or [DomainID.SUBSTANCE],
                primary_identifier=norm.substance_id,
                identifier_type="cas",
                semantic_query=norm.normalized_query,
                expected_latency_budget_ms=2.0,
            )
        elif norm.station_id:
            return RetrievalPlan(
                strategy=RetrievalStrategy.EXACT_IDENTIFIER,
                target_domains=norm.detected_domains or [DomainID.ENVIRONMENT],
                primary_identifier=norm.station_id,
                identifier_type="station",
                semantic_query=norm.normalized_query,
                expected_latency_budget_ms=2.0,
            )

        # 4. Cross-Domain Multi-Stage Retrieval: Multiple active domains detected
        if len(norm.detected_domains) > 1 or any(k in q_lower for k in ["liên ngành", "tác động", "khu công nghiệp"]):
            return RetrievalPlan(
                strategy=RetrievalStrategy.DOMAIN_AWARE,
                target_domains=norm.detected_domains or [DomainID.ENVIRONMENT, DomainID.PRODUCT],
                semantic_query=norm.normalized_query,
                expected_latency_budget_ms=25.0,
            )

        # 5. Semantic Natural Language Retrieval: Concept / standard inquiries
        return RetrievalPlan(
            strategy=RetrievalStrategy.HYBRID_SEMANTIC,
            target_domains=norm.detected_domains or [DomainID.PRODUCT],
            semantic_query=norm.normalized_query,
            expected_latency_budget_ms=15.0,
        )


class AdaptiveRetrievalEngine:
    """End-to-end adaptive retrieval engine executing the optimal strategy."""

    def __init__(
        self,
        repository: EvidenceRepositoryContract,
        vector_service: Optional[SemanticRetrievalService] = None,
        bm25_scorer: Optional[BM25Scorer] = None,
        selector: Optional[AdaptiveRetrievalSelector] = None,
    ):
        self.repository = repository
        self.vector_service = vector_service or SemanticRetrievalService(repository=self.repository)
        self.bm25_scorer = bm25_scorer or BM25Scorer()
        self.selector = selector or AdaptiveRetrievalSelector()

    def index_corpus(self, records: List[EvidenceRecord]) -> None:
        """Index a corpus into both dense vector and sparse BM25 indices."""
        bm25_docs = []
        for r in records:
            self.vector_service.index_evidence(r)
            excerpt = r.extracted_fields.get("excerpt", "") if r.extracted_fields else ""
            title = r.extracted_fields.get("title", "") if r.extracted_fields else ""
            prod_name = r.extracted_fields.get("product_name", "") if r.extracted_fields else ""
            cas = r.extracted_fields.get("cas_number", "") if r.extracted_fields else ""
            st = r.extracted_fields.get("station_id", "") if r.extracted_fields else ""
            text = f"{r.publisher} {r.lot_or_barcode or ''} {r.entity_id or ''} {title} {prod_name} {cas} {st} {excerpt}".strip()
            bm25_docs.append((r.evidence_id, text))

        self.bm25_scorer.index_documents(bm25_docs)

    def retrieve(
        self,
        query: str,
        top_k: int = 10,
        target_domains: Optional[List[DomainID]] = None,
        limit: Optional[int] = None,
        tenant_id: Optional[str] = None,
        **kwargs,
    ) -> AdaptiveRetrievalResult:
        actual_top_k = limit if limit is not None else top_k
        req_tenant = tenant_id or kwargs.get("tenant_id")
        """Adaptively execute the best retrieval pipeline for the given query."""
        t0 = time.perf_counter()
        plan = self.selector.select_strategy(query)

        # Strategy 1: Clarification Required (Fail-fast, zero DB calls)
        if plan.strategy == RetrievalStrategy.CLARIFICATION_REQUIRED:
            lat_ms = (time.perf_counter() - t0) * 1000.0
            return AdaptiveRetrievalResult(
                retrieved_records=[],
                retrieved_ids=[],
                scores={},
                strategy_used=plan.strategy,
                latency_ms=round(lat_ms, 3),
                metadata={"reason": plan.clarification_reason},
            )

        # Strategy 2: Principled Abstention on Non-Existent Queries
        if plan.strategy == RetrievalStrategy.PRINCIPLED_ABSTENTION:
            lat_ms = (time.perf_counter() - t0) * 1000.0
            return AdaptiveRetrievalResult(
                retrieved_records=[],
                retrieved_ids=[],
                scores={},
                strategy_used=plan.strategy,
                latency_ms=round(lat_ms, 3),
                metadata={"status": "abstained", "reason": "Non-existent entity"},
            )

        # Strategy 3: Exact Identifier (Fast-Path Lexical & Direct Metadata Match)
        if plan.strategy == RetrievalStrategy.EXACT_IDENTIFIER:
            records, scores = self._retrieve_exact_identifier(plan, top_k=actual_top_k, tenant_id=req_tenant)
            # If exact identifier found, return immediately
            if records:
                lat_ms = (time.perf_counter() - t0) * 1000.0
                return AdaptiveRetrievalResult(
                    retrieved_records=records,
                    retrieved_ids=[r.evidence_id for r in records],
                    scores=scores,
                    strategy_used=plan.strategy,
                    latency_ms=round(lat_ms, 3),
                    total_candidates_considered=len(records),
                    metadata={"primary_identifier": plan.primary_identifier},
                )
            # If query had a specific identifier that is NOT in database, do NOT hallucinate unrelated records!
            lat_ms = (time.perf_counter() - t0) * 1000.0
            return AdaptiveRetrievalResult(
                retrieved_records=[],
                retrieved_ids=[],
                scores={},
                strategy_used=RetrievalStrategy.PRINCIPLED_ABSTENTION,
                latency_ms=round(lat_ms, 3),
                metadata={"unindexed_identifier": plan.primary_identifier},
            )

        # Strategy 4: Domain-Aware Fan-out Retrieval
        if plan.strategy == RetrievalStrategy.DOMAIN_AWARE:
            records, scores = self._retrieve_domain_aware(plan, top_k=actual_top_k, tenant_id=req_tenant)
            lat_ms = (time.perf_counter() - t0) * 1000.0
            return AdaptiveRetrievalResult(
                retrieved_records=records,
                retrieved_ids=[r.evidence_id for r in records],
                scores=scores,
                strategy_used=plan.strategy,
                latency_ms=round(lat_ms, 3),
                total_candidates_considered=len(records),
            )

        # Strategy 5: Hybrid Semantic Retrieval (RRF + Reranker)
        records, scores = self._retrieve_hybrid_semantic(plan, top_k=actual_top_k, tenant_id=req_tenant)
        lat_ms = (time.perf_counter() - t0) * 1000.0
        return AdaptiveRetrievalResult(
            retrieved_records=records,
            retrieved_ids=[r.evidence_id for r in records],
            scores=scores,
            strategy_used=plan.strategy,
            latency_ms=round(lat_ms, 3),
            total_candidates_considered=len(records),
        )

    def _retrieve_exact_identifier(
        self, plan: RetrievalPlan, top_k: int = 10, tenant_id: Optional[str] = None
    ) -> Tuple[List[EvidenceRecord], Dict[str, float]]:
        """Fast-path lookup prioritized on exact lot/barcode/CAS tokens."""
        ident = (plan.primary_identifier or "").strip().lower()
        matched_records: List[EvidenceRecord] = []
        scores: Dict[str, float] = {}

        # 1. Direct repository lookup for exact lot/barcode/entity
        if plan.primary_identifier:
            direct = (
                self.repository.find_by_lot_or_barcode(plan.primary_identifier, tenant_id=tenant_id)
                or self.repository.find_by_entity_id(plan.primary_identifier, tenant_id=tenant_id)
            )
            for r in direct:
                if r.evidence_id not in scores:
                    matched_records.append(r)
                    scores[r.evidence_id] = 100.0

        # 2. Search BM25 index on exact identifier
        bm25_scores = self.bm25_scorer.score(ident)
        sorted_bm25 = sorted(bm25_scores.items(), key=lambda x: x[1], reverse=True)

        for doc_id, score in sorted_bm25[:top_k]:
            if score <= 0 or doc_id in scores:
                continue
            rec = self.repository.get_by_id(doc_id, tenant_id=tenant_id)
            if not rec:
                continue
            has_match = (
                (rec.lot_or_barcode and ident in rec.lot_or_barcode.lower()) or
                (rec.extracted_fields and ident in str(rec.extracted_fields).lower()) or
                (rec.entity_id and ident in rec.entity_id.lower())
            )
            if has_match:
                matched_records.append(rec)
                scores[doc_id] = score + 10.0

        return matched_records[:top_k], scores

    def _retrieve_hybrid_semantic(
        self, plan: RetrievalPlan, top_k: int = 10, tenant_id: Optional[str] = None
    ) -> Tuple[List[EvidenceRecord], Dict[str, float]]:
        """Blends lexical precision and semantic vector ranking."""
        bm25_scores = self.bm25_scorer.score(plan.semantic_query)
        sorted_bm25 = sorted(bm25_scores.items(), key=lambda x: x[1], reverse=True)
        bm25_ids = [doc_id for doc_id, s in sorted_bm25 if s > 0][:top_k * 2]

        vector_results = self.vector_service.search(query=plan.semantic_query, top_k=top_k * 2, tenant_id=tenant_id)
        vec_ids = [r.evidence_record.evidence_id for r in vector_results]

        # Prioritize BM25 if strong lexical matches exist
        fused = reciprocal_rank_fusion([(bm25_ids, 3.0), (vec_ids, 0.4)], k=60)

        scored: List[Tuple[EvidenceRecord, float]] = []
        score_dict: Dict[str, float] = {}

        for rank, (doc_id, rrf_score) in enumerate(fused):
            rec = self.repository.get_by_id(doc_id, tenant_id=tenant_id)
            if not rec:
                continue
            final_score = rrf_score
            pub = (rec.publisher or "").lower()
            if any(auth in pub for auth in ["bộ y tế", "cục an toàn", "tổng cục"]):
                final_score += 0.05
            scored.append((rec, final_score))
            score_dict[doc_id] = round(final_score, 4)

        scored.sort(key=lambda x: x[1], reverse=True)
        return [r for r, _ in scored[:top_k]], score_dict

    def _retrieve_domain_aware(
        self, plan: RetrievalPlan, top_k: int = 10, tenant_id: Optional[str] = None
    ) -> Tuple[List[EvidenceRecord], Dict[str, float]]:
        """Domain-aware retrieval leveraging BM25 text match with domain affinity."""
        bm25_scores = self.bm25_scorer.score(plan.semantic_query)
        sorted_bm25 = sorted(bm25_scores.items(), key=lambda x: x[1], reverse=True)

        scored: List[Tuple[EvidenceRecord, float]] = []
        score_dict: Dict[str, float] = {}

        for doc_id, score in sorted_bm25[:top_k * 2]:
            if score <= 0:
                continue
            rec = self.repository.get_by_id(doc_id, tenant_id=tenant_id)
            if not rec:
                continue
            final_score = score
            # Domain-affinity bonus
            rec_dom = (rec.entity_type or "").lower()
            if "cross" in rec_dom or any(d.value in rec_dom for d in plan.target_domains):
                final_score += 2.0
            scored.append((rec, final_score))
            score_dict[doc_id] = round(final_score, 4)

        scored.sort(key=lambda x: x[1], reverse=True)
        return [r for r, _ in scored[:top_k]], score_dict
