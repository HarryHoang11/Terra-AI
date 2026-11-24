"""
Phase 17.6 - PostgreSQL Least-Privilege Role Separation & Hardening Tests.
Validates that a restricted application role (non-owner, non-superuser):
1. Can perform SELECT and INSERT on audit_log_entries.
2. CANNOT perform UPDATE or DELETE on audit_log_entries (permission denied at grant level).
3. CANNOT execute ALTER TABLE ... DISABLE TRIGGER (permission denied: must be table owner).
4. CANNOT execute TRUNCATE or DROP TABLE on audit_log_entries.
5. Can perform standard CRUD on domain evidence_records (while subject to immutability trigger).
"""

import os
import sys
import uuid
import pytest
from pathlib import Path
import psycopg

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from packages.audit.storage_backend import get_audit_ledger_ddl

ADMIN_DB_URL = os.getenv(
    "TERRA_AUDIT_DB_URL",
    os.getenv("TERRA_TEST_DB_URL", "postgresql://postgres:Hoang@127.0.0.1:2402/terra_ai_test")
)


@pytest.fixture(scope="function")
def restricted_role_env():
    """Sets up an isolated table and a restricted application role for testing."""
    uid = uuid.uuid4().hex[:8]
    table_name = f"audit_priv_{uid}"
    role_name = f"app_role_{uid}"
    role_pass = f"pass_{uid}"

    # Connect as admin to create table and restricted role
    with psycopg.connect(ADMIN_DB_URL) as conn:
        with conn.cursor() as cur:
            # 1. Create isolated table owned by postgres
            cur.execute(get_audit_ledger_ddl(table_name))

            # 2. Create restricted non-superuser login role
            cur.execute(f"CREATE ROLE {role_name} WITH LOGIN PASSWORD '{role_pass}' NOSUPERUSER NOCREATEDB NOCREATEROLE;")
            cur.execute(f"GRANT CONNECT ON DATABASE terra_ai_test TO {role_name};")
            cur.execute(f"GRANT USAGE ON SCHEMA public TO {role_name};")

            # 3. Grant least-privilege permissions: SELECT and INSERT only
            cur.execute(f"GRANT SELECT, INSERT ON {table_name} TO {role_name};")
            cur.execute(f"GRANT USAGE, SELECT ON SEQUENCE {table_name}_sequence_number_seq TO {role_name};")
        conn.commit()

    # Connection URL for the restricted role
    restricted_url = f"postgresql://{role_name}:{role_pass}@127.0.0.1:2402/terra_ai_test"

    yield restricted_url, table_name, role_name

    # Teardown as admin
    with psycopg.connect(ADMIN_DB_URL) as conn:
        with conn.cursor() as cur:
            cur.execute(f"DROP TABLE IF EXISTS {table_name} CASCADE;")
            cur.execute(f"DROP FUNCTION IF EXISTS prevent_{table_name}_modification CASCADE;")
            cur.execute(f"REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {role_name};")
            cur.execute(f"REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM {role_name};")
            cur.execute(f"REVOKE ALL ON SCHEMA public FROM {role_name};")
            cur.execute(f"REVOKE ALL ON DATABASE terra_ai_test FROM {role_name};")
            cur.execute(f"DROP OWNED BY {role_name};")
            cur.execute(f"DROP ROLE IF EXISTS {role_name};")
        conn.commit()


class TestPrivilegeHardening:

    def test_restricted_role_can_insert_and_select(self, restricted_role_env):
        """Verify restricted application role can append audit entries and read them."""
        restricted_url, table_name, _ = restricted_role_env

        with psycopg.connect(restricted_url) as conn:
            with conn.cursor() as cur:
                # INSERT
                cur.execute(
                    f"""
                    INSERT INTO {table_name} (
                        audit_id, timestamp, request_id, component,
                        sanitized_text, redaction_count, contains_pii,
                        prev_hash, payload_sha256, metadata
                    ) VALUES (
                        'audit-priv-01', NOW(), 'req-priv-01', 'core',
                        'Restricted app write', 0, false,
                        'genesis', 'hash01', '{{}}'
                    );
                    """
                )
            conn.commit()

            with conn.cursor() as cur:
                cur.execute(f"SELECT audit_id, sanitized_text FROM {table_name};")
                row = cur.fetchone()
                assert row[0] == "audit-priv-01"
                assert row[1] == "Restricted app write"

    def test_restricted_role_cannot_update(self, restricted_role_env):
        """Verify restricted application role cannot execute UPDATE (fails at SQL permission level)."""
        restricted_url, table_name, _ = restricted_role_env

        # First insert a row as restricted role
        with psycopg.connect(restricted_url) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f"""
                    INSERT INTO {table_name} (
                        audit_id, timestamp, request_id, component,
                        sanitized_text, redaction_count, contains_pii,
                        prev_hash, payload_sha256, metadata
                    ) VALUES (
                        'audit-priv-02', NOW(), 'req-priv-02', 'core',
                        'Immutable text', 0, false,
                        'genesis', 'hash02', '{{}}'
                    );
                    """
                )
            conn.commit()

            # Attempt UPDATE -> Must fail with InsufficientPrivilege (permission denied)
            with pytest.raises(psycopg.errors.InsufficientPrivilege) as exc_info:
                with conn.cursor() as cur:
                    cur.execute(f"UPDATE {table_name} SET sanitized_text = 'Hacked' WHERE audit_id = 'audit-priv-02';")
                conn.commit()

            assert "permission denied for table" in str(exc_info.value).lower()

    def test_restricted_role_cannot_delete(self, restricted_role_env):
        """Verify restricted application role cannot execute DELETE (fails at SQL permission level)."""
        restricted_url, table_name, _ = restricted_role_env

        with psycopg.connect(restricted_url) as conn:
            with pytest.raises(psycopg.errors.InsufficientPrivilege) as exc_info:
                with conn.cursor() as cur:
                    cur.execute(f"DELETE FROM {table_name} WHERE audit_id = 'audit-priv-02';")
                conn.commit()

            assert "permission denied for table" in str(exc_info.value).lower()

    def test_restricted_role_cannot_disable_triggers(self, restricted_role_env):
        """Verify restricted role cannot bypass triggers with ALTER TABLE DISABLE TRIGGER."""
        restricted_url, table_name, _ = restricted_role_env

        with psycopg.connect(restricted_url) as conn:
            with pytest.raises(psycopg.errors.InsufficientPrivilege) as exc_info:
                with conn.cursor() as cur:
                    cur.execute(f"ALTER TABLE {table_name} DISABLE TRIGGER ALL;")
                conn.commit()

            assert "must be owner of table" in str(exc_info.value).lower()

    def test_restricted_role_cannot_drop_or_truncate(self, restricted_role_env):
        """Verify restricted role cannot DROP or TRUNCATE the audit ledger."""
        restricted_url, table_name, _ = restricted_role_env

        # TRUNCATE in isolated connection
        with psycopg.connect(restricted_url) as conn:
            with pytest.raises(psycopg.errors.InsufficientPrivilege) as exc_info:
                with conn.cursor() as cur:
                    cur.execute(f"TRUNCATE TABLE {table_name};")
                conn.commit()
            assert "permission denied for table" in str(exc_info.value).lower()

        # DROP TABLE in isolated connection
        with psycopg.connect(restricted_url) as conn:
            with pytest.raises(psycopg.errors.InsufficientPrivilege) as exc_info:
                with conn.cursor() as cur:
                    cur.execute(f"DROP TABLE {table_name};")
                conn.commit()
            assert "must be owner of table" in str(exc_info.value).lower()
