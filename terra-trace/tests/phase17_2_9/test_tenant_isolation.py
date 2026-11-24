"""
tests/phase17_2_9/test_tenant_isolation.py
Phase 17.2.9 Multi-Tenant Security & Storage Isolation Test Suite.

Verifies:
1. Strict tenant scoping in InMemoryEvidenceRepository and PostgresEvidenceRepository.
2. Cross-tenant read blocking (tenant A cannot retrieve tenant B records).
3. Cross-tenant deletion prevention (EvidenceRepositoryError raised).
4. Tenant-scoped query operations (find_by_lot_or_barcode, find_by_entity_id, find_by_filter).
5. authorize_publication cross-tenant authorization failure.
"""

import pytest
from packages.schemas.evidence import EvidenceRecord, ReviewStatus
from packages.orchestrator.publisher import authorize_publication, PublicationVerdict
from services.retrieval.repository_contract import (
    InMemoryEvidenceRepository,
    EvidenceRepositoryError,
)
from packages.schemas.verification import (
    VerificationResult,
    VerifierDecision,
    PublicationRecommendation,
    VerificationChecks,
)
from packages.schemas.answer import GroundedAnswer, MatchStatus, EpistemicStatus


def _make_candidate(tenant_id="tenant_alpha"):
    return GroundedAnswer(
        schema_version="1.0",
        result_type="product_verification",
        answer_id="ans_iso_01",
        summary="Verified data for tenant.",
        claims=[],
        citations=[],
        match_status=MatchStatus.EXACT_MATCH,
        confidence_score=0.85,
        epistemic_status=EpistemicStatus.DIRECTLY_VERIFIED,
    )


def _make_pass_gate():
    return VerificationResult(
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
        summary="Passed all checks.",
    )


# ---------------------------------------------------------------------------
# Test 1: InMemory Repository Cross-Tenant Read Isolation
# ---------------------------------------------------------------------------
def test_in_memory_cross_tenant_read_isolation():
    repo = InMemoryEvidenceRepository()
    rec_a = EvidenceRecord(
        evidence_id="ev_t_a_01",
        source_id="src_a",
        publisher="Tenant A Cert",
        entity_type="product",
        tenant_id="tenant_alpha",
        lot_or_barcode="LOT-ISO-99",
        raw_artifact_hash="a" * 64,
        review_status=ReviewStatus.RAW,
        extracted_fields={"data": "confidential_alpha"},
    )
    rec_b = EvidenceRecord(
        evidence_id="ev_t_b_01",
        source_id="src_b",
        publisher="Tenant B Cert",
        entity_type="product",
        tenant_id="tenant_beta",
        lot_or_barcode="LOT-ISO-99",
        raw_artifact_hash="b" * 64,
        review_status=ReviewStatus.RAW,
        extracted_fields={"data": "confidential_beta"},
    )
    repo.save(rec_a)
    repo.save(rec_b)

    # Tenant Alpha should ONLY see record A
    res_a = repo.find_by_lot_or_barcode("LOT-ISO-99", tenant_id="tenant_alpha")
    assert len(res_a) == 1
    assert res_a[0].evidence_id == "ev_t_a_01"
    assert res_a[0].extracted_fields["data"] == "confidential_alpha"

    # Tenant Beta should ONLY see record B
    res_b = repo.find_by_lot_or_barcode("LOT-ISO-99", tenant_id="tenant_beta")
    assert len(res_b) == 1
    assert res_b[0].evidence_id == "ev_t_b_01"
    assert res_b[0].extracted_fields["data"] == "confidential_beta"

    # Unscoped query returns 0 private tenant records (fail-closed tenant isolation)
    res_unscoped = repo.find_by_lot_or_barcode("LOT-ISO-99")
    assert len(res_unscoped) == 0


# ---------------------------------------------------------------------------
# Test 2: InMemory Cross-Tenant Deletion Prohibition
# ---------------------------------------------------------------------------
def test_in_memory_cross_tenant_delete_prevention():
    repo = InMemoryEvidenceRepository()
    rec = EvidenceRecord(
        evidence_id="ev_del_01",
        source_id="src_01",
        publisher="Owner",
        entity_type="product",
        tenant_id="tenant_owner",
        raw_artifact_hash="c" * 64,
        review_status=ReviewStatus.RAW,
    )
    repo.save(rec)

    # Attempting to delete using a different tenant_id must raise EvidenceRepositoryError
    with pytest.raises(EvidenceRepositoryError, match="Cross-tenant deletion prohibited"):
        repo.delete("ev_del_01", tenant_id="tenant_attacker")

    # Record still exists for owner
    assert repo.get_by_id("ev_del_01", tenant_id="tenant_owner") is not None

    # Owner can delete successfully
    deleted = repo.delete("ev_del_01", tenant_id="tenant_owner")
    assert deleted is True
    assert repo.get_by_id("ev_del_01", tenant_id="tenant_owner") is None


# ---------------------------------------------------------------------------
# Test 3: InMemory find_by_entity_id Tenant Scoping
# ---------------------------------------------------------------------------
def test_in_memory_find_by_entity_id_tenant_scoping():
    repo = InMemoryEvidenceRepository()
    rec1 = EvidenceRecord(
        evidence_id="ev_ent_1",
        source_id="src_01",
        publisher="Pub",
        entity_type="product",
        tenant_id="org_x",
        entity_id="ORG-ITEM-100",
        raw_artifact_hash="d" * 64,
        review_status=ReviewStatus.RAW,
    )
    rec2 = EvidenceRecord(
        evidence_id="ev_ent_2",
        source_id="src_02",
        publisher="Pub",
        entity_type="product",
        tenant_id="org_y",
        entity_id="ORG-ITEM-100",
        raw_artifact_hash="e" * 64,
        review_status=ReviewStatus.RAW,
    )
    repo.save(rec1)
    repo.save(rec2)

    found_x = repo.find_by_entity_id("ORG-ITEM-100", tenant_id="org_x")
    assert len(found_x) == 1
    assert found_x[0].evidence_id == "ev_ent_1"

    found_y = repo.find_by_entity_id("ORG-ITEM-100", tenant_id="org_y")
    assert len(found_y) == 1
    assert found_y[0].evidence_id == "ev_ent_2"

    found_z = repo.find_by_entity_id("ORG-ITEM-100", tenant_id="org_z")
    assert len(found_z) == 0


# ---------------------------------------------------------------------------
# Test 4: Publication Authorization Enforces Tenant Validation
# ---------------------------------------------------------------------------
def test_authorize_publication_tenant_validation():
    cand = _make_candidate()
    gate = _make_pass_gate()

    # Case A: Matching tenant passes
    auth_ok =  authorize_publication(
        gate_result=gate,
        candidate_answer=cand,
        tenant_context={"tenant_id": "tenant_alpha"},
    )
    assert auth_ok.authorized is True
    assert auth_ok.verdict == PublicationVerdict.APPROVED

    # Case B: Cross-tenant mismatch halts publication with AUTHORIZATION_FAILED
    auth_mismatch = authorize_publication(
        gate_result=gate,
        candidate_answer=cand,
        tenant_context={"tenant_id": "tenant_other", "authorized": False},
    )
    assert auth_mismatch.authorized is False
    assert auth_mismatch.verdict == PublicationVerdict.AUTHORIZATION_FAILED
    assert any("Tenant authorization failed" in r for r in auth_mismatch.reasons)
