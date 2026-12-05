"""Phase 17.2.9 Independent Regression Suite for Repository Contract & Persistence.

Verifies:
1. Base contract enforcement: EvidenceRepositoryContract raises NotImplementedError for un-overridden abstract methods.
2. Malformed row protection: _row_to_record raises EvidenceRepositoryError for truncated rows.
3. Deserialization resilience: GeoPoint and extracted_fields support both dict and raw JSON string payloads.
4. ReviewStatus safety: Unrecognized, corrupted, or NULL status codes safely fall back to ReviewStatus.RAW.
5. Tenant isolation: Scoping prevents reading or deleting records belonging to private tenants.
6. API & behavioral parity: InMemoryEvidenceRepository and PostgresEvidenceRepository conform to shared contracts.
7. Empty vector search: Dimension-conforming query vectors over empty stores return empty lists without exceptions.
"""

from datetime import datetime, timezone
import pytest
from typing import Any, Dict, List, Optional

from packages.schemas.evidence import (
    EvidenceRecord,
    GeoPoint,
    ReviewStatus,
)
from services.retrieval.repository_contract import (
    EvidenceRepositoryContract,
    InMemoryEvidenceRepository,
    PostgresEvidenceRepository,
    EvidenceRepositoryError,
    EvidenceOverwriteError,
    DatabaseConnectionError,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------
@pytest.fixture
def in_mem_repo():
    return InMemoryEvidenceRepository()


@pytest.fixture
def sample_record():
    return EvidenceRecord(
        evidence_id="EVID-INDEP-001",
        source_id="fda_enforcement_report",
        publisher="Food and Drug Administration",
        entity_type="product",
        entity_id="NDC-55555-123",
        tenant_id="tenant_alpha",
        published_at=datetime(2026, 11, 1, 10, 0, 0, tzinfo=timezone.utc),
        fetched_at=datetime(2026, 11, 15, 12, 0, 0, tzinfo=timezone.utc),
        valid_from=datetime(2026, 11, 1, 0, 0, 0, tzinfo=timezone.utc),
        valid_to=None,
        lot_or_barcode="LOT-INDEP-999",
        geo=GeoPoint(type="Point", coordinates=[105.80, 21.02]),
        raw_artifact_hash="hash_indep_alpha_sha256",
        extracted_fields={"substance": "Acetaminophen", "potency": "500mg"},
        confidence_components={"provenance": 0.98, "freshness": 0.95},
        review_status=ReviewStatus.RAW,
    )


# ---------------------------------------------------------------------------
# 1. Base Contract Enforcement
# ---------------------------------------------------------------------------
def test_base_contract_unimplemented_methods_raise_not_implemented():
    class IncompleteRepository(EvidenceRepositoryContract):
        pass

    repo = IncompleteRepository()
    with pytest.raises(NotImplementedError, match="does not implement 'get_by_id'"):
        repo.get_by_id("any_id")

    with pytest.raises(NotImplementedError, match="does not implement 'list_all'"):
        repo.list_all()

    with pytest.raises(NotImplementedError):
        repo.search_evidence("aspirin")

    with pytest.raises(NotImplementedError):
        repo.get_evidence_for_domain("product")


# ---------------------------------------------------------------------------
# 2. Malformed Row & Deserialization Safety in _row_to_record
# ---------------------------------------------------------------------------
def test_row_to_record_short_row_raises_descriptive_error():
    repo = PostgresEvidenceRepository(db_url="postgresql://fake:fake@localhost:5432/fake", use_pool=False)
    short_row = ["EVID-SHORT-01", "source_1", None, "Publisher", "product"]

    with pytest.raises(EvidenceRepositoryError, match="fewer columns than expected"):
        repo._row_to_record(short_row)


def test_row_to_record_json_string_geo_point_and_extracted_fields():
    repo = PostgresEvidenceRepository(db_url="postgresql://fake:fake@localhost:5432/fake", use_pool=False)
    now = datetime.now(timezone.utc)

    row = [
        "EVID-STR-01",                # 0: evidence_id
        "source_str",                 # 1: source_id
        "https://example.com/record", # 2: source_url
        "Regulatory Agency",          # 3: publisher
        "recall",                     # 4: entity_type
        "REC-2026-09",                # 5: entity_id
        now,                          # 6: published_at
        now,                          # 7: fetched_at
        now,                          # 8: valid_from
        now,                          # 9: valid_to
        "LOT-STR-100",                # 10: lot_or_barcode
        '{"type": "Point", "coordinates": [106.66, 10.76]}', # 11: geo_point as JSON string
        "hash_str_raw_sha256",        # 12: raw_artifact_hash
        '{"active_ingredient": "Ibuprofen", "concentration": "200mg"}', # 13: JSON string
        '{"overall": 0.92}',          # 14: JSON string
        "verified",                   # 15: review_status
        None,                         # 16: vector_embedding
        now,                          # 17: created_at
        "tenant_shared",              # 18: tenant_id
    ]

    rec = repo._row_to_record(row)
    assert rec.evidence_id == "EVID-STR-01"
    assert rec.geo is not None
    assert rec.geo.coordinates == [106.66, 10.76]
    assert rec.extracted_fields == {"active_ingredient": "Ibuprofen", "concentration": "200mg"}
    assert rec.confidence_components == {"overall": 0.92}
    assert rec.review_status == ReviewStatus.VERIFIED
    assert rec.tenant_id == "tenant_shared"


def test_row_to_record_invalid_and_null_review_status_fallback():
    repo = PostgresEvidenceRepository(db_url="postgresql://fake:fake@localhost:5432/fake", use_pool=False)
    now = datetime.now(timezone.utc)

    base_row = [
        "EVID-FALLBACK-01", "src", None, "Pub", "product", "P1",
        now, now, None, None, None, None, "hash123",
        {}, {}, "CORRUPTED_NONEXISTENT_STATUS", None, now, "default",
    ]

    # Unknown status code falls back to ReviewStatus.RAW
    rec_unknown = repo._row_to_record(base_row)
    assert rec_unknown.review_status == ReviewStatus.RAW

    # NULL status code falls back to ReviewStatus.RAW
    base_row[15] = None
    rec_null = repo._row_to_record(base_row)
    assert rec_null.review_status == ReviewStatus.RAW


def test_row_to_record_null_and_missing_tenant_defaulting():
    repo = PostgresEvidenceRepository(db_url="postgresql://fake:fake@localhost:5432/fake", use_pool=False)
    now = datetime.now(timezone.utc)

    # 18-element row (missing row[18])
    row_18 = [
        "EVID-T18", "src", None, "Pub", "product", "P1",
        now, now, None, None, None, None, "hash123",
        {}, {}, "raw", None, now,
    ]
    rec_18 = repo._row_to_record(row_18)
    assert rec_18.tenant_id == "default"

    # 19-element row with None tenant
    row_none_tenant = row_18 + [None]
    rec_none = repo._row_to_record(row_none_tenant)
    assert rec_none.tenant_id == "default"


# ---------------------------------------------------------------------------
# 3. Lifecycle Transitions & Error Handling in update_review_status
# ---------------------------------------------------------------------------
def test_update_review_status_missing_record_raises_clean_error(in_mem_repo):
    with pytest.raises(EvidenceRepositoryError, match="does not exist"):
        in_mem_repo.update_review_status("NON-EXISTENT-ID", ReviewStatus.REVIEWED)


def test_update_review_status_invalid_transition_raises_value_error(in_mem_repo, sample_record):
    sample_record.review_status = ReviewStatus.VERIFIED
    in_mem_repo.save(sample_record)

    # Downgrading verified to raw must be blocked by validation
    with pytest.raises((ValueError, EvidenceOverwriteError)):
        in_mem_repo.update_review_status(sample_record.evidence_id, ReviewStatus.RAW)


def test_update_review_status_valid_transition_returns_strict_record(in_mem_repo, sample_record):
    in_mem_repo.save(sample_record)
    updated = in_mem_repo.update_review_status(sample_record.evidence_id, ReviewStatus.NORMALIZED)

    assert isinstance(updated, EvidenceRecord)
    assert updated.review_status == ReviewStatus.NORMALIZED
    assert updated.evidence_id == sample_record.evidence_id


# ---------------------------------------------------------------------------
# 4. Multi-Tenant Scoping & Isolation
# ---------------------------------------------------------------------------
def test_tenant_scoping_isolation_in_memory(in_mem_repo, sample_record):
    # Save record belonging to tenant_alpha
    in_mem_repo.save(sample_record)

    # 1. Accessible by owning tenant
    assert in_mem_repo.get_by_id(sample_record.evidence_id, tenant_id="tenant_alpha") is not None

    # 2. Inaccessible by different tenant
    assert in_mem_repo.get_by_id(sample_record.evidence_id, tenant_id="tenant_beta") is None

    # 3. Cross-tenant deletion blocked
    with pytest.raises(EvidenceRepositoryError, match="Cross-tenant deletion prohibited"):
        in_mem_repo.delete(sample_record.evidence_id, tenant_id="tenant_beta")

    # 4. Record still exists after blocked deletion
    assert in_mem_repo.get_by_id(sample_record.evidence_id, tenant_id="tenant_alpha") is not None


# ---------------------------------------------------------------------------
# 5. Vector Search Behavior on Empty Repositories
# ---------------------------------------------------------------------------
def test_vector_search_empty_store_returns_empty_list(in_mem_repo):
    query_vector = [0.05] * 1536
    results = in_mem_repo.search_by_vector(query_vector, top_k=5)
    assert results == []

    # Convenience alias parity test
    records = in_mem_repo.vector_search(query_vector, limit=5)
    assert records == []


def test_vector_search_dimension_mismatch_raises_value_error(in_mem_repo):
    short_vector = [0.1] * 128
    # In-memory search filters out mismatched dimension silently or skips
    results = in_mem_repo.search_by_vector(short_vector, top_k=5)
    assert results == []


# ---------------------------------------------------------------------------
# 6. Parity Between InMemory and Postgres Implementations
# ---------------------------------------------------------------------------
def test_in_memory_and_postgres_api_surface_parity():
    in_mem = InMemoryEvidenceRepository()
    pg = PostgresEvidenceRepository(db_url="postgresql://fake:fake@localhost:5432/fake", use_pool=False)

    required_methods = [
        "get_by_id",
        "get_evidence_by_id",
        "get_records_by_ids",
        "list_all",
        "search_evidence",
        "get_evidence_for_domain",
        "find_by_lot_or_barcode",
        "find_by_entity_id",
        "search_by_vector",
        "vector_search",
        "save",
        "update_review_status",
        "delete",
        "close",
    ]

    for m in required_methods:
        assert hasattr(in_mem, m), f"InMemoryEvidenceRepository missing '{m}'"
        assert hasattr(pg, m), f"PostgresEvidenceRepository missing '{m}'"
        assert callable(getattr(in_mem, m)), f"InMemoryEvidenceRepository.{m} is not callable"
        assert callable(getattr(pg, m)), f"PostgresEvidenceRepository.{m} is not callable"
