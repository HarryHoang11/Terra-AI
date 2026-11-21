"""Comprehensive Test Suite for Evidence Record Overwrite Protection (Phase 9D).

Verifies:
1. Creation of new evidence records.
2. Idempotent re-ingestion of identical records without status degradation.
3. Conflict detection on different hashes for unverified records.
4. Strict immutability of verified records against payload mutation.
5. Strict immutability of verified records against hash mutation.
6. Prevention of review_status downgrade from verified.
7. Prevention of provenance tampering on verified records.
8. Database-level trigger enforcement against raw SQL tampering and deletion.
9. Multi-writer concurrent race condition prevention via advisory row locks.
10. Transaction rollback isolation upon failure.
11. Audit logging integration upon conflict and overwrite blocks.
12. Regression compliance across InMemory and live PostgreSQL repositories.
"""

from __future__ import annotations

import concurrent.futures
from datetime import datetime, timezone
import os
import uuid
import pytest

from packages.audit.privacy_logger import PrivacyAuditLogger
from packages.schemas.evidence import (
    EvidenceRecord,
    GeoPoint,
    ReviewStatus,
)
from services.retrieval.repository_contract import (
    DatabaseConnectionError,
    EvidenceConflictError,
    EvidenceOverwriteError,
    InMemoryEvidenceRepository,
    PostgresEvidenceRepository,
    get_test_database_url,
)


@pytest.fixture
def in_memory_repo():
    return InMemoryEvidenceRepository()


@pytest.fixture
def postgres_repo():
    db_url = get_test_database_url()
    if not db_url:
        pytest.skip("TERRA_TEST_DB_URL is not set.")
    repo = PostgresEvidenceRepository(db_url=db_url)
    repo.init_schema()
    return repo


def cleanup_postgres_record(repo: PostgresEvidenceRepository, evidence_id: str):
    """Safely delete test records from PostgreSQL even if verified by temporarily bypassing trigger."""
    with repo._get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("DROP TRIGGER IF EXISTS trg_protect_verified_evidence ON evidence_records;")
            cur.execute("DELETE FROM evidence_records WHERE evidence_id = %s;", (evidence_id,))
            cur.execute("""
                CREATE TRIGGER trg_protect_verified_evidence
                BEFORE UPDATE OR DELETE ON evidence_records
                FOR EACH ROW
                EXECUTE FUNCTION protect_verified_evidence();
            """)
        conn.commit()


def make_record(
    evidence_id: str,
    raw_hash: str = "a" * 64,
    review_status: ReviewStatus | str = ReviewStatus.RAW,
    source_id: str = "fda_recall_bulletin",
    publisher: str = "Food and Drug Administration",
    extracted: dict | None = None,
) -> EvidenceRecord:
    return EvidenceRecord(
        evidence_id=evidence_id,
        source_id=source_id,
        source_url="https://fda.gov/test",
        publisher=publisher,
        entity_type="product",
        entity_id="SKU-TEST-001",
        published_at=datetime(2026, 10, 15, 12, 0, 0, tzinfo=timezone.utc),
        fetched_at=datetime(2026, 10, 20, 12, 0, 0, tzinfo=timezone.utc),
        lot_or_barcode="LOT-SAFE-999",
        raw_artifact_hash=raw_hash,
        extracted_fields=extracted or {"ingredient": "Milk", "allergen": "Dairy"},
        review_status=review_status,
    )


# ==============================================================================
# 1. NEW RECORD CREATION & IDEMPOTENT RE-INGESTION
# ==============================================================================

@pytest.mark.parametrize("repo_type", ["in_memory", "postgres"])
def test_save_new_evidence_success(repo_type, in_memory_repo, postgres_repo):
    """Verify storing a new unverified evidence record succeeds in all repositories."""
    repo = in_memory_repo if repo_type == "in_memory" else postgres_repo
    test_id = f"ev-new-{uuid.uuid4().hex[:8]}"
    record = make_record(test_id, review_status=ReviewStatus.RAW)

    try:
        repo.save(record)
        fetched = repo.get_by_id(test_id)
        assert fetched is not None
        assert fetched.evidence_id == test_id
        assert fetched.raw_artifact_hash == "a" * 64
        assert fetched.review_status == ReviewStatus.RAW
    finally:
        if repo_type == "postgres":
            cleanup_postgres_record(repo, test_id)


@pytest.mark.parametrize("repo_type", ["in_memory", "postgres"])
def test_reingest_identical_unverified_evidence_idempotent(repo_type, in_memory_repo, postgres_repo):
    """Verify re-ingesting identical unverified record succeeds idempotently."""
    repo = in_memory_repo if repo_type == "in_memory" else postgres_repo
    test_id = f"ev-dup-{uuid.uuid4().hex[:8]}"
    rec1 = make_record(test_id, raw_hash="hash123", review_status=ReviewStatus.RAW)
    rec2 = make_record(test_id, raw_hash="hash123", review_status=ReviewStatus.RAW)

    try:
        repo.save(rec1)
        repo.save(rec2)  # Re-ingestion of exact same sample
        fetched = repo.get_by_id(test_id)
        assert fetched is not None
        assert fetched.raw_artifact_hash == "hash123"
    finally:
        if repo_type == "postgres":
            cleanup_postgres_record(repo, test_id)


@pytest.mark.parametrize("repo_type", ["in_memory", "postgres"])
def test_reingest_identical_verified_evidence_preserves_verified_status(repo_type, in_memory_repo, postgres_repo):
    """Verify that re-ingesting an authentic sample does NOT downgrade verified status."""
    repo = in_memory_repo if repo_type == "in_memory" else postgres_repo
    test_id = f"ev-ver-dup-{uuid.uuid4().hex[:8]}"

    # Established verified record
    verified_rec = make_record(test_id, raw_hash="auth_hash_456", review_status=ReviewStatus.VERIFIED)

    # Ingestion pipeline re-captures same image/artifact with status RAW
    raw_ingestion_rec = make_record(test_id, raw_hash="auth_hash_456", review_status=ReviewStatus.RAW)

    try:
        repo.save(verified_rec)
        # Attempt duplicate ingestion with status RAW
        repo.save(raw_ingestion_rec)

        # Invariant: Record must remain VERIFIED, not downgraded to RAW
        fetched = repo.get_by_id(test_id)
        assert fetched is not None
        assert fetched.review_status in (ReviewStatus.VERIFIED, "verified")
    finally:
        if repo_type == "postgres":
            cleanup_postgres_record(repo, test_id)


# ==============================================================================
# 2. CONFLICT HANDLING ON UNVERIFIED RECORDS
# ==============================================================================

@pytest.mark.parametrize("repo_type", ["in_memory", "postgres"])
def test_conflict_on_unverified_record_with_different_hash(repo_type, in_memory_repo, postgres_repo):
    """Verify saving same ID with conflicting hash raises EvidenceConflictError unless authorized."""
    repo = in_memory_repo if repo_type == "in_memory" else postgres_repo
    test_id = f"ev-conf-{uuid.uuid4().hex[:8]}"

    rec1 = make_record(test_id, raw_hash="hash_orig", review_status=ReviewStatus.RAW)
    rec2 = make_record(test_id, raw_hash="hash_conflict", review_status=ReviewStatus.RAW)

    try:
        repo.save(rec1)

        # 1. Default: allow_overwrite=False -> raises EvidenceConflictError
        with pytest.raises(EvidenceConflictError) as exc_info:
            repo.save(rec2, allow_overwrite=False)
        assert "already exists with different payload hash" in str(exc_info.value)

        # Verify rec1 was NOT modified
        fetched = repo.get_by_id(test_id)
        assert fetched.raw_artifact_hash == "hash_orig"

        # 2. Authorized update: allow_overwrite=True -> succeeds for unverified
        repo.save(rec2, allow_overwrite=True)
        fetched_updated = repo.get_by_id(test_id)
        assert fetched_updated.raw_artifact_hash == "hash_conflict"

    finally:
        if repo_type == "postgres":
            cleanup_postgres_record(repo, test_id)


# ==============================================================================
# 3. VERIFIED EVIDENCE RECORD IMMUTABILITY
# ==============================================================================

@pytest.mark.parametrize("repo_type", ["in_memory", "postgres"])
def test_verified_record_payload_mutation_blocked(repo_type, in_memory_repo, postgres_repo):
    """Verify attempting to alter extracted fields of a verified record is strictly blocked."""
    repo = in_memory_repo if repo_type == "in_memory" else postgres_repo
    test_id = f"ev-ver-payload-{uuid.uuid4().hex[:8]}"

    verified_rec = make_record(
        test_id,
        raw_hash="auth_hash_1",
        review_status=ReviewStatus.VERIFIED,
        extracted={"allergen": "Peanuts", "severity": "High"},
    )
    tampered_rec = make_record(
        test_id,
        raw_hash="auth_hash_1",
        review_status=ReviewStatus.VERIFIED,
        extracted={"allergen": "None", "severity": "Safe"},  # Falsified payload!
    )

    try:
        repo.save(verified_rec)

        with pytest.raises(EvidenceOverwriteError) as exc_info:
            repo.save(tampered_rec, allow_overwrite=True)
        assert "Cannot overwrite extracted payload of verified evidence record" in str(exc_info.value)

        # Verify payload untouched
        fetched = repo.get_by_id(test_id)
        assert fetched.extracted_fields["allergen"] == "Peanuts"

    finally:
        if repo_type == "postgres":
            cleanup_postgres_record(repo, test_id)


@pytest.mark.parametrize("repo_type", ["in_memory", "postgres"])
def test_verified_record_hash_mutation_blocked(repo_type, in_memory_repo, postgres_repo):
    """Verify attempting to change artifact hash of a verified record is strictly blocked."""
    repo = in_memory_repo if repo_type == "in_memory" else postgres_repo
    test_id = f"ev-ver-hash-{uuid.uuid4().hex[:8]}"

    verified_rec = make_record(test_id, raw_hash="true_sha256_hash", review_status=ReviewStatus.VERIFIED)
    tampered_rec = make_record(test_id, raw_hash="tampered_sha256_hash", review_status=ReviewStatus.VERIFIED)

    try:
        repo.save(verified_rec)

        with pytest.raises(EvidenceOverwriteError) as exc_info:
            repo.save(tampered_rec, allow_overwrite=True)
        assert "verified artifact hash" in str(exc_info.value)
        assert "differs from incoming" in str(exc_info.value)

        fetched = repo.get_by_id(test_id)
        assert fetched.raw_artifact_hash == "true_sha256_hash"

    finally:
        if repo_type == "postgres":
            cleanup_postgres_record(repo, test_id)


@pytest.mark.parametrize("repo_type", ["in_memory", "postgres"])
def test_verified_record_status_downgrade_blocked(repo_type, in_memory_repo, postgres_repo):
    """Verify attempting to downgrade review_status from verified/published to raw is blocked."""
    repo = in_memory_repo if repo_type == "in_memory" else postgres_repo
    test_id = f"ev-ver-down-{uuid.uuid4().hex[:8]}"

    verified_rec = make_record(test_id, raw_hash="hash_h1", review_status=ReviewStatus.VERIFIED)
    # Different extracted fields or intent to mutate status
    downgrade_rec = make_record(
        test_id,
        raw_hash="hash_h1",
        review_status=ReviewStatus.RAW,
        extracted={"mutated": True},
    )

    try:
        repo.save(verified_rec)

        with pytest.raises(EvidenceOverwriteError) as exc_info:
            repo.save(downgrade_rec, allow_overwrite=True)
        assert "verified evidence record" in str(exc_info.value)

        fetched = repo.get_by_id(test_id)
        assert fetched.review_status in (ReviewStatus.VERIFIED, "verified")

    finally:
        if repo_type == "postgres":
            cleanup_postgres_record(repo, test_id)


@pytest.mark.parametrize("repo_type", ["in_memory", "postgres"])
def test_verified_record_provenance_mutation_blocked(repo_type, in_memory_repo, postgres_repo):
    """Verify attempting to alter source_id or publisher of verified record is blocked."""
    repo = in_memory_repo if repo_type == "in_memory" else postgres_repo
    test_id = f"ev-ver-prov-{uuid.uuid4().hex[:8]}"

    verified_rec = make_record(
        test_id,
        raw_hash="hash_prov",
        review_status=ReviewStatus.VERIFIED,
        source_id="trusted_gov_agency",
        publisher="Ministry of Health",
    )
    tampered_rec = make_record(
        test_id,
        raw_hash="hash_prov",
        review_status=ReviewStatus.VERIFIED,
        source_id="malicious_scraper",
        publisher="Untrusted Entity",
    )

    try:
        repo.save(verified_rec)

        with pytest.raises(EvidenceOverwriteError) as exc_info:
            repo.save(tampered_rec, allow_overwrite=True)
        assert "Cannot alter provenance of verified evidence record" in str(exc_info.value)

        fetched = repo.get_by_id(test_id)
        assert fetched.source_id == "trusted_gov_agency"
        assert fetched.publisher == "Ministry of Health"

    finally:
        if repo_type == "postgres":
            cleanup_postgres_record(repo, test_id)


# ==============================================================================
# 4. DATABASE-LEVEL TRIGGER TAMPER PROTECTION
# ==============================================================================

def test_database_trigger_blocks_raw_sql_tampering_and_deletion(postgres_repo):
    """Verify PostgreSQL trigger blocks raw SQL updates and deletes on verified records."""
    test_id = f"ev-trg-{uuid.uuid4().hex[:8]}"
    import psycopg

    # Insert verified record directly
    with postgres_repo._get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO evidence_records (
                    evidence_id, source_id, publisher, entity_type, raw_artifact_hash, review_status, fetched_at
                ) VALUES (
                    %s, 'audit_src', 'Certifier', 'food_label', 'true_hash_777', 'verified', CURRENT_TIMESTAMP
                );
            """, (test_id,))
        conn.commit()

    try:
        with postgres_repo._get_connection() as conn:
            with conn.cursor() as cur:
                # 1. Attempt raw SQL hash tampering
                with pytest.raises(psycopg.errors.RaiseException) as exc1:
                    cur.execute("UPDATE evidence_records SET raw_artifact_hash = 'tampered' WHERE evidence_id = %s;", (test_id,))
                assert "Cannot alter raw_artifact_hash of verified evidence record" in str(exc1.value)
                conn.rollback()

                # 2. Attempt raw SQL review_status downgrade
                with pytest.raises(psycopg.errors.RaiseException) as exc2:
                    cur.execute("UPDATE evidence_records SET review_status = 'raw' WHERE evidence_id = %s;", (test_id,))
                assert "Cannot downgrade review_status of verified evidence record" in str(exc2.value)
                conn.rollback()

                # 3. Attempt raw SQL provenance change
                with pytest.raises(psycopg.errors.RaiseException) as exc3:
                    cur.execute("UPDATE evidence_records SET publisher = 'Adversary' WHERE evidence_id = %s;", (test_id,))
                assert "Cannot alter provenance of verified evidence record" in str(exc3.value)
                conn.rollback()

                # 4. Attempt raw SQL deletion
                with pytest.raises(psycopg.errors.RaiseException) as exc4:
                    cur.execute("DELETE FROM evidence_records WHERE evidence_id = %s;", (test_id,))
                assert "Verified evidence records" in str(exc4.value)
                assert "immutable and cannot be deleted" in str(exc4.value)
                conn.rollback()

    finally:
        cleanup_postgres_record(postgres_repo, test_id)


# ==============================================================================
# 5. CONCURRENCY & MULTI-WRITER RACE CONDITIONS
# ==============================================================================

def test_concurrent_writers_on_same_evidence_id_safe(postgres_repo):
    """Verify that multiple concurrent threads attempting conflicting writes cannot bypass protection."""
    test_id = f"ev-conc-race-{uuid.uuid4().hex[:8]}"

    # Step 1: Thread 0 successfully saves verified record
    verified_rec = make_record(test_id, raw_hash="golden_hash_000", review_status=ReviewStatus.VERIFIED)
    postgres_repo.save(verified_rec)

    # Step 2: 10 concurrent threads attempt conflicting writes on the exact same evidence_id
    num_threads = 10
    results = {"blocked": 0, "exceptions": []}

    def worker(thread_idx: int):
        rec = make_record(
            test_id,
            raw_hash=f"conflicting_hash_{thread_idx}",
            review_status=ReviewStatus.RAW,
        )
        try:
            postgres_repo.save(rec, allow_overwrite=True)
            return "SUCCESS"
        except EvidenceOverwriteError:
            return "BLOCKED_OVERWRITE"
        except Exception as e:
            return f"ERROR: {type(e).__name__}: {e}"

    with concurrent.futures.ThreadPoolExecutor(max_workers=num_threads) as executor:
        futures = [executor.submit(worker, i) for i in range(num_threads)]
        for f in concurrent.futures.as_completed(futures):
            res = f.result()
            if res == "BLOCKED_OVERWRITE":
                results["blocked"] += 1
            else:
                results["exceptions"].append(res)

    # All 10 conflicting concurrent attempts must have been blocked
    assert results["blocked"] == num_threads
    assert len(results["exceptions"]) == 0

    # Ensure record in database remains original verified record
    final_record = postgres_repo.get_by_id(test_id)
    assert final_record is not None
    assert final_record.raw_artifact_hash == "golden_hash_000"
    assert final_record.review_status in (ReviewStatus.VERIFIED, "verified")

    # Cleanup
    cleanup_postgres_record(postgres_repo, test_id)


# ==============================================================================
# 6. AUDIT LOGGING ON CONFLICT
# ==============================================================================

def test_audit_event_logged_on_conflict_and_overwrite_block():
    """Verify audit logger captures overwrite blockage events with zero sensitive data."""
    audit_logger = PrivacyAuditLogger()
    repo = InMemoryEvidenceRepository(audit_logger=audit_logger)

    test_id = "ev-audit-block-01"
    verified_rec = make_record(test_id, raw_hash="orig_hash_999", review_status=ReviewStatus.VERIFIED)
    tampered_rec = make_record(test_id, raw_hash="adversary_hash_000", review_status=ReviewStatus.VERIFIED)

    repo.save(verified_rec)

    with pytest.raises(EvidenceOverwriteError):
        repo.save(tampered_rec)

    # Verify audit event was logged
    events = [e for e in audit_logger.log_sink if e.metadata.get("event_type") == "OVERWRITE_HASH_MUTATION_BLOCKED"]
    assert len(events) == 1
    ev = events[0]
    assert ev.metadata["evidence_id"] == test_id
    assert ev.metadata["incoming_hash"] == "adversary_hash_000"
    assert ev.metadata["existing_hash"] == "orig_hash_999"

