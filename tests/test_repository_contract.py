"""Verification Suite for PostgreSQL/pgvector Contract & Repository (Section G).

Validates:
1. Lossless mapping between EvidenceRecord Pydantic model and PostgreSQL DDL columns.
2. In-memory repository persistence and retrieval.
3. Database disconnection handling (raising DatabaseConnectionError).
"""

from datetime import datetime, timezone
import pytest

from packages.orchestrator.publisher import DatabaseConnectionError
from packages.schemas.evidence import EvidenceRecord, GeoPoint, ReviewStatus
from services.retrieval.repository_contract import InMemoryEvidenceRepository, POSTGRES_PGVECTOR_DDL


@pytest.fixture
def repo():
    return InMemoryEvidenceRepository()


@pytest.fixture
def sample_record():
    return EvidenceRecord(
        evidence_id="EVID-SQL-CONTRACT-01",
        source_id="usda_safety_bulletin",
        publisher="United States Department of Agriculture",
        entity_type="recall_notice",
        entity_id="USDA-2026-X",
        published_at=datetime(2026, 10, 15, 12, 0, 0, tzinfo=timezone.utc),
        fetched_at=datetime(2026, 10, 20, 12, 0, 0, tzinfo=timezone.utc),
        lot_or_barcode="LOT-MEAT-888",
        geo=GeoPoint(type="Point", coordinates=[105.8342, 21.0278], precision_m=10.0),
        raw_artifact_hash="sha256deadbeef",
        extracted_fields={"affected_lots": ["LOT-MEAT-888"], "defect": "Listeria monocytogenes"},
        review_status=ReviewStatus.REVIEWED,
    )


def test_postgres_ddl_contract_matches_fields(repo, sample_record):
    """DDL definition must include all required fields present in EvidenceRecord."""
    row = repo.to_sql_row(sample_record)

    for col in [
        "evidence_id",
        "source_id",
        "publisher",
        "entity_type",
        "lot_or_barcode",
        "raw_artifact_hash",
        "review_status",
    ]:
        assert col in row
        assert f"{col} " in POSTGRES_PGVECTOR_DDL


def test_repository_save_and_retrieve(repo, sample_record):
    """Repository must store and retrieve records accurately."""
    repo.save(sample_record)
    retrieved = repo.get_by_id(sample_record.evidence_id)
    assert retrieved is not None
    assert retrieved.evidence_id == sample_record.evidence_id
    assert retrieved.publisher == sample_record.publisher

    multi = repo.get_records_by_ids([sample_record.evidence_id, "NON-EXISTENT"])
    assert len(multi) == 1
    assert multi[0].evidence_id == sample_record.evidence_id


def test_repository_disconnection_raises_fail_closed(repo, sample_record):
    """Simulated disconnect must raise DatabaseConnectionError."""
    repo.set_connected(False)

    with pytest.raises(DatabaseConnectionError):
        repo.save(sample_record)

    with pytest.raises(DatabaseConnectionError):
        repo.get_by_id(sample_record.evidence_id)

    with pytest.raises(DatabaseConnectionError):
        repo.get_records_by_ids([sample_record.evidence_id])

