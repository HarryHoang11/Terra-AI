"""
Phase 17.6 - External Cryptographic Audit Anchoring & Superuser Threat Model Tests.
Exhaustively tests:
1. Periodic checkpoint generation and HMAC-SHA256 signature verification.
2. Checkpoint hash-chain linkage (checkpoint N links to checkpoint N-1).
3. Adversarial Threat Scenario: PostgreSQL superuser rewrites historical event,
   disables triggers, recomputes entire hash chain to fool internal DB verification.
   External checkpoint successfully catches the historical rewrite!
4. Forged checkpoint signature rejection.
5. Tail-truncation and rollback detection.
6. Cryptographic key rotation from Key v1 to Key v2.
"""

import os
import sys
import uuid
import hashlib
import pytest
from pathlib import Path
import psycopg

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from packages.audit.storage_backend import (
    PostgresAuditBackend,
    get_audit_ledger_ddl,
    GENESIS_HASH,
)
from packages.audit.external_anchoring import (
    ExternalAnchorManager,
    ExternalCheckpoint,
)

DB_URL = os.getenv(
    "TERRA_AUDIT_DB_URL",
    os.getenv("TERRA_TEST_DB_URL", "postgresql://postgres:Hoang@127.0.0.1:2402/terra_ai_test")
)


@pytest.fixture(scope="function")
def isolated_anchor_env():
    """Provides an isolated table and anchor manager for testing."""
    table_name = f"audit_anchor_{uuid.uuid4().hex[:8]}"
    ddl = get_audit_ledger_ddl(table_name)

    with psycopg.connect(DB_URL) as conn:
        with conn.cursor() as cur:
            cur.execute(ddl)
        conn.commit()

    backend = PostgresAuditBackend(db_url=DB_URL, table_name=table_name, use_pool=True)
    manager = ExternalAnchorManager(key_ring={"k_2026_v1": "super-secret-audit-key-2026-v1"})

    yield backend, manager, table_name

    backend.close()
    with psycopg.connect(DB_URL) as conn:
        with conn.cursor() as cur:
            cur.execute(f"DROP TABLE IF EXISTS {table_name} CASCADE;")
            cur.execute(f"DROP FUNCTION IF EXISTS prevent_{table_name}_modification CASCADE;")
        conn.commit()


class TestExternalAuditAnchoring:

    def test_checkpoint_creation_and_verification(self, isolated_anchor_env):
        """Verify normal creation and verification of an external anchor."""
        backend, manager, _ = isolated_anchor_env

        backend.append_event("req-01", "auth", "User login event", 0, False, {})
        backend.append_event("req-02", "query", "Lot query LOT-100", 0, False, {})

        # Anchor checkpoint 1
        cp1 = manager.create_checkpoint(backend, key_id="k_2026_v1")
        assert cp1.sequence_number == 1
        assert cp1.entry_count == 2
        assert cp1.prev_checkpoint_hash == GENESIS_HASH
        assert cp1.signature is not None

        # Verify against backend
        valid, msg = manager.verify_checkpoint(cp1, backend)
        assert valid is True, msg

    def test_checkpoint_hash_chain_continuity(self, isolated_anchor_env):
        """Verify that sequential checkpoints link to each other cryptographically."""
        backend, manager, _ = isolated_anchor_env

        # 3 events -> checkpoint 1
        for i in range(3):
            backend.append_event(f"req-c1-{i}", "core", f"Payload {i}", 0, False, {})
        cp1 = manager.create_checkpoint(backend, key_id="k_2026_v1")

        # 2 more events -> checkpoint 2
        for i in range(2):
            backend.append_event(f"req-c2-{i}", "core", f"Payload {i}", 0, False, {})
        cp2 = manager.create_checkpoint(backend, key_id="k_2026_v1")

        assert cp2.sequence_number == 2
        assert cp2.entry_count == 5
        assert cp2.prev_checkpoint_hash == cp1.compute_checkpoint_hash()

        # Verify entire checkpoint chain
        chain_valid, chain_msg = manager.verify_checkpoint_chain()
        assert chain_valid is True, chain_msg

    def test_superuser_historical_rewrite_detected_by_anchor(self, isolated_anchor_env):
        """Threat Model: PostgreSQL superuser rewrites row and recomputes all DB hashes.
        DB internal verification passes, but the external checkpoint detects the tamper!
        """
        backend, manager, table_name = isolated_anchor_env

        # Commit 3 events
        backend.append_event("req-1", "order", "Drug Lot A-100 ordered", 0, False, {})
        backend.append_event("req-2", "qc", "Quality check: PASSED", 0, False, {})
        backend.append_event("req-3", "ship", "Shipped to Hospital X", 0, False, {})

        # External Auditor anchors the state
        external_anchor = manager.create_checkpoint(backend, key_id="k_2026_v1")

        # Confirm initial state is valid both internally and externally
        db_valid, _ = backend.verify_integrity()
        assert db_valid is True
        ext_valid, _ = manager.verify_checkpoint(external_anchor, backend)
        assert ext_valid is True

        # =====================================================================
        # ADVERSARIAL ATTACK: Rogue DBA with superuser access
        # =====================================================================
        # 1. Disables trigger
        # 2. Modifies row 2 from 'Quality check: PASSED' to 'Quality check: FAILED_OVERRIDDEN'
        # 3. Recomputes row 2's hash and row 3's prev_hash & payload_hash so DB looks intact!
        with psycopg.connect(DB_URL) as conn:
            with conn.cursor() as cur:
                cur.execute(f"ALTER TABLE {table_name} DISABLE TRIGGER ALL;")

                # Fetch row 1 hash
                cur.execute(f"SELECT payload_sha256 FROM {table_name} WHERE sequence_number = 1;")
                h1 = cur.fetchone()[0]

                # Maliciously alter row 2 and recompute its hash
                fake_text_2 = "Quality check: FAILED_OVERRIDDEN"
                h2_input = f"{h1}:req-2:qc:{fake_text_2}"
                h2_recomputed = hashlib.sha256(h2_input.encode("utf-8")).hexdigest()
                cur.execute(
                    f"""
                    UPDATE {table_name} SET
                        sanitized_text = %s,
                        payload_sha256 = %s
                    WHERE sequence_number = 2;
                    """,
                    (fake_text_2, h2_recomputed),
                )

                # Recompute row 3 to link to row 2's new hash
                cur.execute(f"SELECT sanitized_text FROM {table_name} WHERE sequence_number = 3;")
                text_3 = cur.fetchone()[0]
                h3_input = f"{h2_recomputed}:req-3:ship:{text_3}"
                h3_recomputed = hashlib.sha256(h3_input.encode("utf-8")).hexdigest()
                cur.execute(
                    f"""
                    UPDATE {table_name} SET
                        prev_hash = %s,
                        payload_sha256 = %s
                    WHERE sequence_number = 3;
                    """,
                    (h2_recomputed, h3_recomputed),
                )

                cur.execute(f"ALTER TABLE {table_name} ENABLE TRIGGER ALL;")
            conn.commit()

        # Database internal verification is tricked because the chain was recomputed!
        db_valid_after_tamper, msg = backend.verify_integrity()
        assert db_valid_after_tamper is True, f"DB check failed unexpectedly: {msg}"

        # BUT: The External Anchor catches the attack!
        ext_valid_after_tamper, ext_msg = manager.verify_checkpoint(external_anchor, backend)
        assert ext_valid_after_tamper is False
        assert "Historical rewrite detected!" in ext_msg

    def test_forged_checkpoint_signature_rejected(self, isolated_anchor_env):
        """Verify that a forged or altered checkpoint signature is strictly rejected."""
        backend, manager, _ = isolated_anchor_env

        backend.append_event("req-1", "core", "Payload", 0, False, {})
        valid_cp = manager.create_checkpoint(backend, key_id="k_2026_v1")

        # Create forged checkpoint with forged signature
        forged_cp = valid_cp.model_copy()
        forged_cp.signature = "deadbeef" * 8

        valid, msg = manager.verify_checkpoint(forged_cp, backend)
        assert valid is False
        assert "Checkpoint signature verification failed" in msg

    def test_tail_truncation_detected_by_anchor(self, isolated_anchor_env):
        """Verify that deleting the tail rows of the database is caught by checkpoint height."""
        backend, manager, table_name = isolated_anchor_env

        backend.append_event("req-1", "core", "P1", 0, False, {})
        backend.append_event("req-2", "core", "P2", 0, False, {})
        backend.append_event("req-3", "core", "P3", 0, False, {})

        anchor = manager.create_checkpoint(backend, key_id="k_2026_v1")

        # Rogue DBA deletes entry 3
        with psycopg.connect(DB_URL) as conn:
            with conn.cursor() as cur:
                cur.execute(f"ALTER TABLE {table_name} DISABLE TRIGGER ALL;")
                cur.execute(f"DELETE FROM {table_name} WHERE sequence_number = 3;")
                cur.execute(f"ALTER TABLE {table_name} ENABLE TRIGGER ALL;")
            conn.commit()

        valid, msg = manager.verify_checkpoint(anchor, backend)
        assert valid is False
        assert "Tail-truncation / rollback detected" in msg

    def test_key_rotation_continuity(self, isolated_anchor_env):
        """Verify that rotating from Key v1 to Key v2 maintains verification continuity."""
        backend, manager, _ = isolated_anchor_env

        # Key v1
        backend.append_event("req-1", "core", "Event under key v1", 0, False, {})
        cp1 = manager.create_checkpoint(backend, key_id="k_2026_v1")
        assert cp1.key_id == "k_2026_v1"

        # Rotate key: Register Key v2
        manager.register_key("k_2027_v2", "super-secret-audit-key-2027-v2")

        # Create checkpoint with Key v2
        backend.append_event("req-2", "core", "Event under key v2", 0, False, {})
        cp2 = manager.create_checkpoint(backend, key_id="k_2027_v2")
        assert cp2.key_id == "k_2027_v2"

        # Both checkpoints verify cleanly against their respective keys
        v1, _ = manager.verify_checkpoint(cp1, backend)
        v2, _ = manager.verify_checkpoint(cp2, backend)
        assert v1 is True
        assert v2 is True

        # Checkpoint chain verified
        chain_v, _ = manager.verify_checkpoint_chain()
        assert chain_v is True
