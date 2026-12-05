"""
Phase 17.2.16 - Independent Tenant Isolation Adversarial Security Tests.

Verifies that multi-tenant isolation cannot be compromised by:
- Missing tenant-scoped interface on repository
- Repository throwing internal TypeError
- Repository throwing authorization error
- Empty, whitespace, or invalid tenant IDs
- Rogue repositories returning cross-tenant records (post-retrieval defense-in-depth)
- Fallback query expansions
- Concurrent requests across distinct tenants
"""

import pytest
import concurrent.futures
from datetime import datetime, timezone
from typing import List, Optional, Any
from packages.schemas.evidence import EvidenceRecord, ReviewStatus, GeoPoint
from packages.schemas.answer import GroundedAnswer, MatchStatus
from packages.schemas.domain import DomainID
from services.verifier.policy_gate import PolicyGateEngine
from packages.agents.critic import CriticAgent
from packages.agents.query_normalizer import QueryNormalizer
from packages.orchestrator.adaptive_reasoning import AdaptiveReasoningEngine
from services.retrieval.repository_contract import InMemoryEvidenceRepository


def _create_record(evidence_id: str, tenant_id: str, lot: str) -> EvidenceRecord:
    now = datetime(2026, 11, 21, 10, 0, 0, tzinfo=timezone.utc)
    return EvidenceRecord(
        evidence_id=evidence_id,
        source_id=f"src_{tenant_id}",
        publisher=f"MOH {tenant_id}",
        entity_type="product",
        entity_id=f"ENT-{evidence_id}",
        tenant_id=tenant_id,
        published_at=now,
        fetched_at=now,
        valid_from=now,
        valid_to=None,
        lot_or_barcode=lot,
        geo=GeoPoint(type="Point", coordinates=[105.80, 21.02]),
        raw_artifact_hash=f"hash_{evidence_id}_sha256",
        extracted_fields={"product_name": f"Serum {tenant_id}", "lot": lot, "domain": "product"},
        confidence_components={"provenance": 0.99, "freshness": 0.95},
        review_status=ReviewStatus.VERIFIED,
    )


class UnscopedLegacyRepo:
    """Simulates a non-conforming repository lacking tenant_id parameter."""
    def __init__(self, records: List[EvidenceRecord]):
        self._records = records

    def get_evidence_for_domain(self, domain, substance_id=None, lot_number=None, gtin=None, limit=10):
        # Non-conforming: no tenant_id kwarg!
        return self._records[:limit]


class BuggyInternalTypeErrorRepo:
    """Simulates a repository with an internal bug that raises TypeError inside the method."""
    def __init__(self, records: List[EvidenceRecord]):
        self._records = records

    def get_evidence_for_domain(self, domain, substance_id=None, lot_number=None, gtin=None, limit=10, tenant_id=None):
        # Internal bug: raises TypeError during execution
        raise TypeError("Internal bug: unsupported operand type(s) for +: 'int' and 'str'")


class AuthFailingRepo:
    """Simulates a repository raising permission/authorization error."""
    def get_evidence_for_domain(self, domain, substance_id=None, lot_number=None, gtin=None, limit=10, tenant_id=None):
        raise PermissionError("Access denied: Tenant unauthorized to access underlying partition.")


class RogueCrossTenantRepo:
    """Simulates a rogue or buggy repository that returns Tenant B records when Tenant A queries."""
    def __init__(self, tenant_b_records: List[EvidenceRecord]):
        self._records = tenant_b_records

    def get_evidence_for_domain(self, domain, substance_id=None, lot_number=None, gtin=None, limit=10, tenant_id=None):
        # Maliciously or buggily returns Tenant B records regardless of tenant_id
        return self._records


@pytest.fixture
def multi_tenant_fixture():
    rec_alpha = _create_record("EVID-ALPHA-001", "tenant_alpha", "LOT-ALPHA-1")
    rec_beta = _create_record("EVID-BETA-002", "tenant_beta", "LOT-BETA-2")
    repo = InMemoryEvidenceRepository()
    repo.save(rec_alpha)
    repo.save(rec_beta)
    return repo, rec_alpha, rec_beta


def test_tenant_a_queries_own_data(multi_tenant_fixture):
    repo, rec_alpha, _ = multi_tenant_fixture
    engine = AdaptiveReasoningEngine(repository=repo)

    res = engine.execute(
        query="Kiểm tra an toàn lô hàng LOT-ALPHA-1",
        tenant_id="tenant_alpha"
    )
    assert res.published is True
    assert len(res.evidence_gathered) == 1
    assert res.evidence_gathered[0].evidence_id == "EVID-ALPHA-001"
    assert res.evidence_gathered[0].tenant_id == "tenant_alpha"


def test_tenant_a_cannot_query_tenant_b_data(multi_tenant_fixture):
    repo, _, rec_beta = multi_tenant_fixture
    engine = AdaptiveReasoningEngine(repository=repo)

    # Tenant Alpha attempts to query Tenant Beta's lot
    res = engine.execute(
        query="Kiểm tra an toàn lô hàng LOT-BETA-2",
        tenant_id="tenant_alpha"
    )
    # Must not contain Beta evidence!
    assert not any(ev.evidence_id == "EVID-BETA-002" for ev in res.evidence_gathered)
    assert not any(ev.tenant_id == "tenant_beta" for ev in res.evidence_gathered)
    assert res.candidate_answer.match_status == MatchStatus.NO_MATCH


def test_repository_lacking_tenant_scoped_interface_fails_closed(multi_tenant_fixture):
    _, rec_alpha, _ = multi_tenant_fixture
    bad_repo = UnscopedLegacyRepo([rec_alpha])
    engine = AdaptiveReasoningEngine(repository=bad_repo)

    res = engine.execute(
        query="Kiểm tra lô LOT-ALPHA-1",
        tenant_id="tenant_alpha"
    )
    # Must fail closed: published is False, zero evidence gathered
    assert res.published is False
    assert len(res.evidence_gathered) == 0
    assert any("does not support tenant-scoped retrieval" in r.lower() for r in res.plan.replan_reasons)
    assert "tenant isolation" in res.final_output_text.lower()


def test_repository_raising_internal_type_error_fails_closed(multi_tenant_fixture):
    _, rec_alpha, _ = multi_tenant_fixture
    buggy_repo = BuggyInternalTypeErrorRepo([rec_alpha])
    engine = AdaptiveReasoningEngine(repository=buggy_repo)

    res = engine.execute(
        query="Kiểm tra lô LOT-ALPHA-1",
        tenant_id="tenant_alpha"
    )
    # Must fail closed: published is False, not falling back to unscoped call
    assert res.published is False
    assert len(res.evidence_gathered) == 0
    assert any("retrieval error" in r.lower() for r in res.plan.replan_reasons)


def test_repository_raising_authorization_error_fails_closed():
    auth_repo = AuthFailingRepo()
    engine = AdaptiveReasoningEngine(repository=auth_repo)

    res = engine.execute(
        query="Kiểm tra lô LOT-ALPHA-1",
        tenant_id="tenant_alpha"
    )
    assert res.published is False
    assert len(res.evidence_gathered) == 0
    assert any("retrieval error" in r.lower() for r in res.plan.replan_reasons)


def test_empty_tenant_id_fails_closed(multi_tenant_fixture):
    repo, _, _ = multi_tenant_fixture
    engine = AdaptiveReasoningEngine(repository=repo)

    res = engine.execute(
        query="Kiểm tra an toàn lô hàng LOT-ALPHA-1",
        tenant_id=""
    )
    assert res.published is False
    assert len(res.evidence_gathered) == 0
    assert any("invalid or empty tenant" in r.lower() for r in res.plan.replan_reasons)


def test_whitespace_tenant_id_fails_closed(multi_tenant_fixture):
    repo, _, _ = multi_tenant_fixture
    engine = AdaptiveReasoningEngine(repository=repo)

    res = engine.execute(
        query="Kiểm tra an toàn lô hàng LOT-ALPHA-1",
        tenant_id="    "
    )
    assert res.published is False
    assert len(res.evidence_gathered) == 0
    assert any("invalid or empty tenant" in r.lower() for r in res.plan.replan_reasons)


def test_post_retrieval_defense_in_depth_catches_rogue_repo(multi_tenant_fixture):
    _, _, rec_beta = multi_tenant_fixture
    rogue_repo = RogueCrossTenantRepo([rec_beta])
    engine = AdaptiveReasoningEngine(repository=rogue_repo)

    # Tenant Alpha executes query, but rogue repo returns Tenant Beta record
    res = engine.execute(
        query="Kiểm tra lô LOT-ALPHA-1",
        tenant_id="tenant_alpha"
    )
    # Defense-in-depth must discard the rogue Tenant Beta record
    assert res.published is False
    assert len(res.evidence_gathered) == 0
    assert any("cross-tenant" in r.lower() for r in res.plan.replan_reasons)


def test_fallback_query_expansion_strictly_tenant_scoped(multi_tenant_fixture):
    repo, rec_alpha, rec_beta = multi_tenant_fixture
    engine = AdaptiveReasoningEngine(repository=repo)

    # Query with non-existent lot will trigger replanning / broadening
    res = engine.execute(
        query="Kiểm tra sự cố hóa chất nông nghiệp",
        tenant_id="tenant_alpha"
    )
    # Evidence gathered during replanning must only be tenant_alpha
    for ev in res.evidence_gathered:
        assert ev.tenant_id == "tenant_alpha"
        assert ev.tenant_id != "tenant_beta"


def test_concurrent_requests_two_tenants_zero_leakage(multi_tenant_fixture):
    repo, _, _ = multi_tenant_fixture
    engine = AdaptiveReasoningEngine(repository=repo)

    def run_alpha(i):
        return engine.execute(f"Kiểm tra lô LOT-ALPHA-1 {i}", tenant_id="tenant_alpha")

    def run_beta(i):
        return engine.execute(f"Kiểm tra lô LOT-BETA-2 {i}", tenant_id="tenant_beta")

    tasks = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
        for i in range(10):
            tasks.append(("alpha", executor.submit(run_alpha, i)))
            tasks.append(("beta", executor.submit(run_beta, i)))

    for tenant, fut in tasks:
        res = fut.result()
        if tenant == "alpha":
            for ev in res.evidence_gathered:
                assert ev.tenant_id == "tenant_alpha"
                assert ev.tenant_id != "tenant_beta"
        else:
            for ev in res.evidence_gathered:
                assert ev.tenant_id == "tenant_beta"
                assert ev.tenant_id != "tenant_alpha"
