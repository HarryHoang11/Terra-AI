"""Version-Controlled, Checksum-Verified PostgreSQL Schema Migrator for Terra Trace.

Guarantees:
1. Migrations are ordered deterministically by filename prefix (e.g., 001_*.sql, 002_*.sql).
2. Each applied migration records its SHA-256 checksum in `schema_migrations`.
3. Re-running fails closed if an already-applied migration file was tampered with.
4. Each migration executes atomically inside an explicit PostgreSQL transaction.
5. `pgvector` extension check degrades safely when running under non-superuser roles if already installed.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
from pathlib import Path
from typing import List, Optional

import psycopg

from packages.config.settings import sanitize_error_message


class MigrationError(RuntimeError):
    """Raised when schema migration execution or checksum verification fails."""


@dataclass(frozen=True)
class MigrationRecord:
    version: str
    filename: str
    checksum_sha256: str


DEFAULT_MIGRATIONS_DIR = Path(__file__).resolve().parent.parent.parent / "db" / "migrations"


class SchemaMigrator:
    """Applies and verifies ordered SQL migrations against a PostgreSQL database."""

    def __init__(self, db_url: str, migrations_dir: Optional[Path] = None) -> None:
        if not db_url:
            raise MigrationError("Database URL is required for SchemaMigrator.")
        self.db_url = db_url
        self.migrations_dir = Path(migrations_dir) if migrations_dir else DEFAULT_MIGRATIONS_DIR

    @staticmethod
    def _sha256(content: str) -> str:
        return hashlib.sha256(content.encode("utf-8")).hexdigest()

    def discover_migrations(self) -> List[tuple[MigrationRecord, str]]:
        if not self.migrations_dir.exists():
            raise MigrationError(f"Migrations directory does not exist: {self.migrations_dir}")
        files = sorted(p for p in self.migrations_dir.iterdir() if p.is_file() and p.suffix == ".sql")
        discovered: List[tuple[MigrationRecord, str]] = []
        for path in files:
            version = path.stem.split("_", 1)[0]
            sql_text = path.read_text(encoding="utf-8")
            rec = MigrationRecord(
                version=version,
                filename=path.name,
                checksum_sha256=self._sha256(sql_text),
            )
            discovered.append((rec, sql_text))
        return discovered

    def _ensure_tracking_table(self, conn: psycopg.Connection) -> None:
        with conn.cursor() as cur:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    version VARCHAR(64) PRIMARY KEY,
                    filename VARCHAR(255) NOT NULL,
                    checksum_sha256 VARCHAR(64) NOT NULL,
                    applied_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                """
            )
            # Ensure vector extension if not present (avoid superuser error if already installed)
            cur.execute("SELECT 1 FROM pg_extension WHERE extname = 'vector';")
            if cur.fetchone() is None:
                cur.execute("CREATE EXTENSION IF NOT EXISTS vector;")
        conn.commit()

    def get_applied(self) -> dict[str, MigrationRecord]:
        try:
            with psycopg.connect(self.db_url, connect_timeout=5) as conn:
                self._ensure_tracking_table(conn)
                with conn.cursor() as cur:
                    cur.execute(
                        "SELECT version, filename, checksum_sha256 FROM schema_migrations ORDER BY version ASC;"
                    )
                    return {
                        r[0]: MigrationRecord(version=r[0], filename=r[1], checksum_sha256=r[2])
                        for r in cur.fetchall()
                    }
        except Exception as exc:
            raise MigrationError(f"Failed to query schema_migrations: {sanitize_error_message(exc)}") from exc

    def migrate(self) -> List[MigrationRecord]:
        """Apply any pending SQL migrations atomically and return newly applied records."""
        discovered = self.discover_migrations()
        newly_applied: List[MigrationRecord] = []
        try:
            with psycopg.connect(self.db_url, connect_timeout=10) as conn:
                self._ensure_tracking_table(conn)
                with conn.cursor() as cur:
                    cur.execute("SELECT pg_advisory_lock(99812345);")
                try:
                    with conn.cursor() as cur:
                        cur.execute("SELECT version, filename, checksum_sha256 FROM schema_migrations;")
                        applied = {
                            r[0]: MigrationRecord(version=r[0], filename=r[1], checksum_sha256=r[2])
                            for r in cur.fetchall()
                        }

                    for rec, sql_text in discovered:
                        if rec.version in applied:
                            prev = applied[rec.version]
                            if prev.checksum_sha256 != rec.checksum_sha256:
                                raise MigrationError(
                                    f"Checksum drift detected for migration '{rec.filename}': "
                                    f"recorded {prev.checksum_sha256}, current {rec.checksum_sha256}."
                                )
                            continue

                        with conn.transaction():
                            with conn.cursor() as cur:
                                cur.execute(sql_text)
                                cur.execute(
                                    """
                                    INSERT INTO schema_migrations (version, filename, checksum_sha256)
                                    VALUES (%s, %s, %s);
                                    """,
                                    (rec.version, rec.filename, rec.checksum_sha256),
                                )
                        newly_applied.append(rec)
                finally:
                    with conn.cursor() as cur:
                        cur.execute("SELECT pg_advisory_unlock(99812345);")
                    conn.commit()
            return newly_applied
        except MigrationError:
            raise
        except Exception as exc:
            raise MigrationError(f"Migration execution failed: {sanitize_error_message(exc)}") from exc

    def verify_checksums(self) -> tuple[bool, str]:
        """Verify all applied migrations match on-disk SQL checksums."""
        discovered = {rec.version: rec for rec, _ in self.discover_migrations()}
        applied = self.get_applied()
        for ver, rec in applied.items():
            if ver not in discovered:
                return False, f"Applied migration '{ver}' ({rec.filename}) missing from disk."
            if discovered[ver].checksum_sha256 != rec.checksum_sha256:
                return False, f"Checksum mismatch on migration '{ver}' ({rec.filename})."
        pending = [v for v in discovered if v not in applied]
        return True, f"Verified {len(applied)} applied migrations ({len(pending)} pending)."
