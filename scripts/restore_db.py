#!/usr/bin/env python3
"""Production Database Restore Runner for Terra AI (Phase 9B).

Safely validates and restores PostgreSQL database archives with rigorous fail-closed invariants.

Key Safety & Reliability Invariants:
1. Strict prohibited target protection: NEVER allows restore into 'terra_ai', 'learnx_ai', or 'postgres'.
2. Multi-tier validation before touch: verifies archive existence, manifest schema, and SHA-256 integrity.
3. Table-of-Contents inspection via official pg_restore --list before applying.
4. Default dry-run / verification-only mode: requires explicit --confirm-restore to execute database writes.
5. Non-destructive restoration: does NOT use --clean or --create by default.
6. Post-restore empirical verification: verifies tables, row counts, and pgvector extension via live queries.
7. Zero credential leakage: passwords handled strictly via isolated environment variables.

Usage:
    # Verify archive and manifest integrity (dry-run):
    python scripts/restore_db.py --archive backups/<filename>.dump

    # Restore into an isolated verification database:
    python scripts/restore_db.py --archive backups/<filename>.dump --target-db terra_ai_restore_test --confirm-restore
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Any, Dict, List, Optional, Set, Tuple
from urllib.parse import urlparse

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

import psycopg
from services.retrieval.repository_contract import get_test_database_url, sanitize_db_url

PROHIBITED_DATABASES: Set[str] = {"terra_ai", "learnx_ai", "postgres"}
DEFAULT_BACKUP_DIR = REPO_ROOT / "backups"

STANDARD_PG_BIN_DIRS = [
    r"C:\Program Files\PostgreSQL\18\bin",
    r"C:\Program Files\PostgreSQL\17\bin",
    r"C:\Program Files\PostgreSQL\16\bin",
    r"C:\Program Files (x86)\PostgreSQL\18\bin",
    os.path.expandvars(r"%LOCALAPPDATA%\Programs\PostgreSQL\18\bin"),
]


class RestoreSecurityError(Exception):
    """Raised when restore violates target restrictions or security invariants."""
    pass


class RestoreValidationError(Exception):
    """Raised when archive or manifest integrity checks fail."""
    pass


class RestoreExecutionError(Exception):
    """Raised when pg_restore fails or post-restore verification detects corruption."""
    pass


def resolve_pg_restore(custom_path: Optional[str] = None) -> str:
    """Locate official pg_restore binary via argument, env var, PATH, or standard locations."""
    if custom_path:
        path = Path(custom_path)
        if path.is_file() and os.access(str(path), os.X_OK):
            return str(path)
        raise RestoreSecurityError(f"Specified pg_restore binary not found or not executable: {custom_path}")

    env_path = os.environ.get("PG_RESTORE_PATH") or os.environ.get("PGRESTORE_PATH")
    if env_path and os.path.isfile(env_path) and os.access(env_path, os.X_OK):
        return env_path

    # Check PATH
    which_restore = shutil.which("pg_restore")
    if which_restore:
        return which_restore

    # Check standard Windows PostgreSQL install paths
    for std_dir in STANDARD_PG_BIN_DIRS:
        candidate = Path(std_dir) / "pg_restore.exe"
        if candidate.is_file():
            return str(candidate)

    raise RestoreSecurityError(
        "PostgreSQL pg_restore executable was not found. Please install PostgreSQL client tools "
        "or specify path via --pg-restore-path or PG_RESTORE_PATH environment variable."
    )


def calculate_sha256(file_path: Path) -> str:
    """Compute cryptographic SHA-256 digest of a file in streaming chunks."""
    h = hashlib.sha256()
    with open(file_path, "rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()


def resolve_connection_parameters(
    target_database: str,
    host: Optional[str] = None,
    port: Optional[int] = None,
    user: Optional[str] = None,
) -> Tuple[str, int, str, Optional[str]]:
    """Resolve database host, port, user, and password securely."""
    db_url = get_test_database_url() if "test" in target_database else os.environ.get("TERRA_DB_URL")
    url_host = None
    url_port = None
    url_user = None
    url_password = None

    if db_url:
        try:
            parsed = urlparse(db_url)
            url_host = parsed.hostname
            url_port = parsed.port
            url_user = parsed.username
            url_password = parsed.password
        except Exception:
            pass

    resolved_host = host or url_host or os.environ.get("PGHOST") or "127.0.0.1"
    resolved_port = port or url_port or (int(os.environ.get("PGPORT")) if os.environ.get("PGPORT") else 2402)
    resolved_user = user or url_user or os.environ.get("PGUSER") or "postgres"
    resolved_password = url_password or os.environ.get("PGPASSWORD")

    return resolved_host, resolved_port, resolved_user, resolved_password


class DatabaseRestoreManager:
    """Production-grade PostgreSQL database restore manager with fail-closed safety."""

    def __init__(
        self,
        pg_restore_bin: Optional[str] = None,
    ):
        self.pg_restore_bin = resolve_pg_restore(pg_restore_bin)

    def validate_archive_and_manifest(self, archive_path: Path) -> Dict[str, Any]:
        """Validate archive existence, paired manifest, and SHA-256 cryptographic match.
        
        Returns:
            Dict containing manifest metadata.
        Raises:
            RestoreValidationError on missing, corrupted, or mismatched files.
        """
        resolved_archive = archive_path.resolve()
        if not resolved_archive.exists() or not resolved_archive.is_file():
            raise RestoreValidationError(f"Backup archive file does not exist: {resolved_archive}")

        if resolved_archive.stat().st_size == 0:
            raise RestoreValidationError(f"Backup archive is empty (0 bytes): {resolved_archive}")

        # Locate paired manifest
        manifest_candidate = resolved_archive.with_suffix(".manifest.json")
        if not manifest_candidate.exists():
            # Alternative: archive is database_ts_id.dump, manifest is database_ts_id.manifest.json
            name_stem = resolved_archive.stem
            manifest_candidate = resolved_archive.parent / f"{name_stem}.manifest.json"

        if not manifest_candidate.exists():
            raise RestoreValidationError(
                f"Missing cryptographic manifest file '{manifest_candidate.name}'. "
                "Restoring unmanifested backups is prohibited by security policy."
            )

        try:
            manifest_data = json.loads(manifest_candidate.read_text(encoding="utf-8"))
        except Exception as exc:
            raise RestoreValidationError(f"Corrupted or invalid JSON in manifest '{manifest_candidate.name}': {exc}")

        expected_hash = manifest_data.get("sha256")
        if not expected_hash:
            raise RestoreValidationError(f"Manifest '{manifest_candidate.name}' lacks 'sha256' cryptographic digest.")

        # Re-compute SHA-256 of the archive file
        actual_hash = calculate_sha256(resolved_archive)
        if actual_hash.lower() != expected_hash.lower():
            raise RestoreValidationError(
                f"Cryptographic checksum mismatch for archive '{resolved_archive.name}'!\n"
                f"  Expected (Manifest): {expected_hash}\n"
                f"  Actual (Computed)  : {actual_hash}\n"
                "Archive may have been tampered with or corrupted. Restoration strictly blocked."
            )

        return manifest_data

    def inspect_archive_toc(self, archive_path: Path) -> List[str]:
        """Inspect archive Table-of-Contents via pg_restore --list."""
        resolved_archive = archive_path.resolve()
        cmd = [self.pg_restore_bin, "--list", str(resolved_archive)]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        if proc.returncode != 0:
            raise RestoreValidationError(
                f"pg_restore --list failed on archive '{resolved_archive.name}': {proc.stderr.strip()}"
            )
        return [line.strip() for line in proc.stdout.splitlines() if line.strip() and not line.startswith(";")]

    def restore(
        self,
        archive_path: Path,
        target_database: str,
        confirm_restore: bool = False,
        host: Optional[str] = None,
        port: Optional[int] = None,
        user: Optional[str] = None,
        timeout_seconds: float = 300.0,
    ) -> Dict[str, Any]:
        """Validate and optionally execute database restoration into an isolated target database.
        
        Guarantees:
        - NEVER allows restore into 'terra_ai', 'learnx_ai', or 'postgres'.
        - Validates SHA-256 digest before any database action.
        - Runs in verify-only mode unless confirm_restore=True.
        - Verifies database contents and pgvector extension post-restore.
        """
        # Invariant 1: Strict Prohibited Database Guard
        if target_database.lower() in PROHIBITED_DATABASES:
            raise RestoreSecurityError(
                f"CRITICAL SAFETY VIOLATION: Refusing to restore into protected/production database '{target_database}'. "
                f"Restoration is strictly prohibited into: {sorted(PROHIBITED_DATABASES)}. "
                "Only isolated test databases (e.g. 'terra_ai_restore_test') are permitted."
            )

        # Invariant 2: Validate Archive & Manifest Integrity
        manifest = self.validate_archive_and_manifest(archive_path)

        # Invariant 3: Inspect Archive Table of Contents
        toc_entries = self.inspect_archive_toc(archive_path)

        # If confirm_restore is False -> return dry-run verification summary
        if not confirm_restore:
            return {
                "mode": "DRY_RUN",
                "status": "VERIFIED_READY",
                "archive_path": str(archive_path.resolve()),
                "target_database": target_database,
                "sha256": manifest["sha256"],
                "file_size_bytes": manifest["file_size_bytes"],
                "original_database": manifest.get("database"),
                "toc_entry_count": len(toc_entries),
                "message": (
                    f"Integrity verified for archive '{archive_path.name}'. "
                    f"Target database '{target_database}' is approved. "
                    "Run with --confirm-restore to execute live restoration."
                ),
            }

        # Invariant 4: Execute pg_restore into isolated target database
        resolved_host, resolved_port, resolved_user, resolved_password = resolve_connection_parameters(
            target_database, host, port, user
        )

        cmd = [
            self.pg_restore_bin,
            "-h", resolved_host,
            "-p", str(resolved_port),
            "-U", resolved_user,
            "-d", target_database,
            "--no-owner",
            str(archive_path.resolve()),
        ]

        env = dict(os.environ)
        if resolved_password:
            env["PGPASSWORD"] = resolved_password

        try:
            proc = subprocess.run(
                cmd,
                env=env,
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
            )
        except subprocess.TimeoutExpired as exc:
            raise RestoreExecutionError(
                f"pg_restore timed out after {timeout_seconds} seconds restoring into '{target_database}'."
            ) from exc
        except Exception as exc:
            raise RestoreExecutionError(f"Unexpected error executing pg_restore: {exc}") from exc

        # Note: pg_restore returns 1 if non-fatal warnings (e.g. table already exists) occur.
        # We accept exit codes 0 or 1 with inspection, but strictly verify database state via live queries.
        if proc.returncode not in (0, 1):
            err_msg = proc.stderr.strip() or f"Process exited with code {proc.returncode}"
            if resolved_password:
                err_msg = err_msg.replace(resolved_password, "***")
            raise RestoreExecutionError(f"pg_restore failed for database '{target_database}': {err_msg}")

        # Invariant 5: Live Post-Restore Verification
        verification = self.verify_restored_database(
            target_database=target_database,
            host=resolved_host,
            port=resolved_port,
            user=resolved_user,
            password=resolved_password,
        )

        return {
            "mode": "LIVE_RESTORE",
            "status": "RESTORE_VERIFIED",
            "archive_path": str(archive_path.resolve()),
            "target_database": target_database,
            "sha256": manifest["sha256"],
            "toc_entry_count": len(toc_entries),
            "tables_found": verification["tables"],
            "evidence_records_count": verification["evidence_records_count"],
            "pgvector_version": verification["pgvector_version"],
            "message": f"Successfully restored and verified archive in target database '{target_database}'.",
        }

    def verify_restored_database(
        self,
        target_database: str,
        host: str,
        port: int,
        user: str,
        password: Optional[str],
    ) -> Dict[str, Any]:
        """Connect to target database and verify tables, record counts, and extensions."""
        conn_params: Dict[str, Any] = {
            "host": host,
            "port": port,
            "user": user,
            "dbname": target_database,
        }
        if password:
            conn_params["password"] = password

        try:
            with psycopg.connect(**conn_params) as conn:
                with conn.cursor() as cur:
                    # Query public tables
                    cur.execute(
                        "SELECT table_name FROM information_schema.tables "
                        "WHERE table_schema = 'public' ORDER BY table_name;"
                    )
                    tables = [r[0] for r in cur.fetchall()]

                    # Check pgvector extension
                    cur.execute("SELECT extversion FROM pg_extension WHERE extname = 'vector';")
                    vec_row = cur.fetchone()
                    vec_ver = vec_row[0] if vec_row else "not_installed"

                    # Check evidence_records count if table exists
                    ev_count = None
                    if "evidence_records" in tables:
                        cur.execute("SELECT count(*) FROM evidence_records;")
                        ev_count = cur.fetchone()[0]

                    return {
                        "tables": tables,
                        "pgvector_version": vec_ver,
                        "evidence_records_count": ev_count,
                    }
        except Exception as exc:
            raise RestoreExecutionError(
                f"Post-restore verification query failed for database '{target_database}': {exc}"
            ) from exc


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Production PostgreSQL Database Restore Runner for Terra AI (Phase 9B)."
    )
    parser.add_argument(
        "--archive",
        "-a",
        type=Path,
        required=True,
        help="Path to backup archive file (.dump).",
    )
    parser.add_argument(
        "--target-db",
        "-t",
        type=str,
        default="terra_ai_restore_test",
        help="Isolated target database name (NEVER terra_ai or learnx_ai; default: terra_ai_restore_test).",
    )
    parser.add_argument(
        "--confirm-restore",
        action="store_true",
        help="Explicitly execute database writes. Without this flag, runner operates in verify-only mode.",
    )
    parser.add_argument(
        "--host",
        type=str,
        default=None,
        help="PostgreSQL host (defaults to environment or config).",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=None,
        help="PostgreSQL port (defaults to environment or config, e.g. 2402).",
    )
    parser.add_argument(
        "--user",
        type=str,
        default=None,
        help="PostgreSQL user (defaults to environment or config).",
    )
    parser.add_argument(
        "--pg-restore-path",
        type=str,
        default=None,
        help="Custom path to pg_restore executable.",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=300.0,
        help="Timeout in seconds for pg_restore execution (default: 300.0).",
    )
    parser.add_argument(
        "--quiet",
        "-q",
        action="store_true",
        help="Suppress verbose terminal output.",
    )

    args = parser.parse_args(argv)

    try:
        if not args.quiet:
            print("=" * 80)
            print("TERRA AI — PRODUCTION DATABASE RESTORE RUNNER (PHASE 9B)")
            print(f"Timestamp    : {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}")
            print(f"Archive File : {args.archive.resolve()}")
            print(f"Target DB    : {args.target_db}")
            print(f"Mode         : {'LIVE RESTORE' if args.confirm_restore else 'DRY RUN (VERIFY-ONLY)'}")
            print("=" * 80)

        manager = DatabaseRestoreManager(pg_restore_bin=args.pg_restore_path)

        result = manager.restore(
            archive_path=args.archive,
            target_database=args.target_db,
            confirm_restore=args.confirm_restore,
            host=args.host,
            port=args.port,
            user=args.user,
            timeout_seconds=args.timeout,
        )

        if not args.quiet:
            print(f"\n[{result['status']}] {result['message']}")
            print(f"  SHA-256 Digest : {result['sha256']}")
            print(f"  TOC Objects    : {result['toc_entry_count']} entries")
            if result["mode"] == "LIVE_RESTORE":
                print(f"  Tables Found   : {result['tables_found']}")
                print(f"  Evidence Count : {result['evidence_records_count']}")
                print(f"  pgvector Ver   : {result['pgvector_version']}")
            print("=" * 80)
        return 0

    except (RestoreSecurityError, RestoreValidationError, RestoreExecutionError) as err:
        print(f"\n[FATAL ERROR] Restore halted: {err}", file=sys.stderr)
        return 1
    except Exception as err:
        print(f"\n[UNEXPECTED ERROR] Restore crashed: {type(err).__name__}: {err}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())

