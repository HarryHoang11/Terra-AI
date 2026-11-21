#!/usr/bin/env python3
"""Production Database Backup Runner for Terra AI (Phase 9B).

Performs secure, verifiable, atomic PostgreSQL database backups using the official pg_dump utility.

Key Safety & Reliability Invariants:
1. Strict database allowlist enforcement: only 'terra_ai' and 'terra_ai_test' permitted.
2. Custom archive format (-Fc) enabling compressed, selective, verifiable restoration.
3. Zero CLI credentials exposure: passwords supplied strictly via process-isolated environment variables.
4. Pre-flight health checks: verifies target database, disk space, and binary executability before dumping.
5. Atomic write: writes to temporary archive file first; publishes official backup only on complete success.
6. Cryptographic integrity: calculates SHA-256 digest and generates paired JSON metadata manifest.
7. Non-destructive: never overwrites existing archives or deletes valid backups on failure.

Usage:
    python scripts/backup_db.py [--database terra_ai|terra_ai_test] [--output-dir backups/]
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
import uuid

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

from services.retrieval.repository_contract import get_test_database_url, sanitize_db_url

ALLOWED_DATABASES: Set[str] = {"terra_ai", "terra_ai_test"}
DEFAULT_BACKUP_DIR = REPO_ROOT / "backups"
MIN_FREE_SPACE_BYTES = 100 * 1024 * 1024  # 100 MB safety buffer

STANDARD_PG_BIN_DIRS = [
    r"C:\Program Files\PostgreSQL\18\bin",
    r"C:\Program Files\PostgreSQL\17\bin",
    r"C:\Program Files\PostgreSQL\16\bin",
    r"C:\Program Files (x86)\PostgreSQL\18\bin",
    os.path.expandvars(r"%LOCALAPPDATA%\Programs\PostgreSQL\18\bin"),
]


class BackupSecurityError(Exception):
    """Raised when backup violates security policies, allowlists, or safety bounds."""
    pass


class BackupExecutionError(Exception):
    """Raised when pg_dump fails, times out, or produces invalid output."""
    pass


def resolve_pg_dump(custom_path: Optional[str] = None) -> str:
    """Locate the official pg_dump executable via argument, env var, PATH, or standard locations."""
    if custom_path:
        path = Path(custom_path)
        if path.is_file() and os.access(str(path), os.X_OK):
            return str(path)
        raise BackupSecurityError(f"Specified pg_dump binary not found or not executable: {custom_path}")

    env_path = os.environ.get("PG_DUMP_PATH") or os.environ.get("PGDUMP_PATH")
    if env_path and os.path.isfile(env_path) and os.access(env_path, os.X_OK):
        return env_path

    # Check PATH
    which_dump = shutil.which("pg_dump")
    if which_dump:
        return which_dump

    # Check standard Windows PostgreSQL install paths
    for std_dir in STANDARD_PG_BIN_DIRS:
        candidate = Path(std_dir) / "pg_dump.exe"
        if candidate.is_file():
            return str(candidate)

    raise BackupSecurityError(
        "PostgreSQL pg_dump executable was not found. Please install PostgreSQL client tools "
        "or specify path via --pg-dump-path or PG_DUMP_PATH environment variable."
    )


def get_pg_dump_version(pg_dump_bin: str) -> str:
    """Retrieve pg_dump version string."""
    try:
        proc = subprocess.run([pg_dump_bin, "--version"], capture_output=True, text=True, timeout=5)
        if proc.returncode == 0:
            return proc.stdout.strip()
    except Exception:
        pass
    return "unknown"


def calculate_sha256(file_path: Path) -> str:
    """Compute cryptographic SHA-256 digest of a file in streaming chunks."""
    h = hashlib.sha256()
    with open(file_path, "rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()


def get_free_disk_space_bytes(path: Path) -> int:
    """Get available free disk space in bytes for given directory path."""
    try:
        usage = shutil.disk_usage(str(path.resolve()))
        return usage.free
    except Exception:
        return 0


def resolve_connection_parameters(
    database: str,
    host: Optional[str] = None,
    port: Optional[int] = None,
    user: Optional[str] = None,
) -> Tuple[str, int, str, Optional[str]]:
    """Resolve database host, port, user, and password securely without exposing in CLI arguments.
    
    Priority hierarchy:
    1. CLI parameters / direct arguments
    2. Connection URL from get_test_database_url() or TERRA_DB_URL
    3. Standard PostgreSQL environment variables (PGHOST, PGPORT, PGUSER, PGPASSWORD)
    4. Safe localhost defaults
    """
    db_url = get_test_database_url() if database == "terra_ai_test" else os.environ.get("TERRA_DB_URL")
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


class DatabaseBackupManager:
    """Production-grade PostgreSQL database backup manager."""

    def __init__(
        self,
        output_dir: Optional[Path] = None,
        pg_dump_bin: Optional[str] = None,
    ):
        self.output_dir = Path(output_dir or DEFAULT_BACKUP_DIR)
        self.pg_dump_bin = resolve_pg_dump(pg_dump_bin)
        self.pg_dump_version = get_pg_dump_version(self.pg_dump_bin)

    def backup(
        self,
        database: str,
        host: Optional[str] = None,
        port: Optional[int] = None,
        user: Optional[str] = None,
        timeout_seconds: float = 300.0,
    ) -> Dict[str, Any]:
        """Perform atomic, validated backup of target database.
        
        Returns:
            Dict containing backup summary and manifest metadata.
        Raises:
            BackupSecurityError on policy violation or allowlist failure.
            BackupExecutionError on dump process error or timeout.
        """
        # Invariant 1: Strict database allowlist check
        if database not in ALLOWED_DATABASES:
            raise BackupSecurityError(
                f"Database '{database}' is not in the allowed backup list: {sorted(ALLOWED_DATABASES)}. "
                "Automatic backup of arbitrary databases is strictly prohibited."
            )

        # Invariant 2: Ensure destination directory exists and check disk space
        self.output_dir.mkdir(parents=True, exist_ok=True)
        free_space = get_free_disk_space_bytes(self.output_dir)
        if free_space < MIN_FREE_SPACE_BYTES:
            raise BackupSecurityError(
                f"Insufficient disk space in '{self.output_dir}'. Available: {free_space / 1024 / 1024:.1f} MB, "
                f"Required minimum: {MIN_FREE_SPACE_BYTES / 1024 / 1024:.1f} MB."
            )

        resolved_host, resolved_port, resolved_user, resolved_password = resolve_connection_parameters(
            database, host, port, user
        )

        now_utc = datetime.now(timezone.utc)
        timestamp_slug = now_utc.strftime("%Y%m%d_%H%M%SZ")
        short_id = uuid.uuid4().hex[:8]

        archive_filename = f"{database}_{timestamp_slug}_{short_id}.dump"
        manifest_filename = f"{database}_{timestamp_slug}_{short_id}.manifest.json"

        official_archive_path = self.output_dir / archive_filename
        official_manifest_path = self.output_dir / manifest_filename
        temp_archive_path = self.output_dir / f".{archive_filename}.tmp"

        # Invariant 3: Never overwrite existing backup files
        if official_archive_path.exists() or official_manifest_path.exists():
            raise BackupSecurityError(f"Backup file '{archive_filename}' already exists. Overwriting prohibited.")

        # Prepare pg_dump command arguments
        # -Fc: Custom archive format (compressed, binary, flexible for pg_restore)
        # --no-owner: Prevents hardcoded ownership issues on restore
        cmd = [
            self.pg_dump_bin,
            "-h", resolved_host,
            "-p", str(resolved_port),
            "-U", resolved_user,
            "-d", database,
            "-Fc",
            "--no-owner",
            "-f", str(temp_archive_path),
        ]

        # Invariant 4: Passwords passed strictly via subprocess-isolated environment
        env = dict(os.environ)
        if resolved_password:
            env["PGPASSWORD"] = resolved_password

        # Execute dump to temporary file
        try:
            proc = subprocess.run(
                cmd,
                env=env,
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
            )
        except subprocess.TimeoutExpired as exc:
            # Clean up temporary artifact on timeout
            if temp_archive_path.exists():
                try:
                    temp_archive_path.unlink()
                except Exception:
                    pass
            raise BackupExecutionError(
                f"pg_dump timed out after {timeout_seconds} seconds for database '{database}'."
            ) from exc
        except Exception as exc:
            if temp_archive_path.exists():
                try:
                    temp_archive_path.unlink()
                except Exception:
                    pass
            raise BackupExecutionError(f"Unexpected error launching pg_dump: {exc}") from exc

        # Check return code
        if proc.returncode != 0:
            if temp_archive_path.exists():
                try:
                    temp_archive_path.unlink()
                except Exception:
                    pass
            err_msg = proc.stderr.strip() or f"Process exited with code {proc.returncode}"
            # Ensure passwords are never present in stderr message
            if resolved_password:
                err_msg = err_msg.replace(resolved_password, "***")
            raise BackupExecutionError(f"pg_dump failed for database '{database}': {err_msg}")

        # Verify temporary archive was generated and is not empty
        if not temp_archive_path.exists() or temp_archive_path.stat().st_size == 0:
            if temp_archive_path.exists():
                temp_archive_path.unlink()
            raise BackupExecutionError(f"pg_dump generated empty or missing archive for database '{database}'.")

        # Invariant 5: Atomic promotion of temporary archive to official archive
        try:
            temp_archive_path.rename(official_archive_path)
        except Exception as rename_err:
            if temp_archive_path.exists():
                temp_archive_path.unlink()
            raise BackupExecutionError(f"Failed to publish backup archive: {rename_err}") from rename_err

        # Invariant 6: Calculate SHA-256 digest on published archive
        file_size_bytes = official_archive_path.stat().st_size
        sha256_hash = calculate_sha256(official_archive_path)

        # Invariant 7: Generate paired cryptographic JSON manifest (NO secrets/passwords stored)
        manifest: Dict[str, Any] = {
            "schema_version": "1.0",
            "database": database,
            "timestamp_utc": now_utc.isoformat(),
            "archive_filename": archive_filename,
            "manifest_filename": manifest_filename,
            "file_size_bytes": file_size_bytes,
            "sha256": sha256_hash,
            "format": "custom",
            "pg_dump_version": self.pg_dump_version,
            "host": resolved_host,
            "port": resolved_port,
            "user": resolved_user,
            "status": "COMPLETED",
        }

        # Write manifest file atomically
        temp_manifest_path = self.output_dir / f".{manifest_filename}.tmp"
        temp_manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        temp_manifest_path.rename(official_manifest_path)

        return {
            "status": "SUCCESS",
            "database": database,
            "archive_path": str(official_archive_path),
            "manifest_path": str(official_manifest_path),
            "file_size_bytes": file_size_bytes,
            "sha256": sha256_hash,
            "timestamp_utc": manifest["timestamp_utc"],
            "pg_dump_version": self.pg_dump_version,
        }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Production PostgreSQL Database Backup Runner for Terra AI (Phase 9B)."
    )
    parser.add_argument(
        "--database",
        "-d",
        choices=sorted(ALLOWED_DATABASES),
        default="terra_ai",
        help="Target database to backup (default: terra_ai).",
    )
    parser.add_argument(
        "--output-dir",
        "-o",
        type=Path,
        default=DEFAULT_BACKUP_DIR,
        help=f"Directory to save backup archives and manifests (default: {DEFAULT_BACKUP_DIR}).",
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
        "--pg-dump-path",
        type=str,
        default=None,
        help="Custom path to pg_dump executable.",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=300.0,
        help="Timeout in seconds for pg_dump execution (default: 300.0).",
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
            print("TERRA AI — PRODUCTION DATABASE BACKUP RUNNER (PHASE 9B)")
            print(f"Timestamp   : {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}")
            print(f"Target DB   : {args.database}")
            print(f"Output Dir  : {args.output_dir.resolve()}")
            print("=" * 80)

        manager = DatabaseBackupManager(
            output_dir=args.output_dir,
            pg_dump_bin=args.pg_dump_path,
        )

        result = manager.backup(
            database=args.database,
            host=args.host,
            port=args.port,
            user=args.user,
            timeout_seconds=args.timeout,
        )

        if not args.quiet:
            print("\n[SUCCESS] Backup completed successfully:")
            print(f"  Archive Path   : {result['archive_path']}")
            print(f"  Manifest Path  : {result['manifest_path']}")
            print(f"  Size           : {result['file_size_bytes']:,} bytes ({result['file_size_bytes'] / 1024 / 1024:.2f} MB)")
            print(f"  SHA-256 Digest : {result['sha256']}")
            print(f"  Tool Version   : {result['pg_dump_version']}")
            print("=" * 80)
        return 0

    except (BackupSecurityError, BackupExecutionError) as err:
        print(f"\n[FATAL ERROR] Backup aborted: {err}", file=sys.stderr)
        return 1
    except Exception as err:
        print(f"\n[UNEXPECTED ERROR] Backup crashed: {type(err).__name__}: {err}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())

