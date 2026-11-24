"""
Phase 17.5 - Production Resilience & Audit Immutability Test Suite.
Exhaustively validates:
1. Immutability Trigger: Blocks direct SQL UPDATE and DELETE operations.
2. Cryptographic Tamper Detection: Detects forced row modifications (simulated superuser bypass).
3. Middle Record Deletion: Detects sequence continuity gaps.
4. Transaction Durability & Rollback: Mid-transaction exceptions leave no broken hashes or orphaned entries.
5. Abrupt Connection Termination: Mid-transaction connection drops roll back cleanly.
6. Unique Constraint Enforcement: Prevents duplicate audit_id insertion.
7. End-to-End Chain Continuity: Verifies full cryptographic integrity across sequential appends.
"""

import os
import uuid
import hashlib
import pytest
from datetime import datetime, timezone
import psycopg

from packages.audit.storage_backend import (
    PostgresAuditBackend,
    AuditPersistenceError,
    get_audit_ledger_ddl,
    GENESIS_HASH,
)
from packages.audit.privacy_logger import PrivacyAuditLogger

DB_URL = os.getenv(
    "TERRA_AUDIT_DB_URL",
    os.getenv("TERRA_TEST_DB_URL", "postgresql://postgres:Hoang@127.0.0.1:2402/terra_ai_test"),
)


@pytest.fixture(scope="function")
def isolated_audit_backend():
    """Provides a fresh, isolated PostgreSQL audit ledger table for tamper-testing."""
    table_name = f"audit_tamper_{uuid.uuid4().hex[:8]}"
    ddl = get_audit_ledger_ddl(table_name)

    # Create isolated table
    with psycopg.connect(DB_URL) as conn:
        with conn.cursor() as cur:
            cur.execute(ddl)
        conn.commit()

    backend = PostgresAuditBackend(db_url=DB_URL, table_name=table_name, use_pool=True)

    yield backend, table_name

    # Teardown: drop isolated test table
    backend.close()
    try:
        with psycopg.connect(DB_URL) as conn:
            with conn.cursor() as cur:
                cur.execute(f"DROP TABLE IF EXISTS {table_name} CASCADE;")
                cur.execute(f"DROP FUNCTION IF EXISTS prevent_{table_name}_modification CASCADE;")
            conn.commit()
    except Exception:
        pass


class TestAuditTamperResistance:

    def test_immutability_trigger_blocks_update(self, isolated_audit_backend):
        """Verify the PostgreSQL trigger strictly rejects any UPDATE operation."""
        backend, table_name = isolated_audit_backend

        # Append valid entry
        entry = backend.append_event(
            request_id="req-immut-01",
            component="test_runner",
            sanitized_text="Clean transaction data",
            redaction_count=0,
            contains_pii=False,
            metadata={"phase": "17.5"},
        )
        assert entry.audit_id.startswith("audit-")
        assert backend.get_count() == 1

        # Attempt direct SQL UPDATE on the row
        with pytest.raises(psycopg.errors.RaiseException) as exc_info:
            with psycopg.connect(DB_URL) as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        f"UPDATE {table_name} SET sanitized_text = 'Tampered text' WHERE audit_id = %s;",
                        (entry.audit_id,),
                    )
                conn.commit()

        assert "strictly append-only: UPDATE and DELETE operations are forbidden" in str(exc_info.value)

        # Confirm data was NOT modified
        records = backend.fetch_all()
        assert len(records) == 1
        assert records[0].sanitized_text == "Clean transaction data"

    def test_immutability_trigger_blocks_delete(self, isolated_audit_backend):
        """Verify the PostgreSQL trigger strictly rejects any DELETE operation."""
        backend, table_name = isolated_audit_backend

        backend.append_event(
            request_id="req-immut-02",
            component="test_runner",
            sanitized_text="Critical compliance record",
            redaction_count=0,
            contains_pii=False,
            metadata={"phase": "17.5"},
        )

        # Attempt direct SQL DELETE
        with pytest.raises(psycopg.errors.RaiseException) as exc_info:
            with psycopg.connect(DB_URL) as conn:
                with conn.cursor() as cur:
                    cur.execute(f"DELETE FROM {table_name} WHERE sequence_number = 1;")
                conn.commit()

        assert "strictly append-only: UPDATE and DELETE operations are forbidden" in str(exc_info.value)

        # Confirm record persists
        assert backend.get_count() == 1

    def test_cryptographic_tamper_detection_on_forced_bypass(self, isolated_audit_backend):
        """Simulate superuser bypass (disabling trigger) and verify hash chain detects mutation."""
        backend, table_name = isolated_audit_backend

        # Append 3 valid entries
        backend.append_event("req-1", "core", "Data block 1", 0, False, {})
        backend.append_event("req-2", "core", "Data block 2", 0, False, {})
        backend.append_event("req-3", "core", "Data block 3", 0, False, {})

        valid, msg = backend.verify_integrity()
        assert valid is True, f"Initial verification failed: {msg}"

        # Superuser disables trigger to simulate rogue DBA tamper
        with psycopg.connect(DB_URL) as conn:
            with conn.cursor() as cur:
                cur.execute(f"ALTER TABLE {table_name} DISABLE TRIGGER ALL;")
                cur.execute(
                    f"UPDATE {table_name} SET sanitized_text = 'Altered malicious payload' WHERE sequence_number = 2;"
                )
                cur.execute(f"ALTER TABLE {table_name} ENABLE TRIGGER ALL;")
            conn.commit()

        # Integrity verification must catch the tamper
        valid, msg = backend.verify_integrity()
        assert valid is False
        assert "Payload SHA-256 mismatch at sequence 2" in msg

    def test_middle_record_deletion_gap_detection(self, isolated_audit_backend):
        """Simulate deletion of a record and verify sequence continuity check fails."""
        backend, table_name = isolated_audit_backend

        backend.append_event("req-1", "core", "Event 1", 0, False, {})
        backend.append_event("req-2", "core", "Event 2", 0, False, {})
        backend.append_event("req-3", "core", "Event 3", 0, False, {})

        # Superuser disables trigger and deletes middle record (sequence 2)
        with psycopg.connect(DB_URL) as conn:
            with conn.cursor() as cur:
                cur.execute(f"ALTER TABLE {table_name} DISABLE TRIGGER ALL;")
                cur.execute(f"DELETE FROM {table_name} WHERE sequence_number = 2;")
                cur.execute(f"ALTER TABLE {table_name} ENABLE TRIGGER ALL;")
            conn.commit()

        valid, msg = backend.verify_integrity()
        assert valid is False
        assert "Sequence gap detected at position 1" in msg
        assert "expected sequence_number 2" in msg

    def test_transaction_rollback_preserves_chain_continuity(self, isolated_audit_backend):
        """Verify that aborted domain operations roll back cleanly without polluting audit ledger or breaking chain."""
        backend, table_name = isolated_audit_backend

        # 1. First committed audit event
        e1 = backend.append_event("req-init", "core", "Initial successful event", 0, False, {})
        tip_before = backend.get_tip()
        assert tip_before.payload_sha256 == e1.payload_sha256

        # 2. Simulate an application domain transaction that aborts and rolls back
        domain_table = f"domain_tx_{uuid.uuid4().hex[:8]}"
        with psycopg.connect(DB_URL) as conn:
            with conn.cursor() as cur:
                cur.execute(f"CREATE TABLE {domain_table} (id SERIAL PRIMARY KEY, val TEXT NOT NULL);")
                cur.execute(f"INSERT INTO {domain_table} (val) VALUES ('Committed step 1');")
            conn.commit()

        # Aborted multi-step domain transaction
        try:
            with psycopg.connect(DB_URL) as conn:
                with conn.cursor() as cur:
                    cur.execute(f"INSERT INTO {domain_table} (val) VALUES ('Uncommitted step 2');")
                    # Intentional domain error (division by zero)
                    cur.execute("SELECT 1 / 0;")
                conn.commit()
        except psycopg.errors.DivisionByZero:
            pass  # Expected rollback

        # Clean up temporary domain table
        with psycopg.connect(DB_URL) as conn:
            with conn.cursor() as cur:
                cur.execute(f"SELECT COUNT(*) FROM {domain_table};")
                assert cur.fetchone()[0] == 1  # Only step 1 exists, step 2 rolled back
                cur.execute(f"DROP TABLE IF EXISTS {domain_table};")
            conn.commit()

        # 3. Subsequent audit record documenting the incident
        e2 = backend.append_event(
            "req-abort-log", "core", "Domain transaction rolled back safely", 0, False, {"error": "DivisionByZero"}
        )
        assert e2.prev_hash == tip_before.payload_sha256

        # Entire ledger must be valid with zero sequence gaps
        valid, msg = backend.verify_integrity()
        assert valid is True, f"Chain integrity failed after domain rollback: {msg}"
        assert backend.get_count() == 2

    def test_duplicate_audit_id_prevented(self, isolated_audit_backend):
        """Verify UNIQUE constraint on audit_id prevents replay/overwrite attacks."""
        backend, table_name = isolated_audit_backend

        entry = backend.append_event("req-dup", "core", "Original payload", 0, False, {})

        # Attempt inserting a duplicate audit_id manually
        with pytest.raises(psycopg.errors.UniqueViolation):
            with psycopg.connect(DB_URL) as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        f"""
                        INSERT INTO {table_name} (
                            audit_id, timestamp, request_id, component,
                            sanitized_text, redaction_count, contains_pii,
                            prev_hash, payload_sha256, metadata
                        ) VALUES (
                            %s, NOW(), 'req-dup2', 'core',
                            'Conflicting text', 0, false,
                            %s, 'hash123', '{{}}'
                        );
                        """,
                        (entry.audit_id, entry.payload_sha256),
                    )
                conn.commit()

        # Verify count is still 1
        assert backend.get_count() == 1

    def test_abrupt_connection_termination_durability(self, isolated_audit_backend):
        """Simulate an uncommitted connection drop and verify ledger consistency."""
        backend, table_name = isolated_audit_backend

        backend.append_event("req-base", "core", "Base event", 0, False, {})

        # Open connection, execute insert, but abruptly close socket without commit
        conn_drop = psycopg.connect(DB_URL)
        cur = conn_drop.cursor()
        cur.execute(
            f"""
            INSERT INTO {table_name} (
                audit_id, timestamp, request_id, component,
                sanitized_text, redaction_count, contains_pii,
                prev_hash, payload_sha256, metadata
            ) VALUES (
                'abrupt-drop-id', NOW(), 'req-drop', 'core',
                'Uncommitted text', 0, false,
                'prevhash', 'drophash', '{{}}'
            );
            """
        )
        # Abrupt socket termination
        conn_drop.close()

        # Ledger count must remain 1
        assert backend.get_count() == 1

        # Chain remains pristine
        valid, msg = backend.verify_integrity()
        assert valid is True, msg
