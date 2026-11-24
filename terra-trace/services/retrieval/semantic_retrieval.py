"""Production-Grade Semantic Retrieval Service for Terra AI (Phase 9F).

Bridges the pluggable text embedding layer with the authoritative evidence repository:
1. Generates query embeddings with dimension & model identity tracking.
2. Performs vector similarity nearest-neighbor search (via pgvector or in-memory cosine math).
3. Enforces strict separation between semantic similarity and evidence verification status:
   - High similarity NEVER promotes an unverified record to 'verified'.
   - Policy Gate remains the sole deterministic arbiter of answer publication.
4. Cryptographically records search queries to the Persistent Audit Ledger fail-closed.
"""

from __future__ import annotations

import logging
import math
import time
from typing import Any, Dict, List, Optional, Tuple

from packages.audit.privacy_logger import PrivacyAuditLogger
from packages.providers.embedding import (
    BaseEmbeddingProvider,
    EmbeddingDimensionMismatchError,
    EmbeddingProviderError,
    get_embedding_provider,
)
from packages.schemas.embedding import (
    EmbeddingInput,
    EmbeddingVector,
    SemanticSearchResult,
)
from packages.schemas.evidence import EvidenceRecord, ReviewStatus
from services.retrieval.repository_contract import (
    DatabaseConnectionError,
    InMemoryEvidenceRepository,
)

logger = logging.getLogger(__name__)


class SemanticRetrievalService:
    """Production semantic retrieval service unifying embedding generation and vector search."""

    def __init__(
        self,
        repository: Optional[Any] = None,
        embedding_provider: Optional[BaseEmbeddingProvider] = None,
        audit_logger: Optional[PrivacyAuditLogger] = None,
    ):
        self.repository = repository or InMemoryEvidenceRepository()
        self.embedding_provider = embedding_provider or get_embedding_provider()
        self.audit_logger = audit_logger or PrivacyAuditLogger()

    def index_evidence(
        self,
        record: EvidenceRecord,
        text_to_embed: Optional[str] = None,
        allow_overwrite: bool = False,
    ) -> EmbeddingVector:
        """Embed an evidence record and persist it alongside its vector in the repository."""
        # Derive text to embed if not explicitly provided
        if not text_to_embed:
            extracted_str = " ".join(f"{k}:{v}" for k, v in record.extracted_fields.items()) if record.extracted_fields else ""
            text_to_embed = f"{record.publisher} {record.lot_or_barcode or ''} {extracted_str}".strip()
            if not text_to_embed:
                text_to_embed = f"Evidence {record.evidence_id} from {record.publisher}"

        vector = self.embedding_provider.embed_text(text_to_embed)

        # Save record with vector embedding
        self.repository.save(
            record=record,
            embedding=vector.values,
            allow_overwrite=allow_overwrite,
        )

        return vector

    def search(
        self,
        query: str,
        top_k: int = 5,
        min_similarity: Optional[float] = None,
        request_id: Optional[str] = None,
        tenant_id: Optional[str] = None,
    ) -> List[SemanticSearchResult]:
        """Perform semantic nearest-neighbor search across stored evidence vectors.
        
        Guarantees:
        - Input query is strictly validated (non-empty, length bounded).
        - Vector search uses exact cosine metric (cosine_distance = 1.0 - cosine_similarity).
        - Results are enriched with model_id and mathematical similarity metrics.
        - Similarity search NEVER modifies or elevates review_status of matched evidence.
        - All search operations are cryptographically audited in PrivacyAuditLogger.
        """
        t0 = time.perf_counter()

        # 1. Validate query input using Pydantic contract
        validated_input = EmbeddingInput(text=query)
        clean_query = validated_input.text

        # 2. Generate Query Embedding
        query_vector = self.embedding_provider.embed_text(clean_query)

        # 3. Vector Similarity Search via Repository
        if not hasattr(self.repository, "search_by_vector"):
            raise DatabaseConnectionError(
                f"Configured repository ({type(self.repository).__name__}) does not support search_by_vector."
            )

        raw_matches: List[Tuple[EvidenceRecord, float]] = self.repository.search_by_vector(
            query_embedding=query_vector.values,
            top_k=top_k,
            tenant_id=tenant_id,
        )

        # 4. Enrich into SemanticSearchResult models
        results: List[SemanticSearchResult] = []
        for rec, dist in raw_matches:
            # Cosine distance in pgvector is [0.0, 2.0]
            # Cosine similarity is 1.0 - cosine_distance
            clamped_dist = max(0.0, min(2.0, float(dist)))
            similarity = round(1.0 - clamped_dist, 6)

            if min_similarity is not None and similarity < min_similarity:
                continue

            results.append(
                SemanticSearchResult(
                    evidence_record=rec,
                    cosine_distance=round(clamped_dist, 6),
                    similarity_score=similarity,
                    model_id=query_vector.model_id,
                )
            )

        latency_ms = (time.perf_counter() - t0) * 1000.0

        # 5. Audit Logging (Fail-Closed: if persistent storage fails, raises AuditPersistenceError)
        req_id = request_id or f"sem_ret_{int(time.time()*1000)}"
        self.audit_logger.record_event(
            request_id=req_id,
            component="semantic_retrieval",
            raw_text=f"Semantic search query executed ({len(results)} matches, model={query_vector.model_id})",
            metadata={
                "query_length": len(clean_query),
                "top_k": top_k,
                "matches_found": len(results),
                "model_id": query_vector.model_id,
                "dimension": query_vector.dimension,
                "latency_ms": round(latency_ms, 2),
                "matched_evidence_ids": [r.evidence_record.evidence_id for r in results],
            },
        )

        return results

