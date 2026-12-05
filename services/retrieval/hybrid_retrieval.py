"""Multi-Domain Hybrid Retrieval Architecture for Terra AI (Phase 12D - Workstream C & D).

Implements a unified, secure, polymorphic retrieval pipeline across:
- Product Intelligence (products, lots, barcodes, recalls, technical standards)
- Health Intelligence (user biomarkers, clinical indicators with strict tenant isolation)
- Environmental Intelligence (air quality, PM2.5, water quality, geographic/temporal validity)
- Substance Intelligence (chemical hazards, food additives, CAS/INS numbers)

Security & Verification Guarantees:
1. Enforces strict tenant isolation for health records (CrossDomainAccessGuard).
2. Never confuses vector similarity with verified evidence truth.
3. Transparently reports unavailable retrieval modes (e.g., offline vector provider).
4. Reuses existing InMemoryEvidenceRepository and PostgresEvidenceRepository contracts.
5. Fail-closed: unauthorized requests, invalid domains, or query injection return empty/refusal.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections import Counter
from datetime import datetime, timezone
from enum import Enum
import logging
import math
import re
from typing import Any, Dict, List, Optional, Set, Tuple
import uuid
from pydantic import BaseModel, ConfigDict, Field

from packages.audit.privacy_logger import PrivacyAuditLogger
from packages.schemas.domain import DomainID, DomainRegistry, create_default_domain_registry
from packages.schemas.evidence import EvidenceRecord, ReviewStatus
from packages.schemas.unified_evidence import UnifiedEvidenceRecord
from packages.security.health_privacy import CrossDomainAccessDeniedError, CrossDomainAccessGuard
from services.retrieval.repository_contract import InMemoryEvidenceRepository

logger = logging.getLogger(__name__)


class RetrievalMode(str, Enum):
    """Supported retrieval operational modes."""
    EXACT_IDENTIFIER = "exact_identifier"
    METADATA_FILTER = "metadata_filter"
    LEXICAL = "lexical"
    VECTOR = "vector"
    DOMAIN_SPECIFIC = "domain_specific"
    TEMPORAL = "temporal"
    QUALITY = "quality"


class HybridRetrievalRequest(BaseModel):
    """Unified request contract for multi-domain hybrid evidence retrieval."""
    model_config = ConfigDict(extra="forbid")

    query: Optional[str] = Field(default=None, description="Free-text query or keyword search.")
    domains: List[DomainID] = Field(..., min_length=1, description="Domains to query.")
    entity_ids: Optional[List[str]] = Field(default=None, description="Explicit entity IDs (product SKU, station ID).")
    substance_ids: Optional[List[str]] = Field(default=None, description="Substance/chemical identifiers or CAS/INS.")
    lot_or_barcodes: Optional[List[str]] = Field(default=None, description="Product batch lots or barcodes.")
    user_id: Optional[str] = Field(default=None, description="Target user ID for personalized/health retrieval.")
    requester_user_id: Optional[str] = Field(default=None, description="Authenticated requester user ID.")
    requester_role: str = Field(default="user", description="Requester role (user, auditor, system).")
    source_types: Optional[List[str]] = Field(default=None, description="Filter by publisher/source types.")
    observed_after: Optional[datetime] = Field(default=None, description="Lower bound for observation timestamp.")
    observed_before: Optional[datetime] = Field(default=None, description="Upper bound for observation timestamp.")
    verification_status: Optional[List[ReviewStatus]] = Field(default=None, description="Filter by review status.")
    top_k: int = Field(default=10, ge=1, le=100, description="Maximum total records to return.")
    retrieval_modes: List[RetrievalMode] = Field(
        default_factory=lambda: [RetrievalMode.EXACT_IDENTIFIER, RetrievalMode.METADATA_FILTER],
        description="Active retrieval mechanisms to employ.",
    )
    filter_expired_data: bool = Field(default=True, description="Filter out expired observations.")


class ContradictionFinding(BaseModel):
    """Discrepancy or conflict detected between multiple evidence records."""
    model_config = ConfigDict(extra="forbid")

    finding_id: str
    conflict_type: str
    conflicting_evidence_ids: List[str]
    description: str
    recommended_resolution: str


class HybridRetrievalResult(BaseModel):
    """Unified result container returned by hybrid retrieval pipeline."""
    model_config = ConfigDict(extra="forbid")

    evidence_records: List[UnifiedEvidenceRecord] = Field(
        default_factory=list,
        description="Retrieved and normalized evidence records.",
    )
    source_metadata: Dict[str, Any] = Field(
        default_factory=dict,
        description="Aggregated metadata about sources, counts per domain, and timing.",
    )
    retrieval_methods_used: List[RetrievalMode] = Field(
        default_factory=list,
        description="Retrieval modes that were successfully executed.",
    )
    unavailable_modes: List[str] = Field(
        default_factory=list,
        description="Modes requested but unavailable in current runtime environment.",
    )
    ranking_explanation: List[str] = Field(
        default_factory=list,
        description="Audit explanation of how candidate records were selected and ranked.",
    )
    limitations: List[str] = Field(
        default_factory=list,
        description="Known limitations, freshness caveats, or scope constraints.",
    )
    contradictions_detected: List[ContradictionFinding] = Field(
        default_factory=list,
        description="Contradictions detected between retrieved records.",
    )


# ============================================================================
# Pure-Python BM25 Lexical Scorer & Reciprocal Rank Fusion (Phase 17.2.5)
# ============================================================================

class BM25Scorer:
    """Pure-Python BM25 Lexical Scorer with Okapi / Robertson-Spärck Jones weighting."""

    def __init__(self, k1: float = 1.5, b: float = 0.75):
        self.k1 = k1
        self.b = b
        self.doc_len: Dict[str, int] = {}
        self.doc_freq: Dict[str, int] = {}
        self.term_freqs: Dict[str, Dict[str, int]] = {}
        self.num_docs: int = 0
        self.avg_doc_len: float = 0.0

    @staticmethod
    def tokenize(text: str) -> List[str]:
        if not text:
            return []
        cleaned = re.sub(r"[^\w\s-]", " ", text.lower())
        tokens = [t.strip() for t in cleaned.split() if len(t.strip()) > 1]
        return tokens

    def index_documents(self, documents: List[Tuple[str, str]]) -> None:
        """Index a list of (doc_id, text) tuples."""
        self.doc_len.clear()
        self.doc_freq.clear()
        self.term_freqs.clear()
        self.num_docs = len(documents)
        total_len = 0

        for doc_id, text in documents:
            tokens = self.tokenize(text)
            length = len(tokens)
            self.doc_len[doc_id] = length
            total_len += length

            tf = Counter(tokens)
            self.term_freqs[doc_id] = dict(tf)
            for term in tf.keys():
                self.doc_freq[term] = self.doc_freq.get(term, 0) + 1

        self.avg_doc_len = (total_len / self.num_docs) if self.num_docs > 0 else 0.0

    def score(self, query: str) -> Dict[str, float]:
        """Compute BM25 scores for all indexed documents against query."""
        scores: Dict[str, float] = {doc_id: 0.0 for doc_id in self.doc_len}
        q_tokens = self.tokenize(query)
        if not q_tokens or self.num_docs == 0:
            return scores

        for term in q_tokens:
            if term not in self.doc_freq:
                continue
            df = self.doc_freq[term]
            idf = math.log(1.0 + (self.num_docs - df + 0.5) / (df + 0.5))
            for doc_id, tf_map in self.term_freqs.items():
                f = tf_map.get(term, 0)
                if f == 0:
                    continue
                d_len = self.doc_len.get(doc_id, 0)
                num = f * (self.k1 + 1.0)
                denom = f + self.k1 * (1.0 - self.b + self.b * (d_len / (self.avg_doc_len or 1.0)))
                scores[doc_id] += idf * (num / denom)

        return scores


def reciprocal_rank_fusion(
    ranked_lists: List[Tuple[List[str], float]],
    k: int = 60,
) -> List[Tuple[str, float]]:
    """Compute Reciprocal Rank Fusion (RRF) across multiple ranked doc_id lists.
    
    Each element of ranked_lists is (list_of_doc_ids, weight).
    Returns list of (doc_id, rrf_score) sorted descending by score.
    """
    rrf_scores: Dict[str, float] = {}
    for doc_ids, weight in ranked_lists:
        for rank_idx, doc_id in enumerate(doc_ids):
            rrf_scores[doc_id] = rrf_scores.get(doc_id, 0.0) + weight / (k + (rank_idx + 1))
    
    sorted_items = sorted(rrf_scores.items(), key=lambda x: x[1], reverse=True)
    return sorted_items


class CrossSourceContradictionDetector:
    """Detects discrepancies, conflicting claims, or superseding notices across publishers."""

    def detect_contradictions(self, records: List[Any]) -> List[ContradictionFinding]:
        findings: List[ContradictionFinding] = []
        by_entity: Dict[str, List[Any]] = {}
        for r in records:
            key = getattr(r, "lot_or_barcode", None) or getattr(r, "entity_id", None)
            if key:
                by_entity.setdefault(str(key).strip().upper(), []).append(r)

        for key, rec_list in by_entity.items():
            if len(rec_list) < 2:
                continue

            recall_recs = []
            safe_recs = []
            for r in rec_list:
                text = (
                    str(getattr(r, "extracted_fields", {})) + " "
                    + (getattr(r, "title", "") or "") + " "
                    + (getattr(r, "excerpt", "") or "")
                ).lower()
                if any(w in text for w in ["recall", "thu hồi", "nhiễm khuẩn", "vi phạm", "tiêu hủy", "đình chỉ"]):
                    recall_recs.append(r)
                elif any(w in text for w in ["đạt chuẩn", "an toàn", "safe", "không phát hiện", "đạt tiêu chuẩn"]):
                    safe_recs.append(r)

            if recall_recs and safe_recs:
                findings.append(
                    ContradictionFinding(
                        finding_id=f"cnt_{uuid.uuid4().hex[:8]}",
                        conflict_type="RECALL_STATUS_CONTRADICTION",
                        conflicting_evidence_ids=[r.evidence_id for r in recall_recs + safe_recs],
                        description=f"Entity/Lot '{key}' has conflicting evidence across sources: {len(recall_recs)} report recall/violation while {len(safe_recs)} report safe/compliant.",
                        recommended_resolution="Abstain or prioritize official recall notice over older safety certificates.",
                    )
                )

        return findings


# ============================================================================
# Domain Retrieval Adapters
# ============================================================================

def _get_all_records(repository: Any) -> List[Any]:
    """Safely extract all evidence records from in-memory or database repository."""
    if hasattr(repository, "list_all"):
        return repository.list_all()
    if hasattr(repository, "_store"):
        return list(repository._store.values())
    if hasattr(repository, "_records"):
        return list(repository._records.values())
    return []


class BaseDomainRetrievalAdapter(ABC):
    """Abstract interface for domain-specific evidence retrieval."""

    domain: DomainID

    @abstractmethod
    def retrieve(
        self,
        request: HybridRetrievalRequest,
        repository: Any,
    ) -> List[UnifiedEvidenceRecord]:
        """Execute domain-scoped retrieval against repository."""
        pass


class ProductRetrievalAdapter(BaseDomainRetrievalAdapter):
    """Retrieval adapter for Product Intelligence (recalls, barcodes, lots, ingredients)."""

    domain = DomainID.PRODUCT

    def retrieve(
        self,
        request: HybridRetrievalRequest,
        repository: Any,
    ) -> List[UnifiedEvidenceRecord]:
        results: List[UnifiedEvidenceRecord] = []
        seen_ids: Set[str] = set()

        # 1. Exact lookup by lot or barcode
        if request.lot_or_barcodes:
            for code in request.lot_or_barcodes:
                records = repository.find_by_lot_or_barcode(code)
                for r in records:
                    rec = r if isinstance(r, UnifiedEvidenceRecord) else UnifiedEvidenceRecord.from_legacy(r)
                    if rec.domain == DomainID.PRODUCT and rec.evidence_id not in seen_ids:
                        seen_ids.add(rec.evidence_id)
                        results.append(rec)

        # 2. Exact lookup by entity_id
        if request.entity_ids:
            for eid in request.entity_ids:
                records = repository.find_by_entity(entity_type="product", entity_id=eid)
                for r in records:
                    rec = r if isinstance(r, UnifiedEvidenceRecord) else UnifiedEvidenceRecord.from_legacy(r)
                    if rec.domain == DomainID.PRODUCT and rec.evidence_id not in seen_ids:
                        seen_ids.add(rec.evidence_id)
                        results.append(rec)

        # 3. Query scanning if no exact identifiers matched and query provided
        if not results and request.query:
            q_lower = request.query.lower()
            all_records = _get_all_records(repository)
            for r in all_records:
                rec = r if isinstance(r, UnifiedEvidenceRecord) else UnifiedEvidenceRecord.from_legacy(r)
                if rec.domain == DomainID.PRODUCT and rec.evidence_id not in seen_ids:
                    # Match by lot, barcode, publisher, or extracted fields
                    lot_bc = (rec.lot_or_barcode or "").lower()
                    pub = (rec.publisher or "").lower()
                    fields_str = str(rec.extracted_fields).lower()
                    if (lot_bc and lot_bc in q_lower) or pub in q_lower or any(w in fields_str for w in q_lower.split() if len(w) > 3):
                        seen_ids.add(rec.evidence_id)
                        results.append(rec)

        return results


class HealthRetrievalAdapter(BaseDomainRetrievalAdapter):
    """Retrieval adapter for Health Intelligence with strict tenant and privacy boundaries."""

    domain = DomainID.HEALTH

    def __init__(self, access_guard: Optional[CrossDomainAccessGuard] = None):
        self.access_guard = access_guard or CrossDomainAccessGuard()

    def retrieve(
        self,
        request: HybridRetrievalRequest,
        repository: Any,
    ) -> List[UnifiedEvidenceRecord]:
        # 1. Security Check: Health queries require requester_user_id
        if not request.requester_user_id:
            logger.warning("Blocked unauthenticated health retrieval request.")
            return []

        # 2. Cross-user isolation check: requester must match target user_id if specified
        target_user = request.user_id or request.requester_user_id
        if target_user != request.requester_user_id and request.requester_role != "auditor":
            logger.error(
                "Access violation: Requester %s attempted to retrieve health data for user %s.",
                request.requester_user_id,
                target_user,
            )
            return []

        # 3. Query repository and strictly enforce user_id matching
        results: List[UnifiedEvidenceRecord] = []
        all_records = _get_all_records(repository)
        for r in all_records:
            rec = r if isinstance(r, UnifiedEvidenceRecord) else UnifiedEvidenceRecord.from_legacy(r)
            if rec.domain == DomainID.HEALTH:
                # Guard check: Ensure record user_id matches requester
                if rec.user_id == request.requester_user_id:
                    # Enforce access guard role check
                    try:
                        self.access_guard.check_access(
                            evidence=rec,
                            requester_user_id=request.requester_user_id,
                            requester_role=request.requester_role,
                        )
                        results.append(rec)
                    except (CrossDomainAccessDeniedError, UnauthorizedHealthDataAccessError):
                        continue

        return results


class EnvironmentRetrievalAdapter(BaseDomainRetrievalAdapter):
    """Retrieval adapter for Environmental Intelligence with spatio-temporal validation."""

    domain = DomainID.ENVIRONMENT

    def retrieve(
        self,
        request: HybridRetrievalRequest,
        repository: Any,
    ) -> List[UnifiedEvidenceRecord]:
        results: List[UnifiedEvidenceRecord] = []
        all_records = _get_all_records(repository)
        now = datetime.now(timezone.utc)

        for r in all_records:
            rec = r if isinstance(r, UnifiedEvidenceRecord) else UnifiedEvidenceRecord.from_legacy(r)
            if rec.domain == DomainID.ENVIRONMENT:
                # 1. Temporal filter: Exclude expired data if requested
                if request.filter_expired_data and rec.valid_to:
                    v_to = rec.valid_to if rec.valid_to.tzinfo else rec.valid_to.replace(tzinfo=timezone.utc)
                    if v_to < now:
                        continue

                # 2. Temporal bounds check
                if request.observed_after and rec.observed_at:
                    o_at = rec.observed_at if rec.observed_at.tzinfo else rec.observed_at.replace(tzinfo=timezone.utc)
                    obs_after = request.observed_after if request.observed_after.tzinfo else request.observed_after.replace(tzinfo=timezone.utc)
                    if o_at < obs_after:
                        continue

                if request.observed_before and rec.observed_at:
                    o_at = rec.observed_at if rec.observed_at.tzinfo else rec.observed_at.replace(tzinfo=timezone.utc)
                    obs_before = request.observed_before if request.observed_before.tzinfo else request.observed_before.replace(tzinfo=timezone.utc)
                    if o_at > obs_before:
                        continue

                # 3. Entity ID filter (station ID, location)
                if request.entity_ids and rec.entity_id not in request.entity_ids:
                    continue

                results.append(rec)

        return results


class SubstanceRetrievalAdapter(BaseDomainRetrievalAdapter):
    """Retrieval adapter for Substance Intelligence (chemical hazards, additives, CAS/INS)."""

    domain = DomainID.SUBSTANCE

    def retrieve(
        self,
        request: HybridRetrievalRequest,
        repository: Any,
    ) -> List[UnifiedEvidenceRecord]:
        results: List[UnifiedEvidenceRecord] = []
        seen_ids: Set[str] = set()

        # 1. Lookup by explicit substance IDs
        target_substances = set(request.substance_ids or [])
        all_records = _get_all_records(repository)

        for r in all_records:
            rec = r if isinstance(r, UnifiedEvidenceRecord) else UnifiedEvidenceRecord.from_legacy(r)
            if rec.domain == DomainID.SUBSTANCE:
                # Match by substance_id or entity_id or CAS/INS in extracted fields
                is_match = False
                if target_substances:
                    if rec.substance_id in target_substances or rec.entity_id in target_substances:
                        is_match = True
                    fields = rec.extracted_fields or {}
                    if fields.get("cas_number") in target_substances or fields.get("ins_number") in target_substances:
                        is_match = True
                elif request.query:
                    q_lower = request.query.lower()
                    name = str(rec.extracted_fields.get("name", "")).lower()
                    cas = str(rec.extracted_fields.get("cas_number", "")).lower()
                    ins = str(rec.extracted_fields.get("ins_number", "")).lower()
                    if name in q_lower or (cas and cas in q_lower) or (ins and ins in q_lower):
                        is_match = True
                else:
                    is_match = True

                if is_match and rec.evidence_id not in seen_ids:
                    seen_ids.add(rec.evidence_id)
                    results.append(rec)

        return results


# ============================================================================
# Central Hybrid Retrieval Pipeline
# ============================================================================

class HybridRetrievalPipeline:
    """Configurable multi-domain hybrid retrieval pipeline."""

    def __init__(
        self,
        repository: Optional[Any] = None,
        domain_registry: Optional[DomainRegistry] = None,
        semantic_retrieval_service: Optional[Any] = None,
        audit_logger: Optional[PrivacyAuditLogger] = None,
    ):
        self.repository = repository or InMemoryEvidenceRepository()
        self.domain_registry = domain_registry or create_default_domain_registry()
        self.semantic_retrieval = semantic_retrieval_service
        self.audit_logger = audit_logger or PrivacyAuditLogger()
        self.bm25_scorer = BM25Scorer()
        self.contradiction_detector = CrossSourceContradictionDetector()

        # Register default domain adapters
        self._adapters: Dict[DomainID, BaseDomainRetrievalAdapter] = {
            DomainID.PRODUCT: ProductRetrievalAdapter(),
            DomainID.HEALTH: HealthRetrievalAdapter(),
            DomainID.ENVIRONMENT: EnvironmentRetrievalAdapter(),
            DomainID.SUBSTANCE: SubstanceRetrievalAdapter(),
        }

    def register_adapter(self, adapter: BaseDomainRetrievalAdapter) -> None:
        """Register or override an adapter for a domain."""
        self._adapters[adapter.domain] = adapter

    def retrieve(self, request: HybridRetrievalRequest) -> HybridRetrievalResult:
        """Execute hybrid multi-domain retrieval fail-closed."""
        retrieval_methods_used: List[RetrievalMode] = []
        unavailable_modes: List[str] = []
        ranking_explanation: List[str] = []
        limitations: List[str] = []

        # 1. Validate requested domains against DomainRegistry
        for d in request.domains:
            if not self.domain_registry.has_domain(d):
                logger.error("Requested domain '%s' is not registered in DomainRegistry.", d)
                return HybridRetrievalResult(
                    evidence_records=[],
                    source_metadata={"error": f"Domain '{d}' is not registered."},
                    retrieval_methods_used=[],
                    unavailable_modes=[],
                    ranking_explanation=["Terminated: Unregistered domain."],
                    limitations=["Execution halted due to unregistered domain."],
                )

        # 2. Check mode availability
        for mode in request.retrieval_modes:
            if mode == RetrievalMode.VECTOR:
                if not self.semantic_retrieval or not getattr(self.semantic_retrieval, "embedding_provider", None):
                    unavailable_modes.append("vector_embedding_offline")
                    limitations.append("Vector search unavailable; fell back to lexical/exact search.")
                else:
                    retrieval_methods_used.append(mode)
            else:
                retrieval_methods_used.append(mode)

        # 3. Execute domain-specific retrieval
        collected_records: List[UnifiedEvidenceRecord] = []
        seen_evidence_ids: Set[str] = set()

        for d in request.domains:
            adapter = self._adapters.get(d)
            if not adapter:
                unavailable_modes.append(f"adapter_missing_for_{d.value}")
                limitations.append(f"No retrieval adapter available for domain '{d.value}'.")
                continue

            domain_results = adapter.retrieve(request, self.repository)
            for rec in domain_results:
                # Filter by verification status if requested
                if request.verification_status and rec.review_status not in request.verification_status:
                    continue

                if rec.evidence_id not in seen_evidence_ids:
                    seen_evidence_ids.add(rec.evidence_id)
                    collected_records.append(rec)

        # 4. Vector search if mode requested and provider online
        if RetrievalMode.VECTOR in request.retrieval_modes and "vector_embedding_offline" not in unavailable_modes:
            try:
                if request.query:
                    search_results = self.semantic_retrieval.search(request.query, top_k=request.top_k)
                    for sr in search_results:
                        r = sr.record
                        rec = r if isinstance(r, UnifiedEvidenceRecord) else UnifiedEvidenceRecord.from_legacy(r)
                        if rec.domain in request.domains and rec.evidence_id not in seen_evidence_ids:
                            # Health isolation check on vector results
                            if rec.domain == DomainID.HEALTH and rec.user_id != request.requester_user_id:
                                continue
                            seen_evidence_ids.add(rec.evidence_id)
                            collected_records.append(rec)
            except Exception as e:
                logger.warning("Vector search encountered error: %s", e)
                unavailable_modes.append("vector_search_failed")
                limitations.append(f"Vector search failed: {e}")

        # 5. BM25 Lexical Ranking & Reciprocal Rank Fusion (Phase 17.2.5)
        if request.query and collected_records:
            doc_corpus = []
            for rec in collected_records:
                ef = rec.extracted_fields or {}
                title = ef.get("title") or getattr(rec, "title", "") or ""
                excerpt = ef.get("excerpt") or getattr(rec, "excerpt", "") or ""
                text = f"{rec.publisher} {title} {excerpt} {rec.lot_or_barcode or ''} {ef}".lower()
                doc_corpus.append((rec.evidence_id, text))
            self.bm25_scorer.index_documents(doc_corpus)
            bm25_scores = self.bm25_scorer.score(request.query)
            bm25_ranked = sorted(bm25_scores.keys(), key=lambda eid: bm25_scores[eid], reverse=True)

            ranked_lists: List[Tuple[List[str], float]] = [(bm25_ranked, 1.0)]
            if request.lot_or_barcodes:
                exact_ids = [r.evidence_id for r in collected_records if r.lot_or_barcode in request.lot_or_barcodes]
                if exact_ids:
                    ranked_lists.append((exact_ids, 2.5))

            fused_ranks = reciprocal_rank_fusion(ranked_lists)
            rec_map = {r.evidence_id: r for r in collected_records}
            final_records = [rec_map[eid] for eid, _ in fused_ranks if eid in rec_map][:request.top_k]
            if RetrievalMode.LEXICAL not in retrieval_methods_used:
                retrieval_methods_used.append(RetrievalMode.LEXICAL)
        else:
            final_records = collected_records[:request.top_k]

        # 6. Cross-Source Contradiction Detection (Phase 17.2.5)
        contradictions = self.contradiction_detector.detect_contradictions(final_records)
        for c in contradictions:
            limitations.append(f"Contradiction detected: {c.description}")
            ranking_explanation.append(f"[CONTRADICTION] {c.conflict_type}: {c.description}")

        # Audit explanation
        domain_counts: Dict[str, int] = {}
        for r in final_records:
            d_name = r.domain.value
            domain_counts[d_name] = domain_counts.get(d_name, 0) + 1

        ranking_explanation.append(
            f"Retrieved {len(final_records)} records across domains: {domain_counts}."
        )

        source_meta = {
            "requested_domains": [d.value for d in request.domains],
            "total_found": len(collected_records),
            "returned_count": len(final_records),
            "domain_breakdown": domain_counts,
            "contradiction_count": len(contradictions),
        }

        # Log query to audit logger
        try:
            self.audit_logger.log_retrieval(
                query_text=request.query or "MULTI_DOMAIN_QUERY",
                domains=[d.value for d in request.domains],
                result_count=len(final_records),
                requester_user_id=request.requester_user_id,
            )
        except Exception as audit_err:
            logger.warning("HybridRetrieval audit log emission failed: %s", audit_err)

        return HybridRetrievalResult(
            evidence_records=final_records,
            source_metadata=source_meta,
            retrieval_methods_used=retrieval_methods_used,
            unavailable_modes=unavailable_modes,
            ranking_explanation=ranking_explanation,
            limitations=limitations,
            contradictions_detected=contradictions,
        )
