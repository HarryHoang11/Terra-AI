"""Secure, Pluggable Text Embedding Provider Adapter Framework for Terra AI (Phase 9F).

Provides:
1. BaseEmbeddingProvider: Abstract base class with bounded retries, exponential backoff,
   secret scrubbing, vector validation, and dimension enforcement.
2. Concrete Adapters:
   - MockEmbeddingProvider: Hermetic, deterministic offline provider for CI/CD and unit tests.
   - OpenAICompatibleEmbeddingProvider: Generic OpenAI-compatible REST API adapter (/embeddings).
   - GeminiEmbeddingProvider: Google AI Studio / Gemini REST embedding adapter.
   - DeterministicFallbackEmbeddingProvider: Rule-based fallback when external providers fail.
3. Dimension & Model Identity Governance: Strict validation ensuring vector dimensions match
   the PostgreSQL pgvector schema (vector(1536)) and preventing model mismatch.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
import hashlib
import json
import logging
import math
import os
import re
import struct
import time
from typing import Any, Dict, List, Optional

from packages.providers.llm import sanitize_provider_error
from packages.schemas.embedding import (
    EmbeddingBatchInput,
    EmbeddingInput,
    EmbeddingProviderStatus,
    EmbeddingResponse,
    EmbeddingUsage,
    EmbeddingVector,
)

logger = logging.getLogger(__name__)

# System-wide constraints
DEFAULT_EMBEDDING_DIMENSION = 1536
MAX_BATCH_SIZE = 128
MAX_TEXT_LENGTH = 16384


# ============================================================================
# Typed Exception Hierarchy
# ============================================================================

class EmbeddingProviderError(Exception):
    """Base exception for all embedding provider errors."""

    def __init__(
        self,
        message: str,
        provider_id: str = "unknown",
        model_id: str = "unknown",
        is_transient: bool = False,
        retry_after: Optional[float] = None,
        status_code: Optional[int] = None,
    ):
        sanitized_msg = sanitize_provider_error(message)
        super().__init__(sanitized_msg)
        self.message = sanitized_msg
        self.provider_id = provider_id
        self.model_id = model_id
        self.is_transient = is_transient
        self.retry_after = retry_after
        self.status_code = status_code


class EmbeddingConfigurationError(EmbeddingProviderError):
    """Raised when embedding provider credentials or configuration are missing."""
    pass


class EmbeddingAuthenticationError(EmbeddingProviderError):
    """Raised when authentication fails (HTTP 401/403). Non-transient; must not be retried."""
    pass


class EmbeddingTimeoutError(EmbeddingProviderError):
    """Raised when provider execution exceeds allowed duration. Transient."""

    def __init__(self, message: str, provider_id: str = "unknown", model_id: str = "unknown"):
        super().__init__(
            message=message,
            provider_id=provider_id,
            model_id=model_id,
            is_transient=True,
        )


class EmbeddingRateLimitError(EmbeddingProviderError):
    """Raised when provider rate limit is exceeded (HTTP 429). Transient."""

    def __init__(
        self,
        message: str,
        provider_id: str = "unknown",
        model_id: str = "unknown",
        retry_after: Optional[float] = None,
    ):
        super().__init__(
            message=message,
            provider_id=provider_id,
            model_id=model_id,
            is_transient=True,
            retry_after=retry_after,
            status_code=429,
        )


class EmbeddingInvalidRequestError(EmbeddingProviderError):
    """Raised when request payload or text violates bounds. Non-transient."""
    pass


class EmbeddingDimensionMismatchError(EmbeddingProviderError):
    """Raised when generated vector dimensionality does not match expected schema."""
    pass


class EmbeddingOutputValidationError(EmbeddingProviderError):
    """Raised when output is malformed, missing required fields, or contains NaN/Infinity."""
    pass


# ============================================================================
# Abstract Base Embedding Provider
# ============================================================================

class BaseEmbeddingProvider(ABC):
    """Abstract base class for all pluggable embedding provider adapters."""

    def __init__(
        self,
        default_model: str,
        dimension: int = DEFAULT_EMBEDDING_DIMENSION,
        timeout_seconds: float = 15.0,
        max_retries: int = 2,
    ):
        self.default_model = default_model
        self.dimension = dimension
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries

    @property
    @abstractmethod
    def provider_id(self) -> str:
        """Normalized unique identifier for the provider adapter."""
        pass

    @abstractmethod
    def is_configured(self) -> bool:
        """Return True if credentials and endpoint configuration are ready."""
        pass

    @abstractmethod
    def _execute_single_batch(
        self,
        texts: List[str],
        target_model: str,
        target_dimension: int,
    ) -> List[EmbeddingVector]:
        """Subclass implementation of single round-trip HTTP or in-memory batch invocation."""
        pass

    def get_status(self) -> EmbeddingProviderStatus:
        """Report provider health and configuration readiness."""
        return EmbeddingProviderStatus(
            provider_id=self.provider_id,
            is_configured=self.is_configured(),
            is_live=self.provider_id not in ("mock", "fallback"),
            model_id=self.default_model,
            dimension=self.dimension,
        )

    def embed_text(
        self,
        text: str,
        model_override: Optional[str] = None,
        dimension_override: Optional[int] = None,
        max_retries: Optional[int] = None,
    ) -> EmbeddingVector:
        """Embed a single text string into a normalized vector."""
        # Validate single input using Pydantic schema
        validated_input = EmbeddingInput(text=text)
        batch_result = self.embed_batch(
            texts=[validated_input.text],
            model_override=model_override,
            dimension_override=dimension_override,
            max_retries=max_retries,
        )
        if not batch_result:
            raise EmbeddingOutputValidationError(
                "Embedding provider returned empty vector list for single input.",
                provider_id=self.provider_id,
                model_id=model_override or self.default_model,
            )
        return batch_result[0]

    def embed_batch(
        self,
        texts: List[str],
        model_override: Optional[str] = None,
        dimension_override: Optional[int] = None,
        max_retries: Optional[int] = None,
    ) -> List[EmbeddingVector]:
        """Embed a batch of text strings with bounded retries, validation, and secret protection."""
        # 1. Validate batch payload using Pydantic schema
        validated_batch = EmbeddingBatchInput(texts=texts)
        clean_texts = validated_batch.texts

        target_model = model_override or self.default_model
        target_dimension = dimension_override or self.dimension
        allowed_retries = max_retries if max_retries is not None else self.max_retries

        last_error: Optional[Exception] = None

        for attempt in range(allowed_retries + 1):
            try:
                vectors = self._execute_single_batch(clean_texts, target_model, target_dimension)

                # 2. Strict Output Validation
                if len(vectors) != len(clean_texts):
                    raise EmbeddingOutputValidationError(
                        f"Expected {len(clean_texts)} vectors but provider returned {len(vectors)}.",
                        provider_id=self.provider_id,
                        model_id=target_model,
                    )

                for idx, vec in enumerate(vectors):
                    if len(vec.values) != target_dimension:
                        raise EmbeddingDimensionMismatchError(
                            f"Vector at index {idx} dimension ({len(vec.values)}) does not match "
                            f"target dimension ({target_dimension}).",
                            provider_id=self.provider_id,
                            model_id=target_model,
                        )
                    # Check NaN or Infinity
                    for val_idx, val in enumerate(vec.values):
                        if math.isnan(val) or math.isinf(val):
                            raise EmbeddingOutputValidationError(
                                f"Vector at index {idx} contains invalid value ({val}) at element {val_idx}.",
                                provider_id=self.provider_id,
                                model_id=target_model,
                            )

                return vectors

            except EmbeddingAuthenticationError:
                raise
            except EmbeddingInvalidRequestError:
                raise
            except EmbeddingDimensionMismatchError:
                raise
            except EmbeddingOutputValidationError:
                raise
            except EmbeddingConfigurationError:
                raise
            except (EmbeddingTimeoutError, EmbeddingRateLimitError) as transient_err:
                last_error = transient_err
                if attempt < allowed_retries:
                    backoff = transient_err.retry_after or min(0.5 * (2 ** attempt), 4.0)
                    logger.warning(
                        "Embedding transient error on %s/%s (attempt %d/%d): %s. Backing off %.2fs.",
                        self.provider_id,
                        target_model,
                        attempt + 1,
                        allowed_retries + 1,
                        transient_err.message,
                        backoff,
                    )
                    time.sleep(backoff)
                else:
                    break
            except Exception as unhandled:
                last_error = unhandled
                if attempt < allowed_retries:
                    backoff = min(0.5 * (2 ** attempt), 4.0)
                    logger.warning(
                        "Embedding unexpected exception on %s/%s (attempt %d/%d): %s. Backing off %.2fs.",
                        self.provider_id,
                        target_model,
                        attempt + 1,
                        allowed_retries + 1,
                        sanitize_provider_error(str(unhandled)),
                        backoff,
                    )
                    time.sleep(backoff)
                else:
                    break

        if isinstance(last_error, EmbeddingProviderError):
            raise last_error
        raise EmbeddingProviderError(
            f"Embedding provider '{self.provider_id}' failed after {allowed_retries + 1} attempts: {last_error}",
            provider_id=self.provider_id,
            model_id=target_model,
        )


# ============================================================================
# Hermetic Mock Embedding Provider
# ============================================================================

class MockEmbeddingProvider(BaseEmbeddingProvider):
    """Hermetic, offline mock provider for automated tests, benchmarks, and CI/CD.
    
    Generates deterministic, unit-normalized float vectors seeded from SHA-256 of input text.
    Identical texts yield identical vectors with cosine distance = 0.0.
    """

    def __init__(
        self,
        default_model: str = "mock-embed-v1",
        dimension: int = DEFAULT_EMBEDDING_DIMENSION,
        timeout_seconds: float = 5.0,
        max_retries: int = 2,
    ):
        super().__init__(
            default_model=default_model,
            dimension=dimension,
            timeout_seconds=timeout_seconds,
            max_retries=max_retries,
        )
        self.canned_vectors: List[List[float]] = []
        self.simulated_errors: List[Exception] = []
        self.call_history: List[List[str]] = []

    @property
    def provider_id(self) -> str:
        return "mock"

    def is_configured(self) -> bool:
        return True

    def register_canned_vector(self, vector: List[float]) -> None:
        """Enqueue a specific vector to be returned sequentially."""
        self.canned_vectors.append(vector)

    def register_simulated_error(self, exc: Exception) -> None:
        """Enqueue an exception to be raised on subsequent invocation."""
        self.simulated_errors.append(exc)

    def _execute_single_batch(
        self,
        texts: List[str],
        target_model: str,
        target_dimension: int,
    ) -> List[EmbeddingVector]:
        self.call_history.append(texts)

        # 1. Pop simulated error if queued
        if self.simulated_errors:
            err = self.simulated_errors.pop(0)
            raise err

        vectors: List[EmbeddingVector] = []
        for idx, text in enumerate(texts):
            # Check canned vectors
            if self.canned_vectors:
                raw_vec = self.canned_vectors.pop(0)
            else:
                raw_vec = self._generate_deterministic_vector(text, target_dimension)

            vectors.append(
                EmbeddingVector(
                    values=raw_vec,
                    dimension=len(raw_vec),
                    model_id=target_model,
                    index=idx,
                )
            )

        return vectors

    @staticmethod
    def _generate_deterministic_vector(text: str, dimension: int) -> List[float]:
        """Generate a deterministic unit-normalized vector from text hash."""
        # Derive repeatable pseudo-random seed from SHA-256
        seed_bytes = hashlib.sha256(text.encode("utf-8")).digest()
        seed_int = int.from_bytes(seed_bytes[:8], "big")

        # Linear Congruential Generator for deterministic sequence
        vec: List[float] = []
        state = seed_int
        for _ in range(dimension):
            state = (state * 6364136223846793005 + 1442695040888963407) & 0xFFFFFFFFFFFFFFFF
            # Map to [-1.0, 1.0]
            val = (state / 0xFFFFFFFFFFFFFFFF) * 2.0 - 1.0
            vec.append(val)

        # Normalize to unit L2 norm: sum(x_i^2) == 1.0
        norm = math.sqrt(sum(x * x for x in vec))
        if norm > 0:
            vec = [round(x / norm, 6) for x in vec]
        return vec


# ============================================================================
# OpenAI-Compatible REST Embedding Provider
# ============================================================================

class OpenAICompatibleEmbeddingProvider(BaseEmbeddingProvider):
    """Generic OpenAI-compatible REST API adapter for /embeddings.
    
    Compatible with OpenAI, Ollama, vLLM, and compatible endpoints.
    Configured via OPENAI_API_KEY / TERRA_OPENAI_API_KEY, OPENAI_BASE_URL,
    and OPENAI_EMBEDDING_MODEL.
    """

    DEFAULT_BASE_URL = "https://api.openai.com/v1"

    def __init__(
        self,
        api_key: Optional[str] = None,
        default_model: str = "text-embedding-3-small",
        dimension: int = DEFAULT_EMBEDDING_DIMENSION,
        base_url: Optional[str] = None,
        timeout_seconds: float = 15.0,
        max_retries: int = 2,
    ):
        super().__init__(
            default_model=default_model,
            dimension=dimension,
            timeout_seconds=timeout_seconds,
            max_retries=max_retries,
        )
        self._api_key = api_key or os.environ.get("OPENAI_API_KEY") or os.environ.get("TERRA_OPENAI_API_KEY")
        self.base_url = (base_url or os.environ.get("OPENAI_BASE_URL") or self.DEFAULT_BASE_URL).rstrip("/")

    @property
    def provider_id(self) -> str:
        return "openai_compatible"

    def is_configured(self) -> bool:
        if "localhost" in self.base_url or "127.0.0.1" in self.base_url:
            return True
        return bool(self._api_key and len(self._api_key.strip()) > 0)

    def _execute_single_batch(
        self,
        texts: List[str],
        target_model: str,
        target_dimension: int,
    ) -> List[EmbeddingVector]:
        if not self.is_configured():
            raise EmbeddingConfigurationError(
                "OpenAI-compatible embedding provider is not configured. Missing OPENAI_API_KEY.",
                provider_id=self.provider_id,
                model_id=target_model,
            )

        import requests

        url = f"{self.base_url}/embeddings"
        headers = {"Content-Type": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"

        body: Dict[str, Any] = {
            "model": target_model,
            "input": texts,
            "dimensions": target_dimension,
        }

        try:
            resp = requests.post(url, headers=headers, json=body, timeout=self.timeout_seconds)
        except requests.Timeout as timeout_err:
            raise EmbeddingTimeoutError(
                f"OpenAI embedding request timed out after {self.timeout_seconds}s.",
                provider_id=self.provider_id,
                model_id=target_model,
            ) from timeout_err
        except requests.RequestException as req_err:
            raise EmbeddingProviderError(
                f"OpenAI embedding network connection error: {req_err}",
                provider_id=self.provider_id,
                model_id=target_model,
                is_transient=True,
            ) from req_err

        if resp.status_code in (401, 403):
            raise EmbeddingAuthenticationError(
                f"OpenAI embedding authentication failed (HTTP {resp.status_code}). Check API credentials.",
                provider_id=self.provider_id,
                model_id=target_model,
                status_code=resp.status_code,
            )
        elif resp.status_code == 429:
            retry_after = None
            retry_header = resp.headers.get("Retry-After")
            if retry_header and retry_header.isdigit():
                retry_after = float(retry_header)
            raise EmbeddingRateLimitError(
                "OpenAI embedding rate limit reached (HTTP 429).",
                provider_id=self.provider_id,
                model_id=target_model,
                retry_after=retry_after,
            )
        elif resp.status_code == 400:
            raise EmbeddingInvalidRequestError(
                f"OpenAI embedding rejected request payload (HTTP 400): {resp.text[:200]}",
                provider_id=self.provider_id,
                model_id=target_model,
                status_code=400,
            )
        elif resp.status_code >= 500:
            raise EmbeddingProviderError(
                f"OpenAI embedding server error (HTTP {resp.status_code}).",
                provider_id=self.provider_id,
                model_id=target_model,
                is_transient=True,
                status_code=resp.status_code,
            )
        elif resp.status_code != 200:
            raise EmbeddingProviderError(
                f"OpenAI embedding unexpected HTTP {resp.status_code}: {resp.text[:200]}",
                provider_id=self.provider_id,
                model_id=target_model,
                status_code=resp.status_code,
            )

        data = resp.json()
        raw_data = data.get("data", [])
        if not raw_data:
            raise EmbeddingOutputValidationError(
                "OpenAI embedding response missing 'data' list.",
                provider_id=self.provider_id,
                model_id=target_model,
            )

        # Sort by index to maintain batch alignment
        sorted_items = sorted(raw_data, key=lambda item: item.get("index", 0))
        vectors: List[EmbeddingVector] = []
        for item in sorted_items:
            embedding_values = item.get("embedding", [])
            vectors.append(
                EmbeddingVector(
                    values=embedding_values,
                    dimension=len(embedding_values),
                    model_id=target_model,
                    index=item.get("index", len(vectors)),
                )
            )

        return vectors


# ============================================================================
# Google Gemini REST Embedding Provider
# ============================================================================

class GeminiEmbeddingProvider(BaseEmbeddingProvider):
    """Google Gemini REST embedding API adapter using standard HTTP transport.
    
    Calls models/text-embedding-004:batchEmbedContents.
    Configured via GEMINI_API_KEY / TERRA_GEMINI_API_KEY.
    """

    DEFAULT_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"

    def __init__(
        self,
        api_key: Optional[str] = None,
        default_model: str = "text-embedding-004",
        dimension: int = DEFAULT_EMBEDDING_DIMENSION,
        base_url: Optional[str] = None,
        timeout_seconds: float = 15.0,
        max_retries: int = 2,
    ):
        super().__init__(
            default_model=default_model,
            dimension=dimension,
            timeout_seconds=timeout_seconds,
            max_retries=max_retries,
        )
        self._api_key = api_key or os.environ.get("GEMINI_API_KEY") or os.environ.get("TERRA_GEMINI_API_KEY")
        self.base_url = (base_url or os.environ.get("GEMINI_BASE_URL") or self.DEFAULT_BASE_URL).rstrip("/")

    @property
    def provider_id(self) -> str:
        return "gemini"

    def is_configured(self) -> bool:
        return bool(self._api_key and len(self._api_key.strip()) > 0)

    def _execute_single_batch(
        self,
        texts: List[str],
        target_model: str,
        target_dimension: int,
    ) -> List[EmbeddingVector]:
        if not self.is_configured():
            raise EmbeddingConfigurationError(
                "Gemini embedding provider is not configured. Missing GEMINI_API_KEY or TERRA_GEMINI_API_KEY.",
                provider_id=self.provider_id,
                model_id=target_model,
            )

        import requests

        url = f"{self.base_url}/models/{target_model}:batchEmbedContents"
        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": self._api_key,
        }

        # Build requests list for batchEmbedContents
        req_list = []
        for t in texts:
            entry: Dict[str, Any] = {
                "model": f"models/{target_model}",
                "content": {"parts": [{"text": t}]},
                "outputDimensionality": target_dimension,
            }
            req_list.append(entry)

        body = {"requests": req_list}

        try:
            resp = requests.post(url, headers=headers, json=body, timeout=self.timeout_seconds)
        except requests.Timeout as timeout_err:
            raise EmbeddingTimeoutError(
                f"Gemini embedding request timed out after {self.timeout_seconds}s.",
                provider_id=self.provider_id,
                model_id=target_model,
            ) from timeout_err
        except requests.RequestException as req_err:
            raise EmbeddingProviderError(
                f"Gemini embedding network connection error: {req_err}",
                provider_id=self.provider_id,
                model_id=target_model,
                is_transient=True,
            ) from req_err

        if resp.status_code in (401, 403):
            raise EmbeddingAuthenticationError(
                f"Gemini embedding authentication failed (HTTP {resp.status_code}). Check API credentials.",
                provider_id=self.provider_id,
                model_id=target_model,
                status_code=resp.status_code,
            )
        elif resp.status_code == 429:
            retry_after = None
            retry_header = resp.headers.get("Retry-After")
            if retry_header and retry_header.isdigit():
                retry_after = float(retry_header)
            raise EmbeddingRateLimitError(
                "Gemini embedding rate limit exceeded (HTTP 429).",
                provider_id=self.provider_id,
                model_id=target_model,
                retry_after=retry_after,
            )
        elif resp.status_code == 400:
            raise EmbeddingInvalidRequestError(
                f"Gemini embedding rejected request payload (HTTP 400): {resp.text[:200]}",
                provider_id=self.provider_id,
                model_id=target_model,
                status_code=400,
            )
        elif resp.status_code >= 500:
            raise EmbeddingProviderError(
                f"Gemini embedding server error (HTTP {resp.status_code}).",
                provider_id=self.provider_id,
                model_id=target_model,
                is_transient=True,
                status_code=resp.status_code,
            )
        elif resp.status_code != 200:
            raise EmbeddingProviderError(
                f"Gemini embedding unexpected HTTP {resp.status_code}: {resp.text[:200]}",
                provider_id=self.provider_id,
                model_id=target_model,
                status_code=resp.status_code,
            )

        data = resp.json()
        embeddings = data.get("embeddings", [])
        if not embeddings:
            raise EmbeddingOutputValidationError(
                "Gemini embedding response missing 'embeddings' array.",
                provider_id=self.provider_id,
                model_id=target_model,
            )

        vectors: List[EmbeddingVector] = []
        for idx, emb_entry in enumerate(embeddings):
            values = emb_entry.get("values", [])
            vectors.append(
                EmbeddingVector(
                    values=values,
                    dimension=len(values),
                    model_id=target_model,
                    index=idx,
                )
            )

        return vectors


# ============================================================================
# Deterministic Fallback Embedding Provider
# ============================================================================

class DeterministicFallbackEmbeddingProvider(BaseEmbeddingProvider):
    """Guaranteed deterministic fallback provider returning rule-based unit vectors.
    
    Used when external providers are offline, unauthenticated, or unconfigured.
    Guarantees zero unhandled crashes while ensuring vector mathematical consistency.
    """

    def __init__(
        self,
        default_model: str = "deterministic-fallback-v1",
        dimension: int = DEFAULT_EMBEDDING_DIMENSION,
    ):
        super().__init__(
            default_model=default_model,
            dimension=dimension,
            timeout_seconds=1.0,
            max_retries=0,
        )

    @property
    def provider_id(self) -> str:
        return "fallback"

    def is_configured(self) -> bool:
        return True

    def _execute_single_batch(
        self,
        texts: List[str],
        target_model: str,
        target_dimension: int,
    ) -> List[EmbeddingVector]:
        vectors: List[EmbeddingVector] = []
        for idx, t in enumerate(texts):
            vec = MockEmbeddingProvider._generate_deterministic_vector(t, target_dimension)
            vectors.append(
                EmbeddingVector(
                    values=vec,
                    dimension=len(vec),
                    model_id=target_model,
                    index=idx,
                )
            )
        return vectors


# ============================================================================
# Provider Factory Function
# ============================================================================

def get_embedding_provider(
    provider_name: Optional[str] = None,
    dimension: int = DEFAULT_EMBEDDING_DIMENSION,
    **kwargs,
) -> BaseEmbeddingProvider:
    """Instantiate and return an embedding provider based on name or environment variable."""
    chosen = (provider_name or os.environ.get("TERRA_EMBEDDING_PROVIDER") or "mock").strip().lower()

    if chosen in ("mock", "fake", "test"):
        return MockEmbeddingProvider(dimension=dimension, **kwargs)
    elif chosen in ("openai", "openai_compatible", "ollama", "vllm"):
        return OpenAICompatibleEmbeddingProvider(dimension=dimension, **kwargs)
    elif chosen in ("gemini", "google"):
        return GeminiEmbeddingProvider(dimension=dimension, **kwargs)
    elif chosen in ("fallback", "deterministic"):
        return DeterministicFallbackEmbeddingProvider(dimension=dimension, **kwargs)
    else:
        logger.warning("Unrecognized embedding provider '%s'. Falling back to MockEmbeddingProvider.", chosen)
        return MockEmbeddingProvider(dimension=dimension, **kwargs)
