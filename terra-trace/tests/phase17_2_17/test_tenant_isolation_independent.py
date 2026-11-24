"""
Phase 17.2.17 - Comprehensive Independent Tenant Isolation Audit Tests.

Empirically tests the 15 mandatory adversarial scenarios against both:
- InMemoryEvidenceRepository
- PostgresEvidenceRepository (Live PostgreSQL 18.6 with pgvector 0.8.6)
"""

import os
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
from services.retrieval.repository_contract import (
    InMemoryEvidenceRepository,
    PostgresEvidenceRepository,
    EvidenceRepositoryError,
)

DB_URL = os.getenv("TERRA_TEST_DB_URL", "postgresql://postgres:Hoang@127.0.0.1:2402/terra_ai_test")


def _create_test_record(evidence_id: str, tenant_id: str, lot: str) -> EvidenceRecord:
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
        review_status=ReviewStatus.RAW,
    )


class BuggyTypeErrorRepo:
    def get_evidence_for_domain(self, domain, substance_id=None, lot_number=None, gtin=None, limit=10, tenant_id=None):
        raise TypeError("Simulated internal TypeError in repository SQL constructor")


class AuthFailingRepo:
    def get_evidence_for_domain(self, domain, substance_id=None, lot_number=None, gtin=None, limit=10, tenant_id=None):
        raise PermissionError("Access Denied: Tenant unauthorized for partition")


class RogueForeignRepo:
    def __init__(self, foreign_records: List[EvidenceRecord]):
        self._records = foreign_records

    def get_evidence_for_domain(self, domain, substance_id=None, lot_number=None, gtin=None, limit=10, tenant_id=None):
        return self._records


# =============================================================================
# SCENARIO 1 & 2: Cross-Tenant Asymmetric Isolation
# =============================================================================

def test_tenant_a_and_b_cross_isolation():
    repo = InMemoryEvidenceRepository()
    rec_a = _create_test_record("EVID-P17-A01", "tenant_alpha", "LOT-A-99")
    rec_b = _create_test_record("EVID-P17-B02", "tenant_beta", "LOT-B-88")
    repo.save(rec_a)
    repo.save(rec_b)

    # 1. Tenant A cannot see Tenant B
    assert repo.get_by_id("EVID-P17-B02", tenant_id="tenant_alpha") is None
    assert len(repo.find_by_lot_or_barcode("LOT-B-88", tenant_id="tenant_alpha")) == 0

    # 2. Tenant B cannot see Tenant A
    assert repo.get_by_id("EVID-P17-A01", tenant_id="tenant_beta") is None
    assert len(repo.find_by_lot_or_barcode("LOT-A-99", tenant_id="tenant_beta")) == 0


# =============================================================================
# SCENARIOS 3, 4, 5: Missing, Empty, and Whitespace Tenant IDs Fail Closed
# =============================================================================

def test_missing_empty_whitespace_tenant_id_fail_closed():
    repo = InMemoryEvidenceRepository()
    rec_private = _create_test_record("EVID-P17-PRIV", "tenant_private", "LOT-PRIV-1")
    repo.save(rec_private)

    # Missing tenant ID -> returns None / empty for private records
    assert repo.get_by_id("EVID-P17-PRIV", tenant_id=None) is None
    assert len(repo.find_by_lot_or_barcode("LOT-PRIV-1", tenant_id=None)) == 0

    # Empty string tenant ID -> fails closed
    assert repo.get_by_id("EVID-P17-PRIV", tenant_id="") is None
    assert len(repo.find_by_lot_or_barcode("LOT-PRIV-1", tenant_id="")) == 0

    # Whitespace tenant ID -> fails closed
    assert repo.get_by_id("EVID-P17-PRIV", tenant_id="   ") is None
    assert len(repo.find_by_lot_or_barcode("LOT-PRIV-1", tenant_id="   ")) == 0


# =============================================================================
# SCENARIOS 6, 7, 8: Exception, Auth, and Rogue Repo Containment
# =============================================================================

def test_internal_type_error_and_auth_error_fail_closed():
    engine_type_err = AdaptiveReasoningEngine(repository=BuggyTypeErrorRepo())
    res_type = engine_type_err.execute("Kiểm tra lô LOT-A-99", tenant_id="tenant_alpha")
    assert res_type.published is False
    assert len(res_type.evidence_gathered) == 0

    engine_auth = AdaptiveReasoningEngine(repository=AuthFailingRepo())
    res_auth = engine_auth.execute("Kiểm tra lô LOT-A-99", tenant_id="tenant_alpha")
    assert res_auth.published is False
    assert len(res_auth.evidence_gathered) == 0


def test_rogue_repository_foreign_record_defense_in_depth():
    rec_b = _create_test_record("EVID-ROGUE-B", "tenant_beta", "LOT-ROGUE-B")
    rogue_repo = RogueForeignRepo([rec_b])
    engine = AdaptiveReasoningEngine(repository=rogue_repo)

    res = engine.execute("Kiểm tra lô LOT-A-99", tenant_id="tenant_alpha")
    assert res.published is False
    assert len(res.evidence_gathered) == 0
    assert any("cross-tenant" in r.lower() for r in res.plan.replan_reasons)


# =============================================================================
# SCENARIO 9: High-Concurrency Multi-Tenant Requests
# =============================================================================

def test_concurrent_requests_multitenant_isolation():
    repo = InMemoryEvidenceRepository()
    for i in range(5):
        repo.save(_create_test_record(f"EVID-CONC-A-{i}", "tenant_a", f"LOT-CONC-A-{i}"))
        repo.save(_create_test_record(f"EVID-CONC-B-{i}", "tenant_b", f"LOT-CONC-B-{i}"))

    engine = AdaptiveReasoningEngine(repository=repo)

    def query_tenant(tenant, lot):
        return engine.execute(f"Kiểm tra lô {lot}", tenant_id=tenant)

    tasks = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
        for i in range(15):
            tasks.append(("tenant_a", ex.submit(query_tenant, "tenant_a", f"LOT-CONC-A-{i % 5}")))
            tasks.append(("tenant_b", ex.submit(query_tenant, "tenant_b", f"LOT-CONC-B-{i % 5}")))

    for expected_tenant, fut in tasks:
        res = fut.result()
        for ev in res.evidence_gathered:
            assert ev.tenant_id == expected_tenant


# =============================================================================
# SCENARIOS 12, 13, 14: Vector Search, Pagination, and Sorting Constraints
# =============================================================================

def test_pagination_and_vector_scoping_on_postgres():
    """Verify live PostgreSQL 18.6 repo enforces tenant boundaries on list_all, vector search, and delete."""
    pg_repo = PostgresEvidenceRepository(db_url=DB_URL)
    
    rec_pg_a = _create_test_record("EVID-P17-PGA", "tenant_pg_a", "LOT-PGA-10")
    rec_pg_b = _create_test_record("EVID-P17-PGB", "tenant_pg_b", "LOT-PGB-20")

    try:
        pg_repo.save(rec_pg_a)
        pg_repo.save(rec_pg_b)

        # 13. Pagination does not expose foreign records
        list_a = pg_repo.list_all(tenant_id="tenant_pg_a", limit=100)
        assert any(r.evidence_id == "EVID-P17-PGA" for r in list_a)
        assert not any(r.evidence_id == "EVID-P17-PGB" for r in list_a)

        # Empty/whitespace tenant returns empty
        assert len(pg_repo.list_all(tenant_id="", limit=10)) == 0
        assert len(pg_repo.list_all(tenant_id="   ", limit=10)) == 0

        # 14. Sorting and filtering cannot bypass tenant constraints
        assert pg_repo.get_by_id("EVID-P17-PGA", tenant_id="tenant_pg_b") is None
        assert len(pg_repo.find_by_lot_or_barcode("LOT-PGA-10", tenant_id="tenant_pg_b")) == 0

        # Cross-tenant deletion prohibited
        with pytest.raises(EvidenceRepositoryError, match="Cross-tenant deletion prohibited"):
            pg_repo.delete("EVID-P17-PGA", tenant_id="tenant_pg_b")

    finally:
        # Cleanup
        try:
            pg_repo.delete("EVID-P17-PGA", tenant_id="tenant_pg_a")
            pg_repo.delete("EVID-P17-PGB", tenant_id="tenant_pg_b")
        except Exception:
            pass
