#!/usr/bin/env python3
"""PostgreSQL Audit Ledger Migration & Integrity Tool for Terra AI (Phase 9C).

Manages schema migration, status inspection, cryptographic verification, and rollback
for the append-only audit ledger table `audit_log_entries`.

Safety Invariants:
1. Strict database allowlist: only 'terra_ai' and 'terra_ai_test' permitted.
2. Idempotent schema creation: safe to run multiple times without data loss.
3. Immutability trigger protection: blocks UPDATE and DELETE at database level.
4. Non-destructive: rollback requires explicit --confirm-rollback flag.
5. Zero credential exposure: connection strings and errors are strictly sanitized.

Usage:
    python scripts/migrate_audit_ledger.py --action status [--database terra_ai|terra_ai_test]
    python scripts/migrate_audit_ledger.py --action apply [--database terra_ai|terra_ai_test]
    python scripts/migrate_audit_ledger.py --action verify [--database terra_ai|terra_ai_test]
    python scripts/migrate_audit_ledger.py --action rollback --confirm-rollback [--database terra_ai_test]
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys
from typing import Optional, Set, Tuple

# Add repo root to sys.path
SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

# Safe UTF-8 console output
try:
    if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
        sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from packages.audit.storage_backend import (
    POSTGRES_AUDIT_LEDGER_DDL,
    PostgresAuditBackend,
    sanitize_db_credentials,
)
from services.retrieval.repository_contract import get_test_database_url, sanitize_db_url

ALLOWED_DATABASES: Set[str] = {"terra_ai", "terra_ai_test"}


def resolve_db_url(target_db: str) -> str:
    """Resolve database connection URL for allowed target databases."""
    if target_db not in ALLOWED_DATABASES:
        raise ValueError(f"Database '{target_db}' is not in allowed target list: {ALLOWED_DATABASES}")

    base_url = os.environ.get("TERRA_AUDIT_DB_URL") or get_test_database_url()
    if not base_url:
        raise ValueError("No database URL discovered in environment (TERRA_AUDIT_DB_URL or TERRA_TEST_DB_URL).")

    # If the target database is terra_ai instead of terra_ai_test, adapt the path
    import urllib.parse
    parsed = urllib.parse.urlparse(base_url)
    adapted_url = urllib.parse.urlunparse((
        parsed.scheme,
        parsed.netloc,
        f"/{target_db}",
        parsed.params,
        parsed.query,
        parsed.fragment,
    ))
    return adapted_url


def check_status(db_url: str, target_db: str) -> bool:
    """Inspect migration status of the audit ledger table and trigger."""
    import psycopg
    print(f"\n[STATUS] Inspecting database '{target_db}' ({sanitize_db_url(db_url)})...")

    try:
        with psycopg.connect(db_url, connect_timeout=5) as conn:
            with conn.cursor() as cur:
                # Check table
                cur.execute("""
                    SELECT EXISTS (
                        SELECT 1 FROM information_schema.tables 
                        WHERE table_schema = 'public' AND table_name = 'audit_log_entries'
                    );
                """)
                table_exists = cur.fetchone()[0]

                # Check trigger
                cur.execute("""
                    SELECT EXISTS (
                        SELECT 1 FROM pg_trigger 
                        WHERE tgname = 'trg_prevent_audit_log_modification'
                    );
                """)
                trigger_exists = cur.fetchone()[0]

                if not table_exists:
                    print("  - Table 'audit_log_entries': NOT FOUND (Migration needed)")
                    print("  - Trigger 'trg_prevent_audit_log_modification': NOT FOUND")
                    return False

                cur.execute("SELECT COUNT(*) FROM audit_log_entries;")
                count = cur.fetchone()[0]

                print("  - Table 'audit_log_entries': PRESENT")
                print(f"  - Total audit events stored: {count}")
                print(f"  - Immutability trigger: {'ACTIVE' if trigger_exists else 'MISSING'}")
                return True

    except Exception as exc:
        print(f"  [ERROR] Status check failed: {sanitize_db_credentials(exc)}")
        return False


def apply_migration(db_url: str, target_db: str) -> bool:
    """Apply audit ledger schema and trigger idempotently."""
    import psycopg
    print(f"\n[APPLY] Applying audit ledger migration to '{target_db}' ({sanitize_db_url(db_url)})...")

    try:
        with psycopg.connect(db_url, connect_timeout=5) as conn:
            with conn.cursor() as cur:
                cur.execute(POSTGRES_AUDIT_LEDGER_DDL)
            conn.commit()
        print("  [SUCCESS] Schema and immutability trigger successfully applied.")
        return True
    except Exception as exc:
        print(f"  [ERROR] Migration failed: {sanitize_db_credentials(exc)}")
        return False


def verify_ledger(db_url: str, target_db: str) -> bool:
    """Verify cryptographic hash-chain and sequence continuity of all entries."""
    print(f"\n[VERIFY] Verifying audit ledger integrity on '{target_db}'...")
    try:
        backend = PostgresAuditBackend(db_url=db_url, auto_init=False)
        valid, reason = backend.verify_integrity()
        if valid:
            print(f"  [PASS] {reason}")
            return True
        else:
            print(f"  [FAIL] {reason}")
            return False
    except Exception as exc:
        print(f"  [ERROR] Verification failed: {sanitize_db_credentials(exc)}")
        return False


def rollback_migration(db_url: str, target_db: str, confirm: bool) -> bool:
    """Safely drop immutability trigger and table with explicit confirmation."""
    if not confirm:
        print("  [BLOCKED] Rollback aborted: Must provide --confirm-rollback to drop audit table.")
        return False

    if target_db == "terra_ai":
        print("  [CRITICAL SAFETY VIOLATION] Rollback is strictly prohibited on production 'terra_ai'!")
        return False

    import psycopg
    print(f"\n[ROLLBACK] Dropping audit ledger trigger and table on '{target_db}'...")

    try:
        with psycopg.connect(db_url, connect_timeout=5) as conn:
            with conn.cursor() as cur:
                cur.execute("DROP TRIGGER IF EXISTS trg_prevent_audit_log_modification ON audit_log_entries;")
                cur.execute("DROP FUNCTION IF EXISTS prevent_audit_log_modification();")
                cur.execute("DROP TABLE IF EXISTS audit_log_entries CASCADE;")
            conn.commit()
        print("  [SUCCESS] Rollback completed. Audit ledger table dropped.")
        return True
    except Exception as exc:
        print(f"  [ERROR] Rollback failed: {sanitize_db_credentials(exc)}")
        return False


def main():
    parser = argparse.ArgumentParser(description="Terra AI Audit Ledger Migration & Integrity Tool")
    parser.add_argument(
        "--action",
        choices=["status", "apply", "verify", "rollback"],
        default="status",
        help="Action to perform (default: status)",
    )
    parser.add_argument(
        "--database",
        choices=["terra_ai_test", "terra_ai"],
        default="terra_ai_test",
        help="Target database (default: terra_ai_test)",
    )
    parser.add_argument(
        "--confirm-rollback",
        action="store_true",
        help="Explicit confirmation required to drop audit ledger in test environment",
    )

    args = parser.parse_args()

    try:
        db_url = resolve_db_url(args.database)
    except Exception as exc:
        print(f"[FATAL] {exc}", file=sys.stderr)
        sys.exit(1)

    if args.action == "status":
        success = check_status(db_url, args.database)
    elif args.action == "apply":
        success = apply_migration(db_url, args.database)
    elif args.action == "verify":
        success = verify_ledger(db_url, args.database)
    elif args.action == "rollback":
        success = rollback_migration(db_url, args.database, args.confirm_rollback)
    else:
        parser.print_help()
        sys.exit(1)

    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()

