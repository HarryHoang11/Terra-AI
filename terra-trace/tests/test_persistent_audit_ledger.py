"""Comprehensive Unit and Integration Tests for Persistent Audit Ledger (Phase 9C).

Verifies durability, process-restart rehydration, cryptographic tamper-evidence,
database-enforced immutability, concurrency safety, and fail-closed security.
"""

from __future__ import annotations

import concurrent.futures
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import pytest
from typing import Generator

from packages.audit.privacy_logger import (
    AuditLogEntry,
    AuditLedgerCheckpoint,
    PrivacyAuditLogger,
    GENESIS_HASH,
)
from packages.audit.storage_backend import (
    AuditChainIntegrityError,
    AuditPersistenceError,
    InMemoryAuditBackend,
    JsonlAuditBackend,
    PostgresAuditBackend,
    sanitize_db_credentials,
)
from services.retrieval.repository_contract import get_test_database_url


# ==============================================================================
# FIXTURES
# ==============================================================================

@pytest.fixture
def temp_jsonl_path(tmp_path: Path) -> Path:
    """Provide an isolated temporary JSONL file path."""
    return tmp_path / "test_audit_ledger.jsonl"


@pytest.fixture
def clean_postgres_audit():
    """Ensure audit_log_entries table in terra_ai_test is clean before and after test."""
    db_url = get_test_database_url()
    if not db_url:
        pytest.skip("PostgreSQL test database URL not configured (TERRA_TEST_DB_URL).")

    import psycopg
    backend = PostgresAuditBackend(db_url=db_url, auto_init=True)

    # Clean before test
    with psycopg.connect(db_url) as conn:
        with conn.cursor() as cur:
            cur.execute("DROP TRIGGER IF EXISTS trg_prevent_audit_log_modification ON audit_log_entries;")
            cur.execute("TRUNCATE TABLE audit_log_entries RESTART IDENTITY;")
            cur.execute("""
                CREATE TRIGGER trg_prevent_audit_log_modification
                BEFORE UPDATE OR DELETE ON audit_log_entries
                FOR EACH ROW
                EXECUTE FUNCTION prevent_audit_log_modification();
            """)
        conn.commit()

    yield backend

    # Clean after test
    with psycopg.connect(db_url) as conn:
        with conn.cursor() as cur:
            cur.execute("DROP TRIGGER IF EXISTS trg_prevent_audit_log_modification ON audit_log_entries;")
            cur.execute("TRUNCATE TABLE audit_log_entries RESTART IDENTITY;")
            cur.execute("""
                CREATE TRIGGER trg_prevent_audit_log_modification
                BEFORE UPDATE OR DELETE ON audit_log_entries
                FOR EACH ROW
                EXECUTE FUNCTION prevent_audit_log_modification();
            """)
        conn.commit()


# ==============================================================================
# 1. JSONL PERSISTENCE & DURABILITY TESTS
# ==============================================================================

def test_jsonl_backend_append_and_persistence(temp_jsonl_path: Path):
    """Verify JSONL backend records entries to disk with valid cryptographic digests."""
    backend = JsonlAuditBackend(file_path=temp_jsonl_path)
    logger = PrivacyAuditLogger(backend=backend)

    e1 = logger.record_event("req-01", "router", "User query about product safety.")
    e2 = logger.record_event("req-02", "verifier", "Verification completed with PASS.")

    assert len(logger.log_sink) == 2
    assert temp_jsonl_path.exists()
    assert temp_jsonl_path.stat().st_size > 0

    # Verify storage integrity
    valid, msg = logger.verify_storage_integrity()
    assert valid is True
    assert "2 entries" in msg


def test_jsonl_restart_and_rehydrate(temp_jsonl_path: Path):
    """Verify that a new logger instance rehydrates full state after simulated process restart."""
    # Process 1 writes 3 events
    backend1 = JsonlAuditBackend(file_path=temp_jsonl_path)
    logger1 = PrivacyAuditLogger(backend=backend1)
    logger1.record_event("req-p1-1", "router", "Step 1 in process 1")
    logger1.record_event("req-p1-2", "planner", "Step 2 in process 1")
    e3 = logger1.record_event("req-p1-3", "executor", "Step 3 in process 1")

    # Simulate Process 1 exit and garbage collection
    del logger1
    del backend1

    # Process 2 starts up pointing to the same file
    backend2 = JsonlAuditBackend(file_path=temp_jsonl_path)
    logger2 = PrivacyAuditLogger(backend=backend2)

    # Rehydrated state verification
    assert len(logger2.log_sink) == 3
    assert logger2.log_sink[-1].audit_id == e3.audit_id
    assert logger2.log_sink[-1].payload_sha256 == e3.payload_sha256
    assert logger2.verify_chain_integrity() is True

    # Process 2 appends new event continuing the existing chain
    e4 = logger2.record_event("req-p2-4", "publisher", "Step 4 in process 2")
    assert e4.prev_hash == e3.payload_sha256
    assert len(logger2.log_sink) == 4
    assert logger2.verify_chain_integrity() is True
    assert logger2.verify_storage_integrity()[0] is True


def test_jsonl_tamper_detection(temp_jsonl_path: Path):
    """Verify that directly modifying a line in the JSONL file is detected as corruption."""
    backend = JsonlAuditBackend(file_path=temp_jsonl_path)
    logger = PrivacyAuditLogger(backend=backend)
    logger.record_event("req-1", "router", "Authentic audit record 1")
    logger.record_event("req-2", "verifier", "Authentic audit record 2")
    logger.record_event("req-3", "publisher", "Authentic audit record 3")

    # Attacker alters the second line in the JSONL file
    lines = temp_jsonl_path.read_text(encoding="utf-8").splitlines()
    entry2_data = json.loads(lines[1])
    entry2_data["sanitized_text"] = "Falsified adversary verdict"
    lines[1] = json.dumps(entry2_data)
    temp_jsonl_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    # Verification must catch the tamper
    valid, msg = backend.verify_integrity()
    assert valid is False
    assert "Digest mismatch" in msg or "Chain broken" in msg


def test_jsonl_missing_entry_detection(temp_jsonl_path: Path):
    """Verify that deleting a line from the JSONL file is caught as broken hash linkage."""
    backend = JsonlAuditBackend(file_path=temp_jsonl_path)
    logger = PrivacyAuditLogger(backend=backend)
    logger.record_event("req-1", "router", "Event 1")
    logger.record_event("req-2", "router", "Event 2")
    logger.record_event("req-3", "router", "Event 3")

    # Attacker deletes entry 2
    lines = temp_jsonl_path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 3
    del lines[1]
    temp_jsonl_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    valid, msg = backend.verify_integrity()
    assert valid is False
    assert "Chain broken" in msg


# ==============================================================================
# 2. POSTGRESQL PERSISTENCE & IMMUTABILITY TESTS
# ==============================================================================

def test_postgres_backend_append_and_read(clean_postgres_audit: PostgresAuditBackend):
    """Verify PostgreSQL audit backend records and retrieves entries accurately."""
    backend = clean_postgres_audit
    logger = PrivacyAuditLogger(backend=backend)

    e1 = logger.record_event("req-pg-01", "router", "Query received from user")
    e2 = logger.record_event("req-pg-02", "executor", "Execution plan step completed")

    entries = backend.fetch_all()
    assert len(entries) == 2
    assert entries[0].audit_id == e1.audit_id
    assert entries[0].sanitized_text == "Query received from user"
    assert entries[1].prev_hash == e1.payload_sha256
    assert entries[1].payload_sha256 == e2.payload_sha256


def test_postgres_restart_and_rehydrate(clean_postgres_audit: PostgresAuditBackend):
    """Verify state rehydration across process restarts with PostgreSQL backend."""
    backend1 = clean_postgres_audit
    logger1 = PrivacyAuditLogger(backend=backend1)
    logger1.record_event("req-1", "router", "Phase 1 event")
    logger1.record_event("req-2", "verifier", "Phase 2 event")
    e3 = logger1.record_event("req-3", "publisher", "Phase 3 event")

    # Simulate restart
    del logger1

    logger2 = PrivacyAuditLogger(backend=backend1)
    assert len(logger2.log_sink) == 3
    assert logger2.log_sink[-1].audit_id == e3.audit_id
    assert logger2.verify_chain_integrity() is True
    assert logger2.verify_storage_integrity()[0] is True

    # Continue appending
    e4 = logger2.record_event("req-4", "audit", "Phase 4 resumed event")
    assert e4.prev_hash == e3.payload_sha256
    assert len(logger2.log_sink) == 4
    assert logger2.verify_chain_integrity() is True
    assert logger2.verify_storage_integrity()[0] is True


def test_postgres_ordering_and_sequence_continuity(clean_postgres_audit: PostgresAuditBackend):
    """Verify strict sequence numbering starts at 1 and increments by 1 with no gaps."""
    backend = clean_postgres_audit
    logger = PrivacyAuditLogger(backend=backend)

    for i in range(1, 6):
        logger.record_event(f"req-seq-{i}", "orchestrator", f"Sequential step {i}")

    import psycopg
    with psycopg.connect(backend.db_url) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT sequence_number FROM audit_log_entries ORDER BY sequence_number ASC;")
            sequences = [r[0] for r in cur.fetchall()]

    assert sequences == [1, 2, 3, 4, 5]
    valid, msg = backend.verify_integrity()
    assert valid is True
    assert "5 entries" in msg


def test_postgres_immutability_trigger_blocks_update_and_delete(clean_postgres_audit: PostgresAuditBackend):
    """Verify database-level trigger strictly forbids UPDATE and DELETE operations."""
    backend = clean_postgres_audit
    logger = PrivacyAuditLogger(backend=backend)
    entry = logger.record_event("req-immut-01", "verifier", "Protected audit entry")

    import psycopg
    with psycopg.connect(backend.db_url) as conn:
        with conn.cursor() as cur:
            # 1. Attempt UPDATE
            with pytest.raises(psycopg.errors.RaiseException) as exc_update:
                cur.execute(
                    "UPDATE audit_log_entries SET sanitized_text = 'tampered' WHERE audit_id = %s;",
                    (entry.audit_id,),
                )
            assert "strictly append-only" in str(exc_update.value)
            conn.rollback()

            # 2. Attempt DELETE
            with pytest.raises(psycopg.errors.RaiseException) as exc_delete:
                cur.execute(
                    "DELETE FROM audit_log_entries WHERE audit_id = %s;",
                    (entry.audit_id,),
                )
            assert "strictly append-only" in str(exc_delete.value)
            conn.rollback()


def test_postgres_detects_sequence_gap_or_tampering(clean_postgres_audit: PostgresAuditBackend):
    """Verify integrity check catches sequence gaps if an entry was dropped behind trigger."""
    backend = clean_postgres_audit
    logger = PrivacyAuditLogger(backend=backend)
    logger.record_event("req-1", "router", "Event 1")
    logger.record_event("req-2", "executor", "Event 2")
    logger.record_event("req-3", "verifier", "Event 3")

    import psycopg
    # Adversary with DB superuser drops trigger, deletes middle row, and restores trigger
    with psycopg.connect(backend.db_url) as conn:
        with conn.cursor() as cur:
            cur.execute("DROP TRIGGER trg_prevent_audit_log_modification ON audit_log_entries;")
            cur.execute("DELETE FROM audit_log_entries WHERE sequence_number = 2;")
            cur.execute("""
                CREATE TRIGGER trg_prevent_audit_log_modification
                BEFORE UPDATE OR DELETE ON audit_log_entries
                FOR EACH ROW
                EXECUTE FUNCTION prevent_audit_log_modification();
            """)
        conn.commit()

    # Storage integrity verification must immediately detect the sequence gap
    valid, msg = backend.verify_integrity()
    assert valid is False
    assert "Sequence gap detected" in msg or "Hash chain linkage broken" in msg


# ==============================================================================
# 3. CONCURRENCY & MULTI-WRITER TESTS
# ==============================================================================

def test_concurrent_writes_produce_valid_linear_chain(clean_postgres_audit: PostgresAuditBackend):
    """Verify that multiple concurrent threads appending events produce a single linear chain."""
    backend = clean_postgres_audit
    logger = PrivacyAuditLogger(backend=backend)

    num_threads = 5
    events_per_thread = 4
    total_events = num_threads * events_per_thread

    def worker(thread_id: int):
        for step in range(events_per_thread):
            logger.record_event(
                request_id=f"thread-{thread_id}-step-{step}",
                component="worker",
                raw_text=f"Thread {thread_id} action {step}",
                metadata={"thread": thread_id, "step": step},
            )

    with concurrent.futures.ThreadPoolExecutor(max_workers=num_threads) as executor:
        futures = [executor.submit(worker, t) for t in range(num_threads)]
        for f in concurrent.futures.as_completed(futures):
            f.result()

    assert backend.get_count() == total_events

    # Verify linear chain and sequence continuity
    valid, msg = backend.verify_integrity()
    assert valid is True
    assert f"{total_events} entries" in msg


# ==============================================================================
# 4. FAIL-CLOSED AND SECURITY TESTS
# ==============================================================================

def test_fail_closed_on_database_disconnect():
    """Verify that if database is unreachable, record_event fails closed with AuditPersistenceError."""
    # Point to an unreachable port
    unreachable_backend = PostgresAuditBackend(
        db_url="postgresql://postgres:secret@127.0.0.1:59999/nonexistent",
        connect_timeout=1,
        auto_init=False,
    )
    logger = PrivacyAuditLogger(backend=unreachable_backend, fail_closed_on_storage_error=True)

    with pytest.raises(AuditPersistenceError):
        logger.record_event("req-fail-01", "router", "Critical audit event")

    # Ensure event was NOT committed to memory when persistence failed
    assert len(logger.log_sink) == 0


def test_zero_secret_or_pii_leakage_in_storage(clean_postgres_audit: PostgresAuditBackend, temp_jsonl_path: Path):
    """Verify that sensitive identifiers and credentials are never stored in plain text."""
    # Test JSONL
    jsonl_logger = PrivacyAuditLogger(backend=JsonlAuditBackend(file_path=temp_jsonl_path))
    jsonl_logger.record_event(
        "req-pii-01",
        "router",
        "User 0912345678 with CCCD 079201004567 and email alice@terra.vn purchased product.",
    )
    jsonl_content = temp_jsonl_path.read_text(encoding="utf-8")
    assert "0912345678" not in jsonl_content
    assert "079201004567" not in jsonl_content
    assert "alice@terra.vn" not in jsonl_content
    assert "[REDACTED_PHONE]" in jsonl_content
    assert "[REDACTED_NATIONAL_ID]" in jsonl_content
    assert "[REDACTED_EMAIL]" in jsonl_content

    # Test PostgreSQL
    pg_logger = PrivacyAuditLogger(backend=clean_postgres_audit)
    pg_logger.record_event(
        "req-pii-02",
        "router",
        "User with card 4111-2222-3333-4444 and phone +84908123456 requested refund.",
    )
    entries = clean_postgres_audit.fetch_all()
    assert len(entries) == 1
    assert "4111-2222-3333-4444" not in entries[0].sanitized_text
    assert "+84908123456" not in entries[0].sanitized_text
    assert "[REDACTED_CARD]" in entries[0].sanitized_text
    assert "[REDACTED_PHONE]" in entries[0].sanitized_text


# ==============================================================================
# 5. ORCHESTRATOR END-TO-END INTEGRATION TEST
# ==============================================================================

def test_compound_orchestrator_integration_with_persistent_audit(clean_postgres_audit: PostgresAuditBackend):
    """Verify CompoundAISystem with persistent audit records execution lifecycle to PostgreSQL."""
    from packages.orchestrator.compound_system import CompoundAISystem
    from packages.schemas.router import RouterInputEnvelope

    backend = clean_postgres_audit
    audit_logger = PrivacyAuditLogger(backend=backend)

    system = CompoundAISystem(audit_logger=audit_logger)

    envelope = RouterInputEnvelope(
        request_id="req-orch-persist-01",
        user_query="Kiểm tra an toàn thực phẩm lô hàng LOT-V999.",
        metadata={"domain": "food_safety", "lot_or_barcode": "LOT-V999"},
    )

    response = system.process(envelope)

    # Verify events were written into PostgreSQL
    count = backend.get_count()
    assert count > 0
    assert response.audit_event_count == count

    # Verify cryptographic chain
    valid, msg = backend.verify_integrity()
    assert valid is True
    assert f"{count} entries" in msg
