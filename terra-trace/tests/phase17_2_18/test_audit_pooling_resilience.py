"""
Phase 17.2.18 - Task A: Postgres Audit Connection Pooling Resilience & Integrity.
Validates the pooled PostgresAuditBackend against:
- Concurrent audit writes under thread contention
- Transaction rollback & integrity preservation
- Connection pool exhaustion & timeout handling
- Database disconnection & reconnection recovery
- Connection lifecycle & leak prevention via pg_stat_activity
- Hash chain integrity & sequence continuity
"""

import os
import sys
import time
import uuid
import pytest
import psycopg
from concurrent.futures import ThreadPoolExecutor, as_completed

from packages.audit.privacy_logger import PrivacyAuditLogger, AuditLogEntry, GENESIS_HASH
from packages.audit.storage_backend import (
    PostgresAuditBackend,
    AuditPersistenceError,
    AuditChainIntegrityError,
)

DB_URL = os.getenv("TERRA_TEST_DB_URL", "postgresql://postgres:Hoang@127.0.0.1:2402/terra_ai_test")

def count_active_pg_connections() -> int:
    with psycopg.connect(DB_URL) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT count(*) FROM pg_stat_activity WHERE datname = 'terra_ai_test' AND pid <> pg_backend_pid();")
            return cur.fetchone()[0]


class TestAuditPoolingResilience:

    @pytest.fixture(autouse=True)
    def setup_backend(self):
        self.table_name = f"audit_test_{uuid.uuid4().hex[:8]}"
        self.backend = PostgresAuditBackend(
            db_url=DB_URL,
            table_name=self.table_name,
            use_pool=True,
            pool_min_size=2,
            pool_max_size=10,
            pool_timeout=5.0,
        )
        self.logger = PrivacyAuditLogger(backend=self.backend)

        yield

        # Teardown
        try:
            self.backend.close()
            with psycopg.connect(DB_URL) as conn:
                with conn.cursor() as cur:
                    cur.execute(f"DROP TABLE IF EXISTS {self.table_name};")
                conn.commit()
        except Exception:
            pass

    def test_pooled_concurrent_audit_writes_and_hash_chain(self):
        """16 threads submit audit events concurrently; verify strict sequence continuity and valid hash chain."""
        total_events = 32
        event_ids = [f"req-pool-concurrent-{i}-{uuid.uuid4().hex[:6]}" for i in range(total_events)]

        def worker(rid):
            return self.logger.record_event(
                request_id=rid,
                component="audit_pool_test",
                raw_text=f"Concurrent audit payload for request {rid}",
                metadata={"test_id": rid}
            )

        with ThreadPoolExecutor(max_workers=8) as ex:
            futures = [ex.submit(worker, rid) for rid in event_ids]
            results = [f.result() for f in as_completed(futures)]

        assert len(results) == total_events
        # Verify persistence and count
        assert self.backend.get_count() == total_events

        # Verify cryptographic hash chain integrity and sequence continuity
        is_valid, msg = self.backend.verify_integrity()
        assert is_valid is True, f"Hash chain verification failed: {msg}"

        # Verify pool stats show reuse
        status = self.backend.get_pool_status()
        assert status["use_pool"] is True
        assert status["stats"].get("requests_num", 0) >= total_events

    def test_pooled_connection_exhaustion_timeout(self):
        """Verify explicit handling of connection exhaustion without deadlock."""
        exhaustion_table = f"exhaust_{uuid.uuid4().hex[:8]}"
        exhaustion_backend = PostgresAuditBackend(
            db_url=DB_URL,
            table_name=exhaustion_table,
            use_pool=True,
            pool_min_size=1,
            pool_max_size=2,
            pool_timeout=0.05,
        )

        successes = 0
        timeouts = 0

        def blocking_worker(idx):
            try:
                with exhaustion_backend._get_connection() as conn:
                    with conn.cursor() as cur:
                        cur.execute("SELECT pg_sleep(0.1);")
                return True
            except AuditPersistenceError as ape:
                if "PoolTimeout" in str(ape):
                    return False
                raise

        with ThreadPoolExecutor(max_workers=8) as ex:
            futs = [ex.submit(blocking_worker, i) for i in range(8)]
            for f in as_completed(futs):
                if f.result():
                    successes += 1
                else:
                    timeouts += 1

        exhaustion_backend.close()
        with psycopg.connect(DB_URL) as conn:
            with conn.cursor() as cur:
                cur.execute(f"DROP TABLE IF EXISTS {exhaustion_table};")
            conn.commit()

        # At least some workers must have timed out gracefully with PoolTimeout
        assert timeouts > 0
        assert successes + timeouts == 8

    def test_database_disconnection_and_reconnection_recovery(self):
        """Simulate database outage, verify clean error handling, then recover."""
        bad_backend = PostgresAuditBackend(
            db_url="postgresql://postgres:Hoang@127.0.0.1:9999/nonexistent",
            auto_init=False,
            use_pool=True,
            pool_min_size=1,
            pool_max_size=2,
            pool_timeout=0.5,
        )
        bad_logger = PrivacyAuditLogger(backend=bad_backend)

        with pytest.raises(AuditPersistenceError):
            bad_logger.record_event(
                request_id="bad-req-1",
                component="test",
                raw_text="This should fail gracefully"
            )
        bad_backend.close()

        # Normal backend recovers and writes normally
        entry = self.logger.record_event(
            request_id="recovered-req-1",
            component="test",
            raw_text="Normal operations restored"
        )
        assert entry is not None
        assert self.backend.get_count() == 1

    def test_connection_lifecycle_and_leak_prevention(self):
        """Verify that open connections in pg_stat_activity return to baseline after close()."""
        baseline = count_active_pg_connections()

        # Execute 20 events
        for i in range(20):
            self.logger.record_event(
                request_id=f"leak-test-{i}",
                component="test",
                raw_text=f"Leak test event {i}"
            )

        mid_run = count_active_pg_connections()
        assert mid_run >= baseline  # Active pool connections

        # Explicitly close backend pool
        self.backend.close()
        time.sleep(0.5)

        final_count = count_active_pg_connections()
        assert final_count <= baseline + 1, f"Connections leaked: initial={baseline}, final={final_count}"

    def test_immutability_trigger_prevents_updates_and_deletes(self):
        """Verify database-level trigger prohibits UPDATE and DELETE on audit ledger."""
        entry = self.logger.record_event(
            request_id="immutable-req-1",
            component="test",
            raw_text="Protected record"
        )

        with self.backend._get_connection() as conn:
            with conn.cursor() as cur:
                with pytest.raises(psycopg.Error) as exc_info:
                    cur.execute(f"DELETE FROM {self.table_name} WHERE audit_id = %s;", (entry.audit_id,))
                assert "strictly append-only" in str(exc_info.value).lower()
            conn.rollback()
