"""Standard Text Embedding & Semantic Retrieval Schemas for Terra AI (terra-trace).

Defines strict Pydantic v2 data models for embedding inputs, normalized vectors,
batch requests, telemetry, and semantic search result structures.
Enforces extra='forbid' to eliminate schema drift and unrecognized fields.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator

from packages.schemas.evidence import EvidenceRecord


class EmbeddingInput(BaseModel):
    """Input payload for single text embedding."""
    model_config = ConfigDict(extra="forbid")

    text: str = Field(..., min_length=1, max_length=16384, description="Text string to embed.")

    @field_validator("text")
    @classmethod
    def validate_non_whitespace(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("Embedding text cannot be empty or pure whitespace.")
        return v.strip()


class EmbeddingBatchInput(BaseModel):
    """Input payload for batch text embedding."""
    model_config = ConfigDict(extra="forbid")

    texts: List[str] = Field(..., min_length=1, max_length=128, description="Batch of text strings to embed.")

    @field_validator("texts")
    @classmethod
    def validate_batch_texts(cls, v: List[str]) -> List[str]:
        if not v:
            raise ValueError("Batch cannot be empty.")
        cleaned = []
        for idx, t in enumerate(v):
            if not isinstance(t, str) or not t.strip():
                raise ValueError(f"Text at index {idx} cannot be empty or pure whitespace.")
            if len(t) > 16384:
                raise ValueError(f"Text at index {idx} exceeds maximum length (16384 characters).")
            cleaned.append(t.strip())
        return cleaned


class EmbeddingVector(BaseModel):
    """Normalized embedding vector output with mathematical validation and model tracking."""
    model_config = ConfigDict(extra="forbid")

    values: List[float] = Field(..., min_length=1, description="Floating-point vector elements.")
    dimension: int = Field(..., ge=1, le=8192, description="Declared dimensionality of the vector.")
    model_id: str = Field(..., min_length=1, max_length=128, description="Embedding model identifier.")
    index: int = Field(default=0, ge=0, description="Position index within a batch request.")

    @field_validator("values")
    @classmethod
    def validate_vector_values(cls, v: List[float]) -> List[float]:
        for idx, val in enumerate(v):
            if math.isnan(val) or math.isinf(val):
                raise ValueError(f"Vector contains invalid float value ({val}) at index {idx}.")
        return v

    def model_post_init(self, __context: Any) -> None:
        if len(self.values) != self.dimension:
            raise ValueError(
                f"Vector length ({len(self.values)}) does not match declared dimension ({self.dimension})."
            )


class EmbeddingUsage(BaseModel):
    """Token consumption telemetry reported by provider or estimated locally."""
    model_config = ConfigDict(extra="forbid")

    prompt_tokens: int = Field(default=0, ge=0, description="Tokens consumed in prompt context.")
    total_tokens: int = Field(default=0, ge=0, description="Total tokens consumed in the invocation.")


class EmbeddingResponse(BaseModel):
    """Validated response envelope returned by an embedding provider."""
    model_config = ConfigDict(extra="forbid")

    vectors: List[EmbeddingVector] = Field(..., min_length=1, description="List of generated embedding vectors.")
    model_id: str = Field(..., description="Target embedding model identifier.")
    provider_id: str = Field(..., description="Normalized provider identifier (e.g. 'mock', 'openai').")
    dimension: int = Field(..., ge=1, description="Vector dimensionality.")
    usage: EmbeddingUsage = Field(default_factory=EmbeddingUsage, description="Token usage telemetry.")
    latency_ms: float = Field(ge=0.0, description="Round-trip invocation latency in milliseconds.")
    fallback_applied: bool = Field(default=False, description="Flag indicating if a deterministic fallback was used.")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Operational metadata.")


class EmbeddingProviderStatus(BaseModel):
    """Health and configuration status of an embedding provider adapter."""
    model_config = ConfigDict(extra="forbid")

    provider_id: str
    is_configured: bool
    is_live: bool
    model_id: str
    dimension: int
    last_error: Optional[str] = None


class SemanticSearchResult(BaseModel):
    """Enriched search result pairing an authoritative evidence record with vector distance metrics."""
    model_config = ConfigDict(extra="forbid")

    evidence_record: EvidenceRecord = Field(..., description="The matched evidence record from repository.")
    cosine_distance: float = Field(ge=0.0, le=2.0, description="Cosine distance metric (0.0 = identical, 2.0 = opposite).")
    similarity_score: float = Field(ge=-1.0, le=1.0, description="Cosine similarity score (1.0 = identical, -1.0 = opposite).")
    model_id: str = Field(..., description="Embedding model identifier used for comparison.")

