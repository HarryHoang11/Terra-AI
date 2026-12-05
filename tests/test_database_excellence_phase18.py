"""Phase 18.3 Database Excellence Verification Tests (Isolated Disposable Database)."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
import shutil
import tempfile
import urllib.parse
import uuid

import psycopg
import pytest

from packages.audit.privacy_logger import PrivacyAuditLogger
from packages.audit.storage_backend import PostgresAuditBackend
from packages.config.settings import get_test_database_url
from packages.db import MigrationError, SchemaMigrator
from packages.schemas.evidence import EvidenceRecord, ReviewStatus
from services.retrieval.repository_contract import PostgresEvidenceRepository


def _swap_db_name(db_url: str, new_db: str) -> str:
    parsed = urllib.parse.urlparse(db_url)
    return urllib.parse.urlunparse((parsed.scheme, parsed.netloc, f"/{new_db}", parsed.params, parsed.query, parsed.fragment))


@pytest.fixture(scope="module")
def disposable_db_url():
    """Create a dedicated disposable PostgreSQL database for non-destructive migration/RLS experiments."""
    base_url = get_test_database_url()
    if not base_url:
        pytest.skip("TERRA_TEST_DB_URL not configured")

    admin_url = _swap_db_name(base_url, "postgres")
    temp_db = f"terra_ai_p18_mig_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(admin_url, autocommit=True, connect_timeout=5) as conn:
        with conn.cursor() as cur:
            cur.execute(f'CREATE DATABASE "{temp_db}";')

    temp_url = _swap_db_name(base_url, temp_db)
    try:
        yield temp_url
    finally:
        with psycopg.connect(admin_url, autocommit=True, connect_timeout=5) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = %s AND pid <> pg_backend_pid();",
                    (temp_db,),
                )
                cur.execute(f'DROP DATABASE IF EXISTS "{temp_db}";')


def test_versioned_migrations_forward_idempotent_and_indexes(disposable_db_url: str):
    """Verify migrations apply cleanly, are idempotent, build HNSW index, and avoid duplicate indexes."""
    migrator = SchemaMigrator(disposable_db_url)
    applied_first = migrator.migrate()
    assert [m.version for m in applied_first] == ["001", "002", "003"]

    applied_second = migrator.migrate()
    assert applied_second == []

    ok, msg = migrator.verify_checksums()
    assert ok, msg

    with psycopg.connect(disposable_db_url) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT indexname FROM pg_indexes WHERE schemaname='public' AND tablename='evidence_records';")
            ev_indexes = {r[0] for r in cur.fetchall()}
            assert "idx_evidence_vector_hnsw" in ev_indexes
            assert "idx_evidence_tenant_status" in ev_indexes

            cur.execute("SELECT indexname FROM pg_indexes WHERE schemaname='public' AND tablename='audit_log_entries';")
            aud_indexes = {r[0] for r in cur.fetchall()}
            # Verify old redundant aliases are absent and canonical set exists
            assert "idx_audit_component" not in aud_indexes
            assert "idx_audit_log_entries_component" in aud_indexes


def test_migration_checksum_drift_fails_closed(disposable_db_url: str):
    """Verify tampering with an applied migration file fails closed with MigrationError."""
    tmp_dir = Path(tempfile.mkdtemp(prefix="terra_mig_drift_"))
    try:
        src_dir = Path(__file__).resolve().parent.parent / "db" / "migrations"
        for p in src_dir.glob("*.sql"):
            shutil.copy2(p, tmp_dir / p.name)
        # Tamper with 001
        p001 = tmp_dir / "001_initial_schema.sql"
        p001.write_text(p001.read_text(encoding="utf-8") + "\n-- tampered\n", encoding="utf-8")

        migrator = SchemaMigrator(disposable_db_url, migrations_dir=tmp_dir)
        with pytest.raises(MigrationError, match="Checksum drift"):
            migrator.migrate()
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def test_rls_isolation_non_superuser_role(disposable_db_url: str):
    """Verify PostgreSQL RLS enforces strict tenant boundaries under non-superuser execution."""
    repo = PostgresEvidenceRepository(db_url=disposable_db_url, use_pool=False)
    repo.save(
        EvidenceRecord(
            evidence_id="EV-RLS-ALPHA",
            source_id="src_alpha",
            publisher="Lab Alpha",
            entity_type="product",
            raw_artifact_hash="a" * 64,
            tenant_id="tenant_alpha",
            review_status=ReviewStatus.VERIFIED,
            fetched_at=datetime.now(timezone.utc),
        )
    )
    repo.save(
        EvidenceRecord(
            evidence_id="EV-RLS-BETA",
            source_id="src_beta",
            publisher="Lab Beta",
            entity_type="product",
            raw_artifact_hash="b" * 64,
            tenant_id="tenant_beta",
            review_status=ReviewStatus.VERIFIED,
            fetched_at=datetime.now(timezone.utc),
        )
    )

    role_name = f"rls_test_user_{uuid.uuid4().hex[:6]}"
    role_pass = f"pw_{uuid.uuid4().hex[:12]}"
    parsed = urllib.parse.urlparse(disposable_db_url)
    from psycopg import sql
    with psycopg.connect(disposable_db_url, autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                sql.SQL("CREATE ROLE {} LOGIN PASSWORD {} NOSUPERUSER NOBYPASSRLS;").format(
                    sql.Identifier(role_name), sql.Literal(role_pass)
                )
            )
            cur.execute(sql.SQL("GRANT USAGE ON SCHEMA public TO {};").format(sql.Identifier(role_name)))
            cur.execute(sql.SQL("GRANT SELECT, INSERT, UPDATE ON evidence_records TO {};").format(sql.Identifier(role_name)))

    role_url = urllib.parse.urlunparse((
        parsed.scheme, f"{role_name}:{role_pass}@{parsed.hostname}:{parsed.port}",
        parsed.path, parsed.params, parsed.query, parsed.fragment,
    ))
    try:
        with psycopg.connect(role_url) as rconn:
            with rconn.cursor() as cur:
                cur.execute("SET LOCAL app.current_tenant = 'tenant_alpha';")
                cur.execute("SELECT evidence_id FROM evidence_records;")
                visible_ids = {r[0] for r in cur.fetchall()}
                assert "EV-RLS-ALPHA" in visible_ids
                assert "EV-RLS-BETA" not in visible_ids

                # Cross-tenant insert blocked by WITH CHECK RLS policy
                with pytest.raises(psycopg.errors.InsufficientPrivilege):
                    cur.execute(
                        """
                        INSERT INTO evidence_records
                        (evidence_id, source_id, publisher, entity_type, raw_artifact_hash, review_status, fetched_at, tenant_id)
                        VALUES ('EV-RLS-ILLEGAL', 'src', 'pub', 'product', %s, 'raw', CURRENT_TIMESTAMP, 'tenant_beta');
                        """,
                        ("c" * 64,),
                    )
            rconn.rollback()
    finally:
        with psycopg.connect(disposable_db_url, autocommit=True) as conn:
            with conn.cursor() as cur:
                cur.execute(sql.SQL("REVOKE ALL ON evidence_records FROM {};").format(sql.Identifier(role_name)))
                cur.execute(sql.SQL("REVOKE USAGE ON SCHEMA public FROM {};").format(sql.Identifier(role_name)))
                cur.execute(sql.SQL("DROP ROLE IF EXISTS {};").format(sql.Identifier(role_name)))


def test_audit_duplicate_request_id_and_concurrency(disposable_db_url: str):
    """Verify repeated identical request_id events and concurrent appends preserve hash-chain without UniqueViolation."""
    backend = PostgresAuditBackend(db_url=disposable_db_url, use_pool=True, pool_min_size=2, pool_max_size=6, auto_init=False)
    try:
        logger = PrivacyAuditLogger(backend=backend)
        # Same request_id, component, raw_text twice must NOT crash on UNIQUE(audit_id)
        e1 = logger.record_event("req-dup-001", "verifier", "identical payload text")
        e2 = logger.record_event("req-dup-001", "verifier", "identical payload text")
        assert e1.audit_id != e2.audit_id
        assert e2.prev_hash == e1.payload_sha256

        # Concurrent multi-threaded writes
        def _worker(idx: int):
            return backend.append_event(
                request_id=f"conc-req-{idx}",
                component="conc_worker",
                sanitized_text=f"concurrent entry {idx}",
                redaction_count=0,
                contains_pii=False,
                metadata={"worker": idx},
            )

        with ThreadPoolExecutor(max_workers=6) as pool:
            futs = [pool.submit(_worker, i) for i in range(18)]
            for f in futs:
                f.result()

        ok, msg = backend.verify_integrity()
        assert ok, msg
        assert backend.get_count() == 20
    finally:
        backend.close()


def test_vector_dimension_mismatch_and_transaction_rollback(disposable_db_url: str):
    """Verify bad vector dimension raises ValueError and rolled-back transaction leaves zero data."""
    repo = PostgresEvidenceRepository(db_url=disposable_db_url, use_pool=False)
    with pytest.raises(ValueError, match="1536"):
        repo.search_by_vector([0.1, 0.2, 0.3])

    with psycopg.connect(disposable_db_url) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO evidence_records
                (evidence_id, source_id, publisher, entity_type, raw_artifact_hash, review_status, fetched_at, tenant_id)
                VALUES ('EV-ROLLBACK-CHK', 's', 'p', 'product', %s, 'raw', CURRENT_TIMESTAMP, 'tenant_alpha');
                """,
                ("d" * 64,),
            )
            conn.rollback()
    assert repo.get_by_id("EV-ROLLBACK-CHK", tenant_id="tenant_alpha") is None
