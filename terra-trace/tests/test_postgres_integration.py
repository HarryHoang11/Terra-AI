"""Live PostgreSQL & pgvector Integration Test Suite (Phase 5B).

Validates:
1. Real connectivity to PostgreSQL 18 on localhost port 2402.
2. PostgreSQL engine version verification (PostgreSQL 18.x).
3. Access to pgvector extension and cosine distance (<=>) vector math.
4. Schema contract initialization (POSTGRES_PGVECTOR_DDL) idempotency.
5. Record persistence, lossless deserialization, and batch ID querying.
6. Nearest-neighbor vector similarity search over 1536-dimensional embeddings.
7. Transactional isolation and rollback guarantee (zero residual test artifacts).
8. Fail-closed handling when database URL is invalid or host unreachable.
9. End-to-end integration with AnswerPublisherService.
"""

import os
import uuid
from datetime import datetime, timezone
import pytest

from packages.orchestrator.publisher import (
    AnswerPublisherService,
    DatabaseConnectionError,
    PublishRequest,
)
from packages.schemas.answer import GroundedAnswer, GroundedCitation, MatchStatus, SynthesizedClaim
from packages.schemas.evidence import EvidenceRecord, GeoPoint, ReviewStatus
from services.retrieval.repository_contract import (
    PostgresEvidenceRepository,
    get_test_database_url,
    sanitize_db_url,
)


@pytest.fixture(scope="module")
def db_url():
    url = get_test_database_url()
    if not url:
        pytest.skip("Live database tests skipped: TERRA_TEST_DB_URL unconfigured.")
    return url


@pytest.fixture(scope="module")
def postgres_repo(db_url):
    repo = PostgresEvidenceRepository(db_url)
    repo.init_schema()
    return repo


def test_live_postgres_connection_and_version(postgres_repo, db_url):
    """Verify live connection to PostgreSQL 18 and pgvector extension."""
    ok, pg_version, vec_version = postgres_repo.ping()
    assert ok is True
    assert "PostgreSQL 18" in pg_version
    assert vec_version != "not_installed"
    # Verify pgvector version >= 0.5.0
    major_minor = float(".".join(vec_version.split(".")[:2]))
    assert major_minor >= 0.5


def test_pgvector_cosine_distance_computation(postgres_repo):
    """Verify pgvector <=> operator computes accurate cosine distances."""
    import psycopg
    from pgvector.psycopg import register_vector

    with postgres_repo._get_connection() as conn:
        with conn.cursor() as cur:
            # Identical vectors: distance must be 0.0
            cur.execute("SELECT '[1,0,0]'::vector <=> '[1,0,0]'::vector;")
            dist_identical = cur.fetchone()[0]
            assert pytest.approx(dist_identical, abs=1e-5) == 0.0

            # Orthogonal vectors: distance must be 1.0
            cur.execute("SELECT '[1,0,0]'::vector <=> '[0,1,0]'::vector;")
            dist_orthogonal = cur.fetchone()[0]
            assert pytest.approx(dist_orthogonal, abs=1e-5) == 1.0


def test_postgres_schema_initialization_idempotency(postgres_repo):
    """Re-executing init_schema must be idempotent and succeed without duplicate table errors."""
    postgres_repo.init_schema()
    postgres_repo.init_schema()
    ok, _, _ = postgres_repo.ping()
    assert ok is True


def test_postgres_repository_save_get_and_batch_get(postgres_repo):
    """Verify write, single read, and batch retrieval across all EvidenceRecord columns."""
    test_id = f"EVID-INT-{uuid.uuid4().hex[:12]}"
    record = EvidenceRecord(
        evidence_id=test_id,
        source_id="fda_recall_bulletin",
        source_url="https://fda.gov/recalls/2026/test",
        publisher="Food and Drug Administration",
        entity_type="drug_recall",
        entity_id="FDA-2026-X99",
        published_at=datetime(2026, 10, 10, 14, 0, 0, tzinfo=timezone.utc),
        fetched_at=datetime(2026, 10, 20, 10, 0, 0, tzinfo=timezone.utc),
        valid_from=datetime(2026, 10, 10, 0, 0, 0, tzinfo=timezone.utc),
        valid_to=datetime(2029, 10, 10, 0, 0, 0, tzinfo=timezone.utc),
        lot_or_barcode="LOT-FDA-9901",
        geo=GeoPoint(type="Point", coordinates=[105.8342, 21.0278], precision_m=5.0),
        raw_artifact_hash="b" * 64,
        extracted_fields={"substance": "Cefuroxime", "severity": "Class I"},
        confidence_components={"freshness": 1.0, "source": 0.98},
        review_status=ReviewStatus.REVIEWED,
    )
    dummy_vec = [0.05] * 1536

    try:
        # Save record
        postgres_repo.save(record, embedding=dummy_vec)

        # Retrieve single record by ID
        fetched = postgres_repo.get_by_id(test_id)
        assert fetched is not None
        assert fetched.evidence_id == test_id
        assert fetched.source_id == "fda_recall_bulletin"
        assert fetched.publisher == "Food and Drug Administration"
        assert fetched.entity_type == "drug_recall"
        assert fetched.lot_or_barcode == "LOT-FDA-9901"
        assert fetched.geo is not None
        assert fetched.geo.coordinates == [105.8342, 21.0278]
        assert fetched.raw_artifact_hash == "b" * 64
        assert fetched.extracted_fields["substance"] == "Cefuroxime"
        assert fetched.review_status == ReviewStatus.REVIEWED

        # Batch retrieve records
        batch = postgres_repo.get_records_by_ids([test_id, "NON-EXISTENT-ID"])
        assert len(batch) == 1
        assert batch[0].evidence_id == test_id

    finally:
        # Clean up
        postgres_repo.delete(test_id)
        assert postgres_repo.get_by_id(test_id) is None


def test_postgres_repository_vector_similarity_search(postgres_repo):
    """Verify search_by_vector returns closest semantic embeddings in ascending order."""
    id_near = f"EVID-NEAR-{uuid.uuid4().hex[:8]}"
    id_far = f"EVID-FAR-{uuid.uuid4().hex[:8]}"

    # Query vector: [1.0, 0.0, 0.0, ...]
    query_vec = [1.0] + [0.0] * 1535

    # Near vector: [0.99, 0.1, 0.0, ...]
    near_vec = [0.99, 0.1] + [0.0] * 1534

    # Far vector: [0.0, 1.0, 0.0, ...]
    far_vec = [0.0, 1.0] + [0.0] * 1534

    rec_near = EvidenceRecord(
        evidence_id=id_near,
        source_id="vector_test",
        publisher="Semantic Search Lab",
        entity_type="product",
        raw_artifact_hash="1" * 64,
        review_status=ReviewStatus.REVIEWED,
    )
    rec_far = EvidenceRecord(
        evidence_id=id_far,
        source_id="vector_test",
        publisher="Semantic Search Lab",
        entity_type="product",
        raw_artifact_hash="2" * 64,
        review_status=ReviewStatus.REVIEWED,
    )

    try:
        postgres_repo.save(rec_near, embedding=near_vec)
        postgres_repo.save(rec_far, embedding=far_vec)

        results = postgres_repo.search_by_vector(query_vec, top_k=2)
        assert len(results) >= 2

        # The nearest vector must appear first with lower cosine distance
        first_rec, first_dist = results[0]
        second_rec, second_dist = results[1]

        assert first_rec.evidence_id == id_near
        assert second_rec.evidence_id == id_far
        assert first_dist < second_dist

    finally:
        postgres_repo.delete(id_near)
        postgres_repo.delete(id_far)


def test_postgres_transaction_rollback_guarantee(postgres_repo, db_url):
    """Verify transaction rollback isolates test operations and leaves zero residual rows."""
    test_id = f"EVID-ROLLBACK-{uuid.uuid4().hex[:8]}"
    import psycopg
    from pgvector.psycopg import register_vector

    with psycopg.connect(db_url) as conn:
        register_vector(conn)
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO evidence_records (evidence_id, source_id, publisher, entity_type, raw_artifact_hash, review_status, fetched_at) "
                "VALUES (%s, 'rollback_test', 'Tester', 'test', '3'*64, 'RAW', CURRENT_TIMESTAMP);",
                (test_id,),
            )
            cur.execute("SELECT evidence_id FROM evidence_records WHERE evidence_id = %s;", (test_id,))
            assert cur.fetchone()[0] == test_id
            # Explicit rollback
            conn.rollback()

    # Outside transaction: must not exist
    record = postgres_repo.get_by_id(test_id)
    assert record is None


def test_postgres_disconnection_and_bad_url_raises_fail_closed():
    """Verify that bad connection URL raises DatabaseConnectionError fail-closed."""
    bad_repo = PostgresEvidenceRepository(
        "postgresql://invalid_user:invalid_pwd@127.0.0.1:9999/nonexistent_db",
        default_connect_timeout=1,
    )
    with pytest.raises(DatabaseConnectionError):
        bad_repo.ping()

    with pytest.raises(DatabaseConnectionError):
        bad_repo.get_by_id("ANY-ID")

    dummy_rec = EvidenceRecord(
        evidence_id="FAIL-CLOSED-01",
        source_id="test",
        publisher="Tester",
        entity_type="test",
        raw_artifact_hash="4" * 64,
        review_status=ReviewStatus.RAW,
    )
    with pytest.raises(DatabaseConnectionError):
        bad_repo.save(dummy_rec)


def test_answer_publisher_integration_with_postgres_repo(postgres_repo):
    """Verify AnswerPublisherService fetches evidence from live PostgreSQL repository."""
    test_id = f"EVID-PUB-{uuid.uuid4().hex[:8]}"
    record = EvidenceRecord(
        evidence_id=test_id,
        source_id="moh_bulletin",
        publisher="Ministry of Health",
        entity_type="safety_notice",
        lot_or_barcode="LOT-LIVE-OK",
        raw_artifact_hash="5" * 64,
        review_status=ReviewStatus.REVIEWED,
    )

    try:
        postgres_repo.save(record)

        publisher = AnswerPublisherService(evidence_repository=postgres_repo)
        req = PublishRequest(
            request_id="req-live-db-01",
            candidate_answer=GroundedAnswer(
                schema_version="1.0",
                answer_id="ans-live-db",
                summary="Sản phẩm hợp chuẩn theo kết quả kiểm định của Bộ Y Tế.",
                claims=[
                    SynthesizedClaim(
                        claim_id="C1",
                        text="Sản phẩm hợp chuẩn theo Bộ Y Tế.",
                        evidence_ids=[test_id],
                    )
                ],
                citations=[
                    GroundedCitation(
                        evidence_id=test_id,
                        source_id="moh_bulletin",
                        publisher="Ministry of Health",
                        excerpt="Sản phẩm hợp chuẩn Bộ Y Tế LOT-LIVE-OK",
                    )
                ],
                match_status=MatchStatus.EXACT_MATCH,
                confidence_score=0.98,
                abstention=False,
            ),
            user_query_context={"user_lot": "LOT-LIVE-OK"},
        )

        resp = publisher.publish_answer(req)
        assert resp.can_publish is True
        assert resp.status == "published"
        assert resp.published_answer is not None

    finally:
        postgres_repo.delete(test_id)
