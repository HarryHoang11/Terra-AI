"""Pydantic Schema Contracts for Semantic Retrieval Evaluation & Benchmark (Phase 9H / Phase 9I).

Enforces:
1. Strict schema boundaries with extra="forbid".
2. Multi-tier evaluation metrics:
   - Precision@K
   - Recall@K
   - Mean Reciprocal Rank (MRR)
   - Zero-result and zero-ground-truth tracking
   - Intentional negative query evaluation
3. Strict ground-truth governance & auditability:
   - Explicit review_status ('draft', 'in_review', 'approved', 'rejected')
   - Domain expert attribution (approved_by, annotated_at, provenance)
   - Corpus identification (corpus_id) and document existence verification
4. Strict decoupling of ranking quality from evidence verification status:
   - High similarity NEVER promotes an unverified (RAW) record to VERIFIED.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class RetrievalQueryAnnotation(BaseModel):
    """Ground truth annotation for an individual retrieval evaluation query."""
    model_config = ConfigDict(extra="forbid")

    query_id: str = Field(..., description="Unique alphanumeric identifier (e.g. 'Q-001').")
    query_text: str = Field(..., description="Query string in UTF-8 NFC.")
    relevant_document_ids: List[str] = Field(
        default_factory=list,
        description="Authoritative document/evidence IDs deemed relevant by domain experts.",
    )
    relevant_evidence_ids: Optional[List[str]] = Field(
        default=None,
        description="Deprecated alias for relevant_document_ids (maintained for backwards compatibility).",
    )
    corpus_id: Optional[str] = Field(
        default="default_evidence_corpus",
        description="Target corpus or reference document collection identifier.",
    )
    annotation_version: str = Field(
        default="1.0",
        description="Annotation schema/benchmark version.",
    )
    review_status: str = Field(
        default="draft",
        description="Review status: 'draft', 'in_review', 'approved', 'rejected'.",
    )
    approved_by: Optional[str] = Field(
        default=None,
        description="Identifier of domain expert or authority who approved this ground-truth annotation.",
    )
    annotated_at: Optional[str] = Field(
        default=None,
        description="ISO-8601 UTC timestamp when the ground truth was recorded.",
    )
    provenance: Optional[str] = Field(
        default="Human Expert Manual Curation",
        description="Source or methodology of annotation (e.g. domain expert manual review).",
    )
    allow_negative_query: bool = Field(
        default=False,
        description="If True, query is an intentional negative test case where 0 documents should match.",
    )
    intent_category: Optional[str] = Field(
        default="general",
        description="Query intent: 'lot_lookup', 'ingredient', 'expiry', 'safety', 'certification'.",
    )
    description: Optional[str] = Field(
        default=None,
        description="Contextual explanation of query relevance criteria.",
    )
    is_synthetic: bool = Field(
        default=False,
        description="True if query or relevance judgements are synthetic/simulated.",
    )

    @model_validator(mode="before")
    @classmethod
    def sync_document_ids(cls, data: Any) -> Any:
        if isinstance(data, dict):
            has_doc_ids = "relevant_document_ids" in data and bool(data.get("relevant_document_ids"))
            has_ev_ids = "relevant_evidence_ids" in data and bool(data.get("relevant_evidence_ids"))
            if has_ev_ids and not has_doc_ids:
                data["relevant_document_ids"] = list(data["relevant_evidence_ids"])
            elif has_doc_ids and not has_ev_ids:
                data["relevant_evidence_ids"] = list(data["relevant_document_ids"])
        return data

    @field_validator("query_id")
    @classmethod
    def validate_query_id(cls, v: str) -> str:
        clean = v.strip()
        if not clean:
            raise ValueError("query_id cannot be empty.")
        return clean

    @field_validator("query_text")
    @classmethod
    def validate_query_text(cls, v: str) -> str:
        clean = v.strip()
        if not clean:
            raise ValueError("query_text cannot be empty.")
        return clean

    @field_validator("review_status")
    @classmethod
    def validate_review_status(cls, v: str) -> str:
        clean = v.strip().lower()
        allowed = {"draft", "in_review", "approved", "rejected"}
        if clean not in allowed:
            raise ValueError(f"Invalid review_status '{v}'. Allowed: {sorted(allowed)}")
        return clean

    @model_validator(mode="after")
    def validate_approval_governance(self) -> "RetrievalQueryAnnotation":
        if self.review_status == "approved" and not (self.approved_by and self.approved_by.strip()):
            raise ValueError("Ground-truth queries with review_status='approved' must declare non-empty 'approved_by'.")
        return self

    @property
    def target_document_ids(self) -> List[str]:
        return self.relevant_document_ids or self.relevant_evidence_ids or []


class RetrievalBenchmarkManifest(BaseModel):
    """Benchmark dataset container for retrieval evaluation."""
    model_config = ConfigDict(extra="forbid")

    dataset_version: str = Field(default="1.0", description="Benchmark version.")
    description: str = Field(..., description="Scope and provenance description.")
    corpus_id: Optional[str] = Field(
        default="default_evidence_corpus",
        description="Target corpus or reference document collection identifier.",
    )
    is_synthetic: bool = Field(
        default=False,
        description="True if benchmark contains simulated queries or synthetic targets.",
    )
    queries: List[RetrievalQueryAnnotation] = Field(
        default_factory=list,
        description="List of benchmark query annotations.",
    )

    @field_validator("queries")
    @classmethod
    def validate_unique_query_ids(
        cls, queries: List[RetrievalQueryAnnotation]
    ) -> List[RetrievalQueryAnnotation]:
        seen = set()
        for q in queries:
            if q.query_id in seen:
                raise ValueError(f"Duplicate query_id '{q.query_id}' in retrieval manifest.")
            seen.add(q.query_id)
        return queries


class RetrievalQueryMetricResult(BaseModel):
    """Evaluation metrics for a single query."""
    model_config = ConfigDict(extra="forbid")

    query_id: str = Field(..., description="Query ID.")
    query_text: str = Field(..., description="Query text.")
    retrieved_evidence_ids: List[str] = Field(default_factory=list, description="IDs of retrieved evidence.")
    relevant_evidence_ids: List[str] = Field(default_factory=list, description="IDs of relevant ground truth.")
    relevant_document_ids: List[str] = Field(default_factory=list, description="IDs of relevant ground truth (alias).")
    precision_at_k: Dict[int, float] = Field(default_factory=dict, description="Precision@K mapping.")
    recall_at_k: Dict[int, float] = Field(default_factory=dict, description="Recall@K mapping.")
    reciprocal_rank: float = Field(default=0.0, ge=0.0, le=1.0, description="Reciprocal rank (1/rank).")
    has_results: bool = Field(default=False, description="True if retrieval returned at least 1 result.")
    has_ground_truth: bool = Field(default=False, description="True if query has non-empty ground truth.")
    is_negative_query: bool = Field(default=False, description="True if evaluated as intentional negative query.")
    review_status: str = Field(default="approved", description="Review status of query annotation.")
    unverified_count: int = Field(default=0, description="Number of retrieved records with review_status=RAW.")
    verified_count: int = Field(default=0, description="Number of retrieved records with review_status=VERIFIED.")
    latency_ms: float = Field(default=0.0, description="Query execution latency in milliseconds.")
    missing_corpus_docs: List[str] = Field(default_factory=list, description="Target document IDs missing from corpus.")

    @model_validator(mode="before")
    @classmethod
    def sync_metrics_doc_ids(cls, data: Any) -> Any:
        if isinstance(data, dict):
            if "relevant_evidence_ids" in data and not data.get("relevant_document_ids"):
                data["relevant_document_ids"] = list(data["relevant_evidence_ids"])
            elif "relevant_document_ids" in data and not data.get("relevant_evidence_ids"):
                data["relevant_evidence_ids"] = list(data["relevant_document_ids"])
        return data


class RetrievalEvaluationReport(BaseModel):
    """Aggregate report evaluating semantic retrieval quality and safety invariants."""
    model_config = ConfigDict(extra="forbid")

    evaluation_state: str = Field(
        default="EVALUATED",
        description="State: 'EVALUATED', 'NO_GROUND_TRUTH', 'NO_APPROVED_GROUND_TRUTH', 'NO_CORPUS', 'BLOCKED'.",
    )
    is_blocked: bool = Field(default=False, description="True if evaluation was blocked.")
    block_reason: Optional[str] = Field(default=None, description="Diagnostic explanation if blocked.")
    total_queries: int = Field(default=0, description="Total queries in benchmark.")
    evaluated_queries: int = Field(default=0, description="Number of queries successfully evaluated.")
    approved_queries_evaluated: int = Field(
        default=0,
        description="Number of approved queries included in metric calculations.",
    )
    skipped_queries_count: int = Field(
        default=0,
        description="Number of queries skipped during evaluation.",
    )
    skipped_queries: List[Dict[str, str]] = Field(
        default_factory=list,
        description="List of skipped query IDs and diagnostic reasons.",
    )
    queries_with_missing_corpus_docs: List[Dict[str, Any]] = Field(
        default_factory=list,
        description="Queries targeting document IDs that do not exist in the active repository.",
    )
    queries_with_no_results: int = Field(default=0, description="Queries that returned 0 results.")
    queries_with_no_ground_truth: int = Field(default=0, description="Queries with empty relevance annotations (excluding negative queries).")
    negative_queries_count: int = Field(default=0, description="Number of intentional negative queries evaluated.")
    k_values: List[int] = Field(default_factory=lambda: [1, 3, 5], description="Cutoff thresholds evaluated.")
    mean_precision_at_k: Dict[int, float] = Field(default_factory=dict, description="Macro-averaged Precision@K.")
    mean_recall_at_k: Dict[int, float] = Field(default_factory=dict, description="Macro-averaged Recall@K.")
    mean_reciprocal_rank: Optional[float] = Field(default=None, description="Mean Reciprocal Rank (MRR).")
    corpus_size: int = Field(default=0, description="Total evidence records in repository.")
    model_id: Optional[str] = Field(default=None, description="Embedding model identifier used.")
    per_query_results: List[RetrievalQueryMetricResult] = Field(
        default_factory=list,
        description="Detailed sample breakdown.",
    )
    safety_invariants_preserved: bool = Field(
        default=True,
        description="True if all retrieved RAW records retained RAW status without unauthorized elevation.",
    )
