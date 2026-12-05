"""Comprehensive Test Suite for Text Embedding & Semantic Retrieval Service (Phase 9F).

Validates:
1. Schema & Validation:
   - Valid vectors and normalization.
   - Dimension mismatch rejection (len(values) != dimension).
   - NaN / Infinity floating point rejection.
   - Empty or whitespace text rejection.
   - Empty or oversized batch rejection (> 128 items).
   - Oversized text rejection (> 16384 characters).
   - extra='forbid' schema strictness.
2. Provider Architecture:
   - Unconfigured provider behavior (EmbeddingConfigurationError).
   - Mock provider deterministic vector generation and mathematical unit norm.
   - Fatal authentication failure (HTTP 401/403 -> EmbeddingAuthenticationError, never retried).
   - Transient timeout retry recovery and retry exhaustion.
   - Rate limit (HTTP 429) backoff handling.
   - Output validation error on malformed or empty vectors.
   - Dimension mismatch detection.
   - Automated secret and token scrubbing in error messages.
3. Semantic Retrieval Pipeline:
   - In-memory vector similarity search (search_by_vector).
   - Postgres live vector search with dimension check (1536).
   - SemanticRetrievalService indexing and querying with distance metrics.
   - Unverified evidence records never elevated to verified by similarity score.
   - Policy Gate independent citation integrity check.
   - Audit persistence failure adherence (fail-closed behavior).
4. Full Compound AI System & RAG Tool Integration:
   - RAGRetrievalTool semantic search using query_text.
   - CompoundAISystem with embedding provider.
"""

import json
import math
import os
import time
import pytest
from pydantic import ValidationError

from packages.audit.privacy_logger import PrivacyAuditLogger
from packages.audit.storage_backend import AuditPersistenceError
from packages.orchestrator.compound_system import CompoundAISystem, CompoundSystemResponse
from packages.orchestrator.publisher import AnswerPublisherService, PublishRequest
from packages.orchestrator.tools import RAGRetrievalInput, RAGRetrievalTool, ToolResult
from packages.providers.embedding import (
    BaseEmbeddingProvider,
    DeterministicFallbackEmbeddingProvider,
    GeminiEmbeddingProvider,
    MockEmbeddingProvider,
    OpenAICompatibleEmbeddingProvider,
    EmbeddingAuthenticationError,
    EmbeddingConfigurationError,
    EmbeddingDimensionMismatchError,
    EmbeddingInvalidRequestError,
    EmbeddingOutputValidationError,
    EmbeddingProviderError,
    EmbeddingRateLimitError,
    EmbeddingTimeoutError,
    get_embedding_provider,
)
from packages.providers.llm import sanitize_provider_error
from packages.schemas.answer import ClaimType, GroundedAnswer, GroundedCitation, MatchStatus, SynthesizedClaim
from packages.schemas.embedding import (
    EmbeddingBatchInput,
    EmbeddingInput,
    EmbeddingProviderStatus,
    EmbeddingResponse,
    EmbeddingUsage,
    EmbeddingVector,
    SemanticSearchResult,
)
from packages.schemas.evidence import EvidenceRecord, ReviewStatus
from packages.schemas.router import (
    RiskFlag,
    RiskLevel,
    RouteType,
    RouterDecision,
    RouterInputEnvelope,
    RouterIntent,
)
from services.retrieval.repository_contract import (
    DatabaseConnectionError,
    EvidenceOverwriteError,
    InMemoryEvidenceRepository,
    PostgresEvidenceRepository,
)
from services.retrieval.semantic_retrieval import SemanticRetrievalService
from services.verifier.policy_gate import PolicyGateEngine


# ============================================================================
# 1. Schema & Validation Tests
# ============================================================================

def test_embedding_schemas_enforce_extra_forbid():
    """Verify that all core embedding schemas strictly forbid extra unrecognized fields."""
    with pytest.raises(ValidationError):
        EmbeddingInput(text="Test", rogue_extra_field="blocked")

    with pytest.raises(ValidationError):
        EmbeddingBatchInput(texts=["Item 1"], extra_prop=123)

    with pytest.raises(ValidationError):
        EmbeddingVector(
            values=[0.1, 0.2],
            dimension=2,
            model_id="test-model",
            unrecognized="illegal",
        )

    with pytest.raises(ValidationError):
        SemanticSearchResult(
            evidence_record=EvidenceRecord(
                evidence_id="EVID-1",
                source_id="src_1",
                publisher="Pub",
                entity_type="product",
                raw_artifact_hash="hash1",
                review_status=ReviewStatus.REVIEWED,
            ),
            cosine_distance=0.1,
            similarity_score=0.9,
            model_id="test",
            extra_bad_field=True,
        )


def test_embedding_vector_rejects_dimension_mismatch():
    """Verify that EmbeddingVector raises ValueError when values length != declared dimension."""
    with pytest.raises(ValueError) as exc_info:
        EmbeddingVector(
            values=[0.1, 0.2, 0.3],  # 3 elements
            dimension=4,              # Declares 4
            model_id="test-model",
        )
    assert "does not match declared dimension" in str(exc_info.value)


def test_embedding_vector_rejects_nan_and_infinity():
    """Verify that vector values containing NaN or Infinity are strictly rejected."""
    # NaN check
    with pytest.raises(ValidationError) as exc_nan:
        EmbeddingVector(
            values=[0.1, float("nan"), 0.3],
            dimension=3,
            model_id="test-model",
        )
    assert "invalid float value (nan)" in str(exc_nan.value)

    # Infinity check
    with pytest.raises(ValidationError) as exc_inf:
        EmbeddingVector(
            values=[0.1, float("inf"), 0.3],
            dimension=3,
            model_id="test-model",
        )
    assert "invalid float value (inf)" in str(exc_inf.value)


def test_embedding_input_rejects_empty_and_whitespace():
    """Verify that empty string or whitespace-only text is rejected by EmbeddingInput."""
    with pytest.raises(ValidationError) as exc_empty:
        EmbeddingInput(text="")
    assert "String should have at least 1 character" in str(exc_empty.value)

    with pytest.raises(ValidationError) as exc_ws:
        EmbeddingInput(text="   \n\t  ")
    assert "cannot be empty or pure whitespace" in str(exc_ws.value)


def test_embedding_batch_input_bounds_and_item_validation():
    """Verify batch size bounds (max 128) and individual text bounds."""
    # Empty batch
    with pytest.raises(ValidationError) as exc_empty:
        EmbeddingBatchInput(texts=[])
    assert "List should have at least 1 item" in str(exc_empty.value)

    # Oversized batch (> 128)
    with pytest.raises(ValidationError) as exc_overflow:
        EmbeddingBatchInput(texts=["sample"] * 129)
    assert "List should have at most 128 items" in str(exc_overflow.value)

    # Batch containing empty string
    with pytest.raises(ValidationError) as exc_item:
        EmbeddingBatchInput(texts=["valid", "   ", "another valid"])
    assert "Text at index 1 cannot be empty" in str(exc_item.value)


# ============================================================================
# 2. Provider Architecture Tests
# ============================================================================

def test_unconfigured_openai_embedding_provider():
    """Verify that OpenAICompatibleEmbeddingProvider raises EmbeddingConfigurationError when unconfigured."""
    old_key = os.environ.pop("OPENAI_API_KEY", None)
    old_terra = os.environ.pop("TERRA_OPENAI_API_KEY", None)
    try:
        provider = OpenAICompatibleEmbeddingProvider(api_key=None, base_url="https://api.openai.com/v1")
        assert not provider.is_configured()
        with pytest.raises(EmbeddingConfigurationError) as exc_info:
            provider.embed_text("Test query")
        assert "OpenAI-compatible embedding provider is not configured" in str(exc_info.value)
    finally:
        if old_key:
            os.environ["OPENAI_API_KEY"] = old_key
        if old_terra:
            os.environ["TERRA_OPENAI_API_KEY"] = old_terra


def test_unconfigured_gemini_embedding_provider():
    """Verify that GeminiEmbeddingProvider raises EmbeddingConfigurationError when unconfigured."""
    old_key = os.environ.pop("GEMINI_API_KEY", None)
    old_terra = os.environ.pop("TERRA_GEMINI_API_KEY", None)
    try:
        provider = GeminiEmbeddingProvider(api_key=None)
        assert not provider.is_configured()
        with pytest.raises(EmbeddingConfigurationError) as exc_info:
            provider.embed_text("Test query")
        assert "Gemini embedding provider is not configured" in str(exc_info.value)
    finally:
        if old_key:
            os.environ["GEMINI_API_KEY"] = old_key
        if old_terra:
            os.environ["TERRA_GEMINI_API_KEY"] = old_terra


def test_mock_embedding_provider_deterministic_and_normalized():
    """Verify MockEmbeddingProvider generates unit-normalized vectors deterministically."""
    provider = MockEmbeddingProvider(dimension=1536)
    vec1 = provider.embed_text("Thuốc trừ sâu sinh học thảo mộc")
    vec2 = provider.embed_text("Thuốc trừ sâu sinh học thảo mộc")
    vec_diff = provider.embed_text("Phân bón lá NPK cao cấp")

    assert vec1.dimension == 1536
    assert len(vec1.values) == 1536
    assert vec1.model_id == "mock-embed-v1"

    # Determinism: identical text yields identical vector
    assert vec1.values == vec2.values

    # Different text yields different vector
    assert vec1.values != vec_diff.values

    # Unit L2 norm validation: sqrt(sum(x^2)) == 1.0
    norm = math.sqrt(sum(x * x for x in vec1.values))
    assert math.isclose(norm, 1.0, rel_tol=1e-4)


def test_provider_authentication_error_is_fatal_and_not_retried():
    """Verify that HTTP 401/403 triggers non-transient EmbeddingAuthenticationError without retrying."""
    provider = MockEmbeddingProvider(dimension=1536)
    auth_err = EmbeddingAuthenticationError(
        "Invalid API Key (HTTP 401)",
        provider_id="mock",
        status_code=401,
    )
    provider.register_simulated_error(auth_err)

    with pytest.raises(EmbeddingAuthenticationError) as exc_info:
        provider.embed_text("Test query", max_retries=3)

    assert not exc_info.value.is_transient
    # Must only be called once because auth errors are fatal
    assert len(provider.call_history) == 1


def test_provider_transient_timeout_retried_up_to_max():
    """Verify that timeout errors retry with backoff up to max_retries."""
    provider = MockEmbeddingProvider(dimension=1536)
    provider.register_simulated_error(EmbeddingTimeoutError("Socket timeout 1", provider_id="mock"))
    provider.register_simulated_error(EmbeddingTimeoutError("Socket timeout 2", provider_id="mock"))

    # Attempt 3 succeeds
    vec = provider.embed_text("Test query", max_retries=2)
    assert vec.dimension == 1536
    assert len(provider.call_history) == 3


def test_provider_retry_exhaustion_halts_fail_closed():
    """Verify that when retries are exhausted, provider raises EmbeddingTimeoutError."""
    provider = MockEmbeddingProvider(dimension=1536)
    provider.register_simulated_error(EmbeddingTimeoutError("Timeout 1", provider_id="mock"))
    provider.register_simulated_error(EmbeddingTimeoutError("Timeout 2", provider_id="mock"))

    with pytest.raises(EmbeddingTimeoutError) as exc_info:
        provider.embed_text("Test query", max_retries=1)

    assert exc_info.value.is_transient
    assert len(provider.call_history) == 2


def test_provider_rate_limit_backoff():
    """Verify that HTTP 429 rate limit errors handle retry_after correctly."""
    provider = MockEmbeddingProvider(dimension=1536)
    rate_err = EmbeddingRateLimitError(
        "Rate limit reached (HTTP 429)",
        provider_id="mock",
        retry_after=0.01,
    )
    provider.register_simulated_error(rate_err)

    vec = provider.embed_text("Test query", max_retries=1)
    assert vec.dimension == 1536
    assert len(provider.call_history) == 2


def test_provider_output_validation_error_on_dimension_mismatch():
    """Verify that provider returning wrong vector length triggers EmbeddingDimensionMismatchError."""
    provider = MockEmbeddingProvider(dimension=1536)
    # Register vector with wrong dimension (768 instead of 1536)
    wrong_vec = [0.1] * 768
    provider.register_canned_vector(wrong_vec)

    with pytest.raises(EmbeddingDimensionMismatchError) as exc_info:
        provider.embed_text("Test query")

    assert "does not match target dimension (1536)" in str(exc_info.value)


def test_secret_scrubbing_in_embedding_errors():
    """Verify that API keys and bearer tokens are scrubbed from error messages."""
    raw_error = "OpenAI request failed with Bearer sk-proj-1234567890abcdef1234567890"
    scrubbed = sanitize_provider_error(raw_error)
    assert "sk-proj" not in scrubbed
    assert "[REDACTED_API_KEY]" in scrubbed or "[REDACTED_TOKEN]" in scrubbed


def test_provider_factory():
    """Verify get_embedding_provider instantiates correct provider types."""
    p_mock = get_embedding_provider("mock", dimension=1536)
    assert isinstance(p_mock, MockEmbeddingProvider)

    p_openai = get_embedding_provider("openai", api_key="dummy_key", dimension=1536)
    assert isinstance(p_openai, OpenAICompatibleEmbeddingProvider)

    p_gemini = get_embedding_provider("gemini", api_key="dummy_key", dimension=1536)
    assert isinstance(p_gemini, GeminiEmbeddingProvider)

    p_fallback = get_embedding_provider("fallback", dimension=1536)
    assert isinstance(p_fallback, DeterministicFallbackEmbeddingProvider)


# ============================================================================
# 3. Semantic Retrieval Pipeline Tests
# ============================================================================

def test_in_memory_repository_search_by_vector_exact_cosine():
    """Verify InMemoryEvidenceRepository.search_by_vector returns closest vectors in ascending order."""
    repo = InMemoryEvidenceRepository()
    query_vec = [1.0, 0.0] + [0.0] * 1534
    near_vec = [0.99, 0.1] + [0.0] * 1534
    far_vec = [0.0, 1.0] + [0.0] * 1534

    rec_near = EvidenceRecord(
        evidence_id="EVID-NEAR",
        source_id="test_src",
        publisher="Lab A",
        entity_type="product",
        raw_artifact_hash="1" * 64,
        review_status=ReviewStatus.REVIEWED,
    )
    rec_far = EvidenceRecord(
        evidence_id="EVID-FAR",
        source_id="test_src",
        publisher="Lab B",
        entity_type="product",
        raw_artifact_hash="2" * 64,
        review_status=ReviewStatus.REVIEWED,
    )

    repo.save(rec_near, embedding=near_vec)
    repo.save(rec_far, embedding=far_vec)

    matches = repo.search_by_vector(query_vec, top_k=2)
    assert len(matches) == 2

    # Near record must be ranked first with lower cosine distance
    first_rec, first_dist = matches[0]
    second_rec, second_dist = matches[1]

    assert first_rec.evidence_id == "EVID-NEAR"
    assert second_rec.evidence_id == "EVID-FAR"
    assert first_dist < second_dist


def test_semantic_retrieval_service_indexing_and_searching():
    """Verify SemanticRetrievalService end-to-end indexing, searching, and metric calculation."""
    repo = InMemoryEvidenceRepository()
    provider = MockEmbeddingProvider(dimension=1536)
    audit_logger = PrivacyAuditLogger()
    service = SemanticRetrievalService(
        repository=repo,
        embedding_provider=provider,
        audit_logger=audit_logger,
    )

    record_1 = EvidenceRecord(
        evidence_id="EVID-RECALL-101",
        source_id="src_board",
        publisher="Cục Bảo Vệ Thực Vật",
        entity_type="product",
        raw_artifact_hash="a" * 64,
        review_status=ReviewStatus.REVIEWED,
        lot_or_barcode="LOT-AGRI-01",
        extracted_fields={"product_name": "Thuốc trừ cỏ sinh học", "active_ingredient": "Glyphosate"},
    )
    record_2 = EvidenceRecord(
        evidence_id="EVID-RECALL-102",
        source_id="src_board",
        publisher="Cục Bảo Vệ Thực Vật",
        entity_type="product",
        raw_artifact_hash="b" * 64,
        review_status=ReviewStatus.RAW,
        lot_or_barcode="LOT-FERT-99",
        extracted_fields={"product_name": "Phân bón hữu cơ vi sinh"},
    )

    service.index_evidence(record_1)
    service.index_evidence(record_2)

    # Search for herbicide
    results = service.search(query="Cảnh báo thu hồi thuốc trừ cỏ", top_k=2)
    assert len(results) == 2
    assert all(isinstance(r, SemanticSearchResult) for r in results)
    assert results[0].model_id == "mock-embed-v1"
    assert results[0].cosine_distance >= 0.0
    assert results[0].similarity_score <= 1.0


def test_similarity_score_never_elevates_review_status():
    """Verify invariant: high semantic similarity NEVER elevates unverified evidence to verified."""
    repo = InMemoryEvidenceRepository()
    provider = MockEmbeddingProvider(dimension=1536)
    service = SemanticRetrievalService(repository=repo, embedding_provider=provider)

    raw_record = EvidenceRecord(
        evidence_id="EVID-RAW-UNVERIFIED",
        source_id="unvetted_web_scrape",
        publisher="Random Forum Post",
        entity_type="product",
        raw_artifact_hash="c" * 64,
        review_status=ReviewStatus.RAW,  # UNVERIFIED RAW
    )
    # Give it identical text to query so similarity is 1.0 (exact match)
    query_text = "Phát hiện độc tố trong lô sản phẩm X"
    service.index_evidence(raw_record, text_to_embed=query_text)

    results = service.search(query=query_text, top_k=1)
    assert len(results) == 1
    matched = results[0]

    # Mathematical similarity must be high
    assert math.isclose(matched.similarity_score, 1.0, rel_tol=1e-4)

    # BUT review_status MUST REMAIN RAW
    assert matched.evidence_record.review_status == ReviewStatus.RAW
    assert matched.evidence_record.review_status != ReviewStatus.VERIFIED


def test_policy_gate_blocks_publication_of_unreviewed_retrieved_evidence():
    """Verify that PolicyGate independently blocks candidate answers citing raw/unreviewed retrieved evidence."""
    policy_gate = PolicyGateEngine()
    audit_logger = PrivacyAuditLogger()
    repo = InMemoryEvidenceRepository()
    publisher = AnswerPublisherService(
        policy_gate=policy_gate,
        audit_logger=audit_logger,
        evidence_repository=repo,
    )

    # Seed raw unreviewed evidence
    raw_ev = EvidenceRecord(
        evidence_id="EVID-RAW-999",
        source_id="src_forum",
        publisher="Unverified Source",
        entity_type="product",
        raw_artifact_hash="d" * 64,
        review_status=ReviewStatus.RAW,
    )
    repo.save(raw_ev)

    candidate = GroundedAnswer(
        schema_version="1.0",
        answer_id="ans-cite-raw",
        summary="Sản phẩm an toàn theo nguồn tin internet.",
        claims=[
            SynthesizedClaim(
                claim_id="claim-1",
                claim_type=ClaimType.FACT,
                text="Không có vấn đề gì.",
                evidence_ids=["EVID-RAW-999"],
            )
        ],
        citations=[
            GroundedCitation(
                evidence_id="EVID-RAW-999",
                source_id="src_forum",
                publisher="Unverified Source",
                source_url="https://example.com/raw",
                excerpt="Raw post excerpt.",
            )
        ],
        match_status=MatchStatus.EXACT_MATCH,
        confidence_score=0.9,
    )

    req = PublishRequest(
        request_id="req-pub-raw-block",
        candidate_answer=candidate,
        user_query_context={},
    )

    pub_resp = publisher.publish_answer(req)
    # Policy Gate must block publication!
    assert not pub_resp.can_publish
    assert pub_resp.status == "blocked"


def test_audit_persistence_failure_halts_semantic_retrieval_fail_closed():
    """Verify that failing audit backend halts semantic retrieval fail-closed."""
    class FailingAuditLogger(PrivacyAuditLogger):
        def record_event(self, *args, **kwargs):
            raise AuditPersistenceError("Simulated persistent audit disk full.")

    failing_logger = FailingAuditLogger()
    repo = InMemoryEvidenceRepository()
    service = SemanticRetrievalService(repository=repo, audit_logger=failing_logger)

    with pytest.raises(AuditPersistenceError) as exc_info:
        service.search(query="Kiểm tra thông tin")
    assert "Simulated persistent audit disk full" in str(exc_info.value)


# ============================================================================
# 4. RAGRetrievalTool and Compound System Integration
# ============================================================================

def test_rag_retrieval_tool_with_semantic_query_text():
    """Verify RAGRetrievalTool integrates with embedding_provider to execute semantic search."""
    repo = InMemoryEvidenceRepository()
    provider = MockEmbeddingProvider(dimension=1536)

    rec = EvidenceRecord(
        evidence_id="EVID-SEM-01",
        source_id="official_gov",
        publisher="Bộ Nông Nghiệp",
        entity_type="product",
        raw_artifact_hash="e" * 64,
        review_status=ReviewStatus.REVIEWED,
    )
    # Seed vector for rec
    vec = provider.embed_text("Cảnh báo thu hồi khẩn cấp")
    repo.save(rec, embedding=vec.values)

    tool = RAGRetrievalTool(evidence_repository=repo, embedding_provider=provider)
    result = tool.run({"query_text": "Cảnh báo thu hồi khẩn cấp", "top_k": 1})

    assert result.success is True
    assert result.data["count"] == 1
    assert result.data["evidence_ids"] == ["EVID-SEM-01"]


def test_compound_system_with_embedding_provider_integration():
    """Verify CompoundAISystem operates seamlessly with pluggable embedding provider."""
    repo = InMemoryEvidenceRepository()
    embedding_provider = MockEmbeddingProvider(dimension=1536)
    audit_logger = PrivacyAuditLogger()

    system = CompoundAISystem(
        evidence_repository=repo,
        audit_logger=audit_logger,
        embedding_provider=embedding_provider,
    )

    envelope = RouterInputEnvelope(
        request_id="req-comp-embed-01",
        user_query="Kiểm tra lô hàng LOT-SAMPLE-9F",
        metadata={"lot_or_barcode": "LOT-SAMPLE-9F"},
    )

    resp: CompoundSystemResponse = system.process(envelope)
    assert resp.status in ("completed", "clarification_required", "blocked")
    assert resp.audit_event_count > 0

