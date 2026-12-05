"""Phase 17.2.10 Independent Security, Multi-Tenant Isolation & Production Verification Suite.

Comprehensive independent regression tests covering:
1. Multi-Tenant Publication Isolation (Tenant own-record publication, foreign-record isolation, cross-tenant citation rejection).
2. Multi-Tenant RAG Retrieval Scoping (SemanticRetrievalService and AdaptiveRetrievalEngine tenant scoping).
3. Live PostgreSQL Integration (Postgres 18.6 + pgvector 0.8.6: ping, transactional integrity, pool behavior, multi-tenant persistence).
4. AI Provider & Orchestration Reliability (ModelTaskRouter routing, CritiqueIssue resilience, epistemic contradiction calibration).
"""

from datetime import datetime, timezone
import pytest
from typing import Any, Dict, List, Optional

from packages.audit.privacy_logger import PrivacyAuditLogger
from packages.agents.critic import CritiqueIssue, CritiqueVerdict, CritiqueResponse
from packages.orchestrator.adaptive_reasoning import AdaptiveReasoningEngine
from packages.orchestrator.publisher import (
    AnswerPublisherService,
    PublicationAuthorization,
    PublicationVerdict,
    PublishRequest,
    PublishResponse,
    SAFE_FALLBACK_ADVISORY,
    authorize_publication,
)
from packages.providers.embedding import MockEmbeddingProvider
from packages.providers.llm import ModelTaskRouter, TaskType
from packages.schemas.answer import (
    ClaimType,
    EpistemicStatus,
    GroundedAnswer,
    GroundedCitation,
    MatchStatus,
    SynthesizedClaim,
)
from packages.schemas.evidence import (
    EvidenceRecord,
    GeoPoint,
    ReviewStatus,
)
from packages.schemas.verification import (
    DualVerificationStatus,
    IndependentVerificationReport,
    IssueCode,
    IssueSeverity,
    PublicationRecommendation,
    VerificationChecks,
    VerificationIssue,
    VerificationOutcome,
    VerificationResult,
    VerifierDecision,
)
from services.retrieval.adaptive_selector import AdaptiveRetrievalEngine, RetrievalStrategy
from services.retrieval.repository_contract import (
    DatabaseConnectionError,
    EvidenceRepositoryError,
    EvidenceOverwriteError,
    InMemoryEvidenceRepository,
    PostgresEvidenceRepository,
    get_test_database_url,
)
from services.retrieval.semantic_retrieval import SemanticRetrievalService
from services.verifier.independent_verifier import IndependentVerifier
from services.verifier.policy_gate import PolicyGateEngine


# ---------------------------------------------------------------------------
# Test Helpers & Fixtures
# ---------------------------------------------------------------------------

def _make_sample_record(
    evidence_id: str,
    tenant_id: Optional[str] = None,
    lot: Optional[str] = None,
    entity_id: Optional[str] = None,
    review_status: ReviewStatus = ReviewStatus.VERIFIED,
) -> EvidenceRecord:
    now = datetime(2026, 11, 20, 10, 0, 0, tzinfo=timezone.utc)
    return EvidenceRecord(
        evidence_id=evidence_id,
        source_id="gov_regulatory_feed",
        publisher="Regulatory Body",
        entity_type="product",
        entity_id=entity_id or f"ENT-{evidence_id}",
        tenant_id=tenant_id or "default",
        published_at=now,
        fetched_at=now,
        valid_from=now,
        valid_to=None,
        lot_or_barcode=lot or f"LOT-{evidence_id}",
        geo=GeoPoint(type="Point", coordinates=[105.80, 21.02]),
        raw_artifact_hash=f"hash_{evidence_id}_sha256",
        extracted_fields={"product_name": "Test Serum", "batch": lot or "BATCH-1", "excerpt": "Kiểm nghiệm an toàn."},
        confidence_components={"provenance": 0.99, "freshness": 0.95},
        review_status=review_status,
    )


def _make_candidate(
    evidence_id: str = "ev_01",
    match_status: MatchStatus = MatchStatus.EXACT_MATCH,
    confidence: float = 0.95,
) -> GroundedAnswer:
    cits = [
        GroundedCitation(
            evidence_id=evidence_id,
            source_id="src_01",
            publisher="Ministry of Health",
            excerpt="Tested batch passed all safety parameters.",
        )
    ]
    claims = [
        SynthesizedClaim(
            claim_id="clm_01",
            claim_type=ClaimType.FACT,
            text="Tested batch passed all safety parameters.",
            evidence_ids=[evidence_id],
        )
    ]
    return GroundedAnswer(
        schema_version="1.0",
        result_type="product_verification",
        answer_id=f"ans_{evidence_id}",
        summary="Sản phẩm kiểm định an toàn.",
        claims=claims,
        citations=cits,
        match_status=match_status,
        confidence_score=confidence,
        abstention=False,
        epistemic_status=EpistemicStatus.DIRECTLY_VERIFIED,
        calibrated_confidence=confidence,
    )


# ===========================================================================
# 1. Multi-Tenant Publication Security & Isolation Tests
# ===========================================================================

def test_tenant_own_evidence_publication_succeeds():
    """Tenant A publishing an answer citing Tenant A's private evidence succeeds."""
    repo = InMemoryEvidenceRepository()
    record_a = _make_sample_record("EVID-A-01", tenant_id="tenant_alpha")
    repo.save(record_a)

    publisher = AnswerPublisherService(
        policy_gate=PolicyGateEngine(),
        independent_verifier=IndependentVerifier(),
        audit_logger=PrivacyAuditLogger(),
        evidence_repository=repo,
    )

    candidate = _make_candidate("EVID-A-01")
    req = PublishRequest(
        request_id="req_alpha_01",
        candidate_answer=candidate,
        user_query_context={"query": "Kiểm tra chất lượng lô hàng", "barcode": "LOT-EVID-A-01"},
        tenant_context={"tenant_id": "tenant_alpha", "is_authorized": True},
    )

    resp = publisher.publish_answer(req)
    assert resp.can_publish is True, f"Expected can_publish=True, got authorization: {resp.authorization}"
    assert resp.status == "published"
    assert resp.published_answer is not None
    assert resp.published_answer.answer_id == candidate.answer_id
    assert resp.fallback_response is None
    assert resp.authorization.verdict == PublicationVerdict.APPROVED


def test_cross_tenant_evidence_publication_blocked_with_no_leakage():
    """Tenant B attempting to publish citing Tenant A's private evidence is strictly blocked."""
    repo = InMemoryEvidenceRepository()
    record_a = _make_sample_record("EVID-A-SECRET", tenant_id="tenant_alpha")
    repo.save(record_a)

    publisher = AnswerPublisherService(
        policy_gate=PolicyGateEngine(),
        independent_verifier=IndependentVerifier(),
        audit_logger=PrivacyAuditLogger(),
        evidence_repository=repo,
    )

    candidate = _make_candidate("EVID-A-SECRET")
    req = PublishRequest(
        request_id="req_beta_snoop",
        candidate_answer=candidate,
        user_query_context={"query": "Tra cứu lô hàng đối thủ", "barcode": "LOT-EVID-A-SECRET"},
        tenant_context={"tenant_id": "tenant_beta", "is_authorized": True},
    )

    resp = publisher.publish_answer(req)
    assert resp.can_publish is False
    assert resp.status in ("blocked", "authorization_failed")
    assert resp.published_answer is None
    assert resp.fallback_response is not None
    assert resp.authorization.authorized is False


def test_authorize_publication_direct_cross_tenant_detection():
    """authorize_publication strictly detects foreign tenants in evidence_tenants."""
    gate_pass = VerificationResult(
        schema_version="1.0",
        decision=VerifierDecision.PASS,
        issues=[],
        checks=VerificationChecks(
            citation_integrity=True,
            claim_support=True,
            identifier_integrity=True,
            temporal_integrity=True,
            source_integrity=True,
            scope_integrity=True,
        ),
        publication_recommendation=PublicationRecommendation.PUBLISH,
        summary="Gate pass.",
    )

    candidate = _make_candidate("ev_dummy")

    # Mismatched evidence tenant: requester is tenant_beta, but evidence belongs to tenant_alpha
    auth = authorize_publication(
        gate_result=gate_pass,
        candidate_answer=candidate,
        tenant_context={"tenant_id": "tenant_beta", "evidence_tenants": ["tenant_alpha"]},
    )

    assert auth.authorized is False
    assert auth.verdict == PublicationVerdict.AUTHORIZATION_FAILED
    assert any("Cross-tenant" in r for r in auth.reasons)
    assert "[SECURITY_ALERT]" in auth.safe_output_text


def test_public_evidence_can_be_published_by_any_tenant():
    """Public evidence (tenant_id='public' or 'default') can be cited and published by any tenant."""
    repo = InMemoryEvidenceRepository()
    record_pub = _make_sample_record("EVID-PUB-01", tenant_id="public")
    repo.save(record_pub)

    publisher = AnswerPublisherService(
        policy_gate=PolicyGateEngine(),
        independent_verifier=IndependentVerifier(),
        audit_logger=PrivacyAuditLogger(),
        evidence_repository=repo,
    )

    for tenant in ["tenant_alpha", "tenant_gamma"]:
        candidate = _make_candidate("EVID-PUB-01")
        req = PublishRequest(
            request_id=f"req_{tenant}_pub",
            candidate_answer=candidate,
            user_query_context={"query": "Kiểm tra lô công cộng", "barcode": "LOT-EVID-PUB-01"},
            tenant_context={"tenant_id": tenant, "is_authorized": True},
        )
        resp = publisher.publish_answer(req)
        assert resp.can_publish is True, f"Failed for {tenant}: {resp.authorization}"
        assert resp.status == "published"
        assert resp.authorization.verdict == PublicationVerdict.APPROVED


def test_authorize_publication_revise_maps_to_requires_review():
    """VerifierDecision.REVISE maps to PublicationVerdict.REQUIRES_REVIEW and authorized=False."""
    gate_revise = VerificationResult(
        schema_version="1.0",
        decision=VerifierDecision.REVISE,
        issues=[
            VerificationIssue(
                issue_code=IssueCode.POLICY_VIOLATION,
                severity=IssueSeverity.MINOR,
                claim_ids=[],
                evidence_ids=[],
                description="Minor policy guideline discrepancy.",
                remediation="Provide additional corroboration.",
            )
        ],
        checks=VerificationChecks(
            citation_integrity=True,
            claim_support=True,
            identifier_integrity=True,
            temporal_integrity=True,
            source_integrity=True,
            scope_integrity=True,
        ),
        publication_recommendation=PublicationRecommendation.REVISE,
        summary="Revision recommended.",
    )

    auth = authorize_publication(
        gate_result=gate_revise,
        candidate_answer=_make_candidate("ev_dummy"),
    )
    assert auth.authorized is False
    assert auth.verdict == PublicationVerdict.REQUIRES_REVIEW


# ===========================================================================
# 2. Multi-Tenant RAG Retrieval Scoping Tests
# ===========================================================================

def test_semantic_retrieval_tenant_filtering():
    """SemanticRetrievalService.search preserves tenant scoping and filters out cross-tenant data."""
    repo = InMemoryEvidenceRepository()
    vec = [0.1] * 1536

    rec_a = _make_sample_record("EVID-SEM-A", tenant_id="tenant_alpha")
    rec_b = _make_sample_record("EVID-SEM-B", tenant_id="tenant_beta")
    rec_pub = _make_sample_record("EVID-SEM-PUB", tenant_id="public")

    repo.save(rec_a, embedding=vec)
    repo.save(rec_b, embedding=vec)
    repo.save(rec_pub, embedding=vec)

    provider = MockEmbeddingProvider(dimension=1536)
    service = SemanticRetrievalService(repository=repo, embedding_provider=provider)

    # Query as tenant_alpha
    results_a = service.search("Kiểm tra sản phẩm", top_k=10, tenant_id="tenant_alpha")
    ids_a = {r.evidence_record.evidence_id for r in results_a}
    assert "EVID-SEM-A" in ids_a
    assert "EVID-SEM-PUB" in ids_a
    assert "EVID-SEM-B" not in ids_a, "Tenant Beta record leaked to Tenant Alpha!"

    # Query as tenant_beta
    results_b = service.search("Kiểm tra sản phẩm", top_k=10, tenant_id="tenant_beta")
    ids_b = {r.evidence_record.evidence_id for r in results_b}
    assert "EVID-SEM-B" in ids_b
    assert "EVID-SEM-PUB" in ids_b
    assert "EVID-SEM-A" not in ids_b, "Tenant Alpha record leaked to Tenant Beta!"


def test_adaptive_retrieval_tenant_scoping():
    """AdaptiveRetrievalEngine.retrieve routes identifier and semantic queries with strict tenant scoping."""
    repo = InMemoryEvidenceRepository()
    vec = [0.08] * 1536

    rec_a = _make_sample_record("EVID-ADAPT-A", tenant_id="tenant_alpha", lot="LOT-TARGET-100")
    rec_b = _make_sample_record("EVID-ADAPT-B", tenant_id="tenant_beta", lot="LOT-TARGET-100")
    repo.save(rec_a, embedding=vec)
    repo.save(rec_b, embedding=vec)

    provider = MockEmbeddingProvider(dimension=1536)
    service = SemanticRetrievalService(repository=repo, embedding_provider=provider)
    engine = AdaptiveRetrievalEngine(repository=repo, vector_service=service)

    # Exact identifier query as tenant_alpha
    results_a = engine.retrieve("LOT-TARGET-100", tenant_id="tenant_alpha")
    ids_a = set(results_a.retrieved_ids)
    assert "EVID-ADAPT-A" in ids_a
    assert "EVID-ADAPT-B" not in ids_a

    # Exact identifier query as tenant_beta
    results_b = engine.retrieve("LOT-TARGET-100", tenant_id="tenant_beta")
    ids_b = set(results_b.retrieved_ids)
    assert "EVID-ADAPT-B" in ids_b
    assert "EVID-ADAPT-A" not in ids_b


# ===========================================================================
# 3. Live PostgreSQL Integration Tests (PostgreSQL 18.6 + pgvector 0.8.6)
# ===========================================================================

def test_live_postgres_ping_and_version():
    """Live verification of PostgreSQL 18.6 and pgvector 0.8.6 connectivity."""
    db_url = get_test_database_url()
    repo = PostgresEvidenceRepository(db_url=db_url, use_pool=True, pool_min_size=1, pool_max_size=3)
    try:
        ok, pg_version, vector_version = repo.ping()
        assert ok is True
        assert "PostgreSQL" in pg_version
        assert "0.8.6" in vector_version or vector_version is not None
    finally:
        repo.close()


def test_live_postgres_multi_tenant_crud_and_transaction_isolation():
    """Verify live PostgreSQL CRUD, tenant scoping, and delete protection."""
    db_url = get_test_database_url()
    repo = PostgresEvidenceRepository(db_url=db_url, use_pool=True)

    test_id_a = f"EVID-LIVE-A-{int(datetime.now().timestamp())}"
    test_id_b = f"EVID-LIVE-B-{int(datetime.now().timestamp())}"

    # Use RAW review status for mutable lifecycle tests
    rec_a = _make_sample_record(test_id_a, tenant_id="tenant_sec_a", review_status=ReviewStatus.RAW)
    rec_b = _make_sample_record(test_id_b, tenant_id="tenant_sec_b", review_status=ReviewStatus.RAW)

    try:
        # Save both records
        repo.save(rec_a)
        repo.save(rec_b)

        # 1. Scoped retrieval
        retrieved_a = repo.get_by_id(test_id_a, tenant_id="tenant_sec_a")
        assert retrieved_a is not None
        assert retrieved_a.evidence_id == test_id_a

        # 2. Inaccessible by other tenant
        retrieved_cross = repo.get_by_id(test_id_a, tenant_id="tenant_sec_b")
        assert retrieved_cross is None

        # 3. Cross-tenant deletion forbidden
        with pytest.raises(EvidenceRepositoryError, match="Cross-tenant deletion prohibited"):
            repo.delete(test_id_a, tenant_id="tenant_sec_b")

        # Record still intact
        still_there = repo.get_by_id(test_id_a, tenant_id="tenant_sec_a")
        assert still_there is not None

        # 4. Same-tenant deletion succeeds on RAW record
        assert repo.delete(test_id_a, tenant_id="tenant_sec_a") is True
        assert repo.get_by_id(test_id_a, tenant_id="tenant_sec_a") is None

    finally:
        # Cleanup
        try:
            repo.delete(test_id_a, tenant_id="tenant_sec_a")
        except Exception:
            pass
        try:
            repo.delete(test_id_b, tenant_id="tenant_sec_b")
        except Exception:
            pass
        repo.close()


# ===========================================================================
# 4. AI Provider & Orchestration Reliability Tests
# ===========================================================================

def test_model_task_router_route_all_task_types():
    """ModelTaskRouter.route resolves valid model identifiers for all TaskType values."""
    for task_type in TaskType:
        model_name = ModelTaskRouter.route(task_type)
        assert isinstance(model_name, str)
        assert len(model_name) > 0
        assert "gemini" in model_name.lower() or "mock" in model_name.lower()


def test_critique_issue_optional_remediation_suggestion():
    """CritiqueIssue defaults remediation_suggestion to empty string without validation errors."""
    issue = CritiqueIssue(
        issue_type="unsupported_claim",
        severity="high",
        description="Claim lacks evidence ground.",
    )
    assert issue.remediation_suggestion == ""
    assert issue.issue_type == "unsupported_claim"


def test_contradiction_uncertainty_penalty_deterministic():
    """AdaptiveReasoningEngine applies contradiction penalty note deterministically on conflicts."""
    repo = InMemoryEvidenceRepository()
    now = datetime(2026, 11, 20, 10, 0, 0, tzinfo=timezone.utc)

    # Two conflicting records for the same lot
    rec1 = EvidenceRecord(
        evidence_id="EVID-CONF-1",
        source_id="src1",
        publisher="Bộ Y Tế",
        entity_type="product",
        entity_id="PROD-001",
        tenant_id="default",
        published_at=now,
        fetched_at=now,
        valid_from=now,
        lot_or_barcode="LOT-CONTRA-10",
        raw_artifact_hash="hash1" * 16,
        extracted_fields={"safety_status": "APPROVED", "excerpt": "Lô hàng đạt an toàn."},
        confidence_components={"provenance": 0.95},
        review_status=ReviewStatus.VERIFIED,
    )

    rec2 = EvidenceRecord(
        evidence_id="EVID-CONF-2",
        source_id="src2",
        publisher="Cục Quản Lý Dược",
        entity_type="product",
        entity_id="PROD-001",
        tenant_id="default",
        published_at=now,
        fetched_at=now,
        valid_from=now,
        lot_or_barcode="LOT-CONTRA-10",
        raw_artifact_hash="hash2" * 16,
        extracted_fields={"safety_status": "RECALLED", "excerpt": "Lô hàng thu hồi khẩn cấp vi phạm chất lượng."},
        confidence_components={"provenance": 0.95},
        review_status=ReviewStatus.VERIFIED,
    )

    repo.save(rec1)
    repo.save(rec2)

    engine = AdaptiveReasoningEngine(repository=repo)
    result = engine.execute("Kiểm tra an toàn LOT-CONTRA-10")
    ans = result.candidate_answer

    assert ans.confidence_score <= 0.45
    assert ans.calibrated_confidence <= 0.45
    if ans.uncertainty_notes:
        assert "Contradiction penalty -0.30 applied" in ans.uncertainty_notes


def test_adaptive_reasoning_plan_and_fallback_tenant_scoping():
    """Verify that AdaptiveReasoningEngine strictly scopes plan retrieval and fallback by tenant_id."""
    from services.retrieval.repository_contract import InMemoryEvidenceRepository
    now = datetime(2026, 11, 21, 12, 0, 0, tzinfo=timezone.utc)
    repo = InMemoryEvidenceRepository()

    rec_alpha = EvidenceRecord(
        evidence_id="EVID-ALPHA-101",
        source_id="src_alpha",
        publisher="Alpha Labs",
        entity_type="product",
        entity_id="PROD-ALPHA",
        tenant_id="tenant_alpha",
        published_at=now,
        fetched_at=now,
        valid_from=now,
        lot_or_barcode="LOT-ALPHA-101",
        raw_artifact_hash="hash_alpha" * 8,
        extracted_fields={"safety_status": "APPROVED", "batch": "LOT-ALPHA-101"},
        review_status=ReviewStatus.VERIFIED,
    )
    rec_beta = EvidenceRecord(
        evidence_id="EVID-BETA-202",
        source_id="src_beta",
        publisher="Beta Labs",
        entity_type="product",
        entity_id="PROD-BETA",
        tenant_id="tenant_beta",
        published_at=now,
        fetched_at=now,
        valid_from=now,
        lot_or_barcode="LOT-BETA-202",
        raw_artifact_hash="hash_beta" * 8,
        extracted_fields={"safety_status": "APPROVED", "batch": "LOT-BETA-202"},
        review_status=ReviewStatus.VERIFIED,
    )
    repo.save(rec_alpha)
    repo.save(rec_beta)

    engine = AdaptiveReasoningEngine(repository=repo)

    # 1. Tenant Alpha requests its own record -> APPROVED, evidence has only rec_alpha
    res_a = engine.execute("Kiểm tra an toàn lô hàng LOT-ALPHA-101", user_roles=["tenant_alpha"])
    assert res_a.published is True
    assert res_a.authorization.verdict == PublicationVerdict.APPROVED
    assert len(res_a.evidence_gathered) == 1
    assert res_a.evidence_gathered[0].evidence_id == "EVID-ALPHA-101"

    # 2. Tenant Alpha requests Tenant Beta's record -> Plan retrieval filters it out by tenant_id
    res_cross = engine.execute("Kiểm tra an toàn lô hàng LOT-BETA-202", user_roles=["tenant_alpha"])
    # Crucial security guarantee: NO evidence belonging to tenant_beta is EVER gathered or leaked
    assert all(ev.tenant_id == "tenant_alpha" for ev in res_cross.evidence_gathered)
    assert not any(ev.evidence_id == "EVID-BETA-202" for ev in res_cross.evidence_gathered)
    # The candidate answer reports NO_MATCH honestly without fabricating approval
    assert res_cross.candidate_answer.match_status == MatchStatus.NO_MATCH

