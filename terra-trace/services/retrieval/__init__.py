"""Retrieval services package for Terra AI."""

from services.retrieval.repository_contract import (
    InMemoryEvidenceRepository,
    PostgresEvidenceRepository,
    EvidenceRepositoryError,
    DatabaseConnectionError,
    EvidenceOverwriteError,
    EvidenceConflictError,
)
from services.retrieval.semantic_retrieval import SemanticRetrievalService
from services.retrieval.evaluator import (
    SemanticRetrievalEvaluator,
    compute_precision_at_k,
    compute_recall_at_k,
    compute_reciprocal_rank,
)
from services.retrieval.hybrid_retrieval import (
    RetrievalMode,
    HybridRetrievalRequest,
    HybridRetrievalResult,
    BaseDomainRetrievalAdapter,
    ProductRetrievalAdapter,
    HealthRetrievalAdapter,
    EnvironmentRetrievalAdapter,
    SubstanceRetrievalAdapter,
    HybridRetrievalPipeline,
)

__all__ = [
    "InMemoryEvidenceRepository",
    "PostgresEvidenceRepository",
    "EvidenceRepositoryError",
    "DatabaseConnectionError",
    "EvidenceOverwriteError",
    "EvidenceConflictError",
    "SemanticRetrievalService",
    "SemanticRetrievalEvaluator",
    "compute_precision_at_k",
    "compute_recall_at_k",
    "compute_reciprocal_rank",
    "RetrievalMode",
    "HybridRetrievalRequest",
    "HybridRetrievalResult",
    "BaseDomainRetrievalAdapter",
    "ProductRetrievalAdapter",
    "HealthRetrievalAdapter",
    "EnvironmentRetrievalAdapter",
    "SubstanceRetrievalAdapter",
    "HybridRetrievalPipeline",
]

