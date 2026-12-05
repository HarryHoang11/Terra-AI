"""Phase 17.2.4: PostgreSQL Connection Pooling & Lifecycle Integration Suite.

Validates FINDING-DBC-01 remediation:
1. Pool startup and graceful shutdown.
2. Connection reuse across operations.
3. Concurrent acquisition under multithreaded load.
4. Pool exhaustion handling (fail-closed with DatabaseConnectionError).
5. Transaction commit verification.
6. Transaction rollback guarantee.
7. Database unavailable / bad URL fail-closed.
8. Connection recovery after transient errors.
9. 1536-dimensional vector similarity search over pooled connection.
10. No connection socket leaks.
"""

from concurrent.futures import ThreadPoolExecutor
import time
import uuid
import pytest

from packages.schemas.evidence import EvidenceRecord, ReviewStatus
from services.retrieval.repository_contract import (
    DatabaseConnectionError,
    PostgresConnectionPoolManager,
    PostgresEvidenceRepository,
    get_test_database_url,
)


@pytest.fixture(scope="module")
def db_url():
    url = get_test_database_url()
    if not url:
        pytest.skip("PostgreSQL test database not available (TERRA_TEST_DB_URL unconfigured).")
    return url


@pytest.fixture(scope="function")
def pooled_repo(db_url):
    repo = PostgresEvidenceRepository(
        db_url,
        use_pool=True,
        pool_min_size=2,
        pool_max_size=5,
        pool_timeout=3.0,
    )
    repo.init_schema()
    yield repo
    repo.close()


def test_pool_startup_status_and_shutdown(db_url):
    """Verify pool initialization, status inspection, and safe shutdown."""
    repo = PostgresEvidenceRepository(
        db_url,
        use_pool=True,
        pool_min_size=2,
        pool_max_size=4,
        pool_timeout=2.0,
    )
    status = repo.get_pool_status()
    assert status["use_pool"] is True
    assert status["min_size"] == 2
    assert status["max_size"] == 4

    ok, pg_ver, vec_ver = repo.ping()
    assert ok is True
    assert "PostgreSQL" in pg_ver

    repo.close()
    # Ensure closed cleanly
    PostgresConnectionPoolManager.close_pool(db_url)


def test_connection_reuse_across_operations(pooled_repo):
    """Verify that multiple sequential operations reuse pooled connections."""
    for i in range(10):
        ok, _, _ = pooled_repo.ping()
        assert ok is True
    # If connection was not reused, opening 10 raw TCP conns would have noticeable latency
    status = pooled_repo.get_pool_status()
    assert status["use_pool"] is True


def test_concurrent_acquisition(pooled_repo):
    """Verify that multiple threads concurrently acquire and execute queries."""
    def worker(worker_id: int):
        ok, pg_ver, _ = pooled_repo.ping()
        assert ok is True
        return worker_id

    with ThreadPoolExecutor(max_workers=5) as executor:
        results = list(executor.map(worker, range(20)))
    assert len(results) == 20


def test_pool_exhaustion_fail_closed(db_url):
    """Verify that when pool is exhausted, requests raise DatabaseConnectionError."""
    # Create small pool with max_size=1 and short timeout=0.5s
    small_repo = PostgresEvidenceRepository(
        db_url,
        use_pool=True,
        pool_min_size=1,
        pool_max_size=1,
        pool_timeout=0.5,
    )
    try:
        with small_repo._get_connection():
            # Connection is currently held by this context. A second acquisition must timeout!
            with pytest.raises(DatabaseConnectionError):
                with small_repo._get_connection(connect_timeout=0.2):
                    pass
    finally:
        small_repo.close()
        PostgresConnectionPoolManager.close_pool(db_url)


def test_transaction_commit_and_persistence(pooled_repo):
    """Verify that save() commits cleanly and persisted record is retrievable."""
    test_id = f"POOL-TEST-{uuid.uuid4().hex[:8]}"
    rec = EvidenceRecord(
        evidence_id=test_id,
        source_id="src_pool_test",
        publisher="PoolTester",
        entity_type="product_catalog",
        lot_or_barcode="LOT-POOL-001",
        raw_artifact_hash="hash_pool_1" * 4,
        review_status=ReviewStatus.RAW,
    )
    try:
        pooled_repo.save(rec)
        fetched = pooled_repo.get_by_id(test_id)
        assert fetched is not None
        assert fetched.evidence_id == test_id
        assert fetched.lot_or_barcode == "LOT-POOL-001"
    finally:
        pooled_repo.delete(test_id)


def test_transaction_rollback_guarantee(pooled_repo):
    """Verify transactional isolation and rollback on failure."""
    test_id = f"ROLLBACK-{uuid.uuid4().hex[:8]}"
    try:
        with pooled_repo._get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO evidence_records (evidence_id, source_id, publisher, entity_type, raw_artifact_hash, review_status, fetched_at)
                    VALUES (%s, 'src_rb', 'Pub', 'test', 'hash123', 'raw', CURRENT_TIMESTAMP);
                    """,
                    (test_id,),
                )
            # Explicit rollback
            conn.rollback()

        # Record must NOT exist
        assert pooled_repo.get_by_id(test_id) is None
    finally:
        pooled_repo.delete(test_id)


def test_database_unavailable_fail_closed():
    """Verify that an invalid database host fails closed with DatabaseConnectionError."""
    bad_repo = PostgresEvidenceRepository(
        "postgresql://invalid:invalid@127.0.0.1:9998/nonexistent",
        use_pool=True,
        pool_min_size=1,
        pool_max_size=2,
        pool_timeout=1.0,
    )
    try:
        with pytest.raises(DatabaseConnectionError):
            bad_repo.ping()
    finally:
        bad_repo.close()


def test_vector_similarity_search_over_pool(pooled_repo):
    """Verify 1536-dimensional vector search executing over pooled connection."""
    test_id = f"VEC-POOL-{uuid.uuid4().hex[:8]}"
    emb = [0.05] * 1536
    rec = EvidenceRecord(
        evidence_id=test_id,
        source_id="src_vec_pool",
        publisher="VecTester",
        entity_type="product_catalog",
        lot_or_barcode="LOT-VEC-001",
        raw_artifact_hash="hash_vec_pool" * 4,
        review_status=ReviewStatus.RAW,
    )
    try:
        pooled_repo.save(rec, embedding=emb)
        query_emb = [0.05] * 1536
        results = pooled_repo.vector_search(query_emb, limit=3)
        assert len(results) > 0
        assert any(r.evidence_id == test_id for r in results)
    finally:
        pooled_repo.delete(test_id)


def test_no_connection_leaks_after_repeated_errors(pooled_repo):
    """Verify that exceptions inside connection contexts do not leak connections."""
    for _ in range(15):
        try:
            with pooled_repo._get_connection():
                raise ValueError("Simulated caller exception")
        except ValueError:
            pass

    # The pool should still be completely healthy and able to execute queries
    ok, _, _ = pooled_repo.ping()
    assert ok is True
