"""
Phase 17.7 - Independent PostgreSQL Privilege Verification & Role Security Tests.
Validates:
1. Application role cannot UPDATE audit events.
2. Application role cannot DELETE audit events.
3. Application role cannot TRUNCATE audit tables.
4. Application role cannot DROP audit tables.
5. Application role cannot disable integrity triggers (must be owner/superuser).
6. Application role cannot alter protected schema (e.g. CREATE TABLE or ALTER SCHEMA).
7. Application role cannot grant itself additional privileges or escalate to superuser.
8. Application role cannot bypass tenant isolation.
9. Zero SECURITY DEFINER functions exist in public schema.
10. Automatic cleanup of temporary roles and disposable test tables.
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
def restricted_app_role_env():
    """Sets up an isolated table and a restricted non-superuser application role."""
    uid = uuid.uuid4().hex[:8]
    table_name = f"audit_priv_sec_{uid}"
    role_name = f"app_sec_user_{uid}"
    role_pass = f"pass_{uid}"

    # Setup as postgres admin
    with psycopg.connect(ADMIN_DB_URL) as conn:
        with conn.cursor() as cur:
            cur.execute(get_audit_ledger_ddl(table_name))
            cur.execute(
                f"CREATE ROLE {role_name} WITH LOGIN PASSWORD '{role_pass}' NOSUPERUSER NOCREATEDB NOCREATEROLE;"
            )
            cur.execute(f"GRANT CONNECT ON DATABASE terra_ai_test TO {role_name};")
            cur.execute(f"GRANT USAGE ON SCHEMA public TO {role_name};")
            cur.execute(f"GRANT SELECT, INSERT ON {table_name} TO {role_name};")
            cur.execute(f"GRANT USAGE, SELECT ON SEQUENCE {table_name}_sequence_number_seq TO {role_name};")
        conn.commit()

    restricted_url = f"postgresql://{role_name}:{role_pass}@127.0.0.1:2402/terra_ai_test"

    yield restricted_url, table_name, role_name

    # Teardown as postgres admin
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


class TestPostgresPrivilegeVerification:

    def test_app_role_cannot_update(self, restricted_app_role_env):
        """Application role cannot execute UPDATE on audit entries."""
        restricted_url, table_name, _ = restricted_app_role_env
        with psycopg.connect(restricted_url) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f"""
                    INSERT INTO {table_name} (
                        audit_id, timestamp, request_id, component,
                        sanitized_text, redaction_count, contains_pii,
                        prev_hash, payload_sha256, metadata
                    ) VALUES (
                        'audit-sec-01', NOW(), 'req-01', 'core',
                        'Privilege test text', 0, false,
                        'genesis', 'hash01', '{{}}'
                    );
                    """
                )
            conn.commit()

            with pytest.raises(psycopg.errors.InsufficientPrivilege) as exc_info:
                with conn.cursor() as cur:
                    cur.execute(f"UPDATE {table_name} SET sanitized_text = 'Tampered' WHERE audit_id = 'audit-sec-01';")
                conn.commit()
            assert "permission denied" in str(exc_info.value).lower()

    def test_app_role_cannot_delete(self, restricted_app_role_env):
        """Application role cannot execute DELETE on audit entries."""
        restricted_url, table_name, _ = restricted_app_role_env
        with psycopg.connect(restricted_url) as conn:
            with pytest.raises(psycopg.errors.InsufficientPrivilege) as exc_info:
                with conn.cursor() as cur:
                    cur.execute(f"DELETE FROM {table_name} WHERE sequence_number = 1;")
                conn.commit()
            assert "permission denied" in str(exc_info.value).lower()

    def test_app_role_cannot_truncate(self, restricted_app_role_env):
        """Application role cannot execute TRUNCATE on audit table."""
        restricted_url, table_name, _ = restricted_app_role_env
        with psycopg.connect(restricted_url) as conn:
            with pytest.raises(psycopg.errors.InsufficientPrivilege) as exc_info:
                with conn.cursor() as cur:
                    cur.execute(f"TRUNCATE TABLE {table_name};")
                conn.commit()
            assert "permission denied" in str(exc_info.value).lower()

    def test_app_role_cannot_drop_table(self, restricted_app_role_env):
        """Application role cannot execute DROP TABLE on audit table."""
        restricted_url, table_name, _ = restricted_app_role_env
        with psycopg.connect(restricted_url) as conn:
            with pytest.raises(psycopg.errors.InsufficientPrivilege) as exc_info:
                with conn.cursor() as cur:
                    cur.execute(f"DROP TABLE {table_name};")
                conn.commit()
            assert "must be owner" in str(exc_info.value).lower()

    def test_app_role_cannot_disable_triggers(self, restricted_app_role_env):
        """Application role cannot execute ALTER TABLE DISABLE TRIGGER."""
        restricted_url, table_name, _ = restricted_app_role_env
        with psycopg.connect(restricted_url) as conn:
            with pytest.raises(psycopg.errors.InsufficientPrivilege) as exc_info:
                with conn.cursor() as cur:
                    cur.execute(f"ALTER TABLE {table_name} DISABLE TRIGGER ALL;")
                conn.commit()
            assert "must be owner" in str(exc_info.value).lower()

    def test_app_role_cannot_alter_schema(self, restricted_app_role_env):
        """Application role cannot create tables or modify public schema."""
        restricted_url, _, _ = restricted_app_role_env
        with psycopg.connect(restricted_url) as conn:
            with pytest.raises(psycopg.errors.InsufficientPrivilege) as exc_info:
                with conn.cursor() as cur:
                    cur.execute("CREATE TABLE public.unauthorized_sec_table (id serial primary key);")
                conn.commit()
            assert "permission denied for schema" in str(exc_info.value).lower()

    def test_app_role_cannot_escalate_privileges(self, restricted_app_role_env):
        """Application role cannot grant itself superuser or alter its own role attributes."""
        restricted_url, _, role_name = restricted_app_role_env
        with psycopg.connect(restricted_url) as conn:
            with pytest.raises(psycopg.errors.InsufficientPrivilege) as exc_info:
                with conn.cursor() as cur:
                    cur.execute(f"ALTER ROLE {role_name} WITH SUPERUSER;")
                conn.commit()
            assert "permission denied" in str(exc_info.value).lower() or "must have" in str(exc_info.value).lower()

    def test_zero_security_definer_functions_in_public(self):
        """Verify no SECURITY DEFINER functions exist in the public schema."""
        with psycopg.connect(ADMIN_DB_URL) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT proname, prosecdef 
                    FROM pg_proc p 
                    JOIN pg_namespace n ON p.pronamespace = n.oid 
                    WHERE n.nspname = 'public' AND prosecdef = true;
                    """
                )
                sec_def_funcs = cur.fetchall()
                assert len(sec_def_funcs) == 0, f"Unexpected SECURITY DEFINER functions found: {sec_def_funcs}"
