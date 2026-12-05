"""Persistent Storage Backends for Terra AI Audit Ledger (Phase 9C).

Provides pluggable, verifiable, append-only storage backends:
1. PostgresAuditBackend: Production-grade, transaction-safe, append-only PostgreSQL storage
   with database-level immutability triggers and sequence continuity enforcement.
2. JsonlAuditBackend: Thread-safe, durable file-based JSONL storage with atomic fsync.
3. InMemoryAuditBackend: Lightweight in-memory storage for isolated offline unit tests.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import threading
from typing import Any, Dict, List, Optional, Tuple

from packages.config.settings import (
    get_test_database_url,
    sanitize_error_message,
    validate_sql_identifier,
)
from packages.schemas.audit import (
    AuditLogEntry,
    GENESIS_HASH,
)


class AuditPersistenceError(Exception):
    """Raised when an audit entry fails to persist or cannot be retrieved from storage."""
    pass


class AuditChainIntegrityError(Exception):
    """Raised when cryptographic chain corruption, sequence gap, or tampering is detected."""
    pass


def sanitize_db_credentials(url_or_msg: Any) -> str:
    """Mask passwords and credentials in database URLs or exception messages."""
    return sanitize_error_message(url_or_msg)


class AuditStorageBackend(ABC):
    """Abstract interface defining the contract for persistent audit ledger storage."""

    @abstractmethod
    def append(self, entry: AuditLogEntry) -> None:
        """Persist a single pre-built audit log entry to storage."""
        pass

    @abstractmethod
    def append_event(
        self,
        request_id: str,
        component: str,
        sanitized_text: str,
        redaction_count: int,
        contains_pii: bool,
        metadata: Dict[str, Any],
    ) -> AuditLogEntry:
        """Atomically determine tip, compute hash chain, and persist new audit entry."""
        pass

    @abstractmethod
    def fetch_all(self) -> List[AuditLogEntry]:
        """Fetch all committed audit entries in strict chronological order."""
        pass

    @abstractmethod
    def fetch_range(self, offset: int, limit: int) -> List[AuditLogEntry]:
        """Fetch a slice of committed audit entries."""
        pass

    @abstractmethod
    def get_tip(self) -> Optional[AuditLogEntry]:
        """Fetch the most recent committed audit entry, or None if ledger is empty."""
        pass

    @abstractmethod
    def get_count(self) -> int:
        """Return total count of committed audit entries."""
        pass

    @abstractmethod
    def verify_integrity(self) -> Tuple[bool, str]:
        """Verify the cryptographic hash chain and sequence continuity of all stored entries."""
        pass

    def close(self) -> None:
        """Release underlying connections or resources."""
        pass


class InMemoryAuditBackend(AuditStorageBackend):
    """In-memory storage backend for fast, isolated mock/unit testing."""

    def __init__(self, entries: Optional[List[AuditLogEntry]] = None):
        self._entries: List[AuditLogEntry] = list(entries or [])
        self._lock = threading.RLock()

    @property
    def entries(self) -> List[AuditLogEntry]:
        return self._entries

    def append(self, entry: AuditLogEntry) -> None:
        with self._lock:
            self._entries.append(entry)

    def append_event(
        self,
        request_id: str,
        component: str,
        sanitized_text: str,
        redaction_count: int,
        contains_pii: bool,
        metadata: Dict[str, Any],
    ) -> AuditLogEntry:
        with self._lock:
            prev_hash = self._entries[-1].payload_sha256 if self._entries else GENESIS_HASH
            hash_input = f"{prev_hash}:{request_id}:{component}:{sanitized_text}"
            payload_hash = hashlib.sha256(hash_input.encode("utf-8")).hexdigest()
            audit_id = f"audit-{hashlib.sha256(f'{request_id}:{component}:{sanitized_text}'.encode('utf-8')).hexdigest()[:16]}"
            entry = AuditLogEntry(
                audit_id=audit_id,
                timestamp=datetime.now(timezone.utc),
                request_id=request_id,
                component=component,
                sanitized_text=sanitized_text,
                redaction_count=redaction_count,
                contains_pii=contains_pii,
                prev_hash=prev_hash,
                payload_sha256=payload_hash,
                metadata=metadata,
            )
            self._entries.append(entry)
            return entry

    def fetch_all(self) -> List[AuditLogEntry]:
        with self._lock:
            return list(self._entries)

    def fetch_range(self, offset: int, limit: int) -> List[AuditLogEntry]:
        with self._lock:
            return list(self._entries[offset : offset + limit])

    def get_tip(self) -> Optional[AuditLogEntry]:
        with self._lock:
            return self._entries[-1] if self._entries else None

    def get_count(self) -> int:
        with self._lock:
            return len(self._entries)

    def verify_integrity(self) -> Tuple[bool, str]:
        with self._lock:
            expected_prev = GENESIS_HASH
            for idx, entry in enumerate(self._entries):
                if entry.prev_hash != expected_prev:
                    return False, f"Hash mismatch at index {idx}: expected prev_hash '{expected_prev}', got '{entry.prev_hash}'"
                hash_input = f"{entry.prev_hash}:{entry.request_id}:{entry.component}:{entry.sanitized_text}"
                recomputed = hashlib.sha256(hash_input.encode("utf-8")).hexdigest()
                if entry.payload_sha256 != recomputed:
                    return False, f"Payload hash corruption at index {idx}"
                expected_prev = entry.payload_sha256
            return True, f"In-memory ledger verified ({len(self._entries)} entries)."


class JsonlAuditBackend(AuditStorageBackend):
    """Durable file-based JSONL audit ledger with thread-locking and atomic fsync."""

    def __init__(self, file_path: Path | str):
        self.file_path = Path(file_path).resolve()
        self.file_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()

        # Touch file if does not exist
        if not self.file_path.exists():
            self.file_path.touch(exist_ok=True)

    def append(self, entry: AuditLogEntry) -> None:
        """Atomically append an audit entry to the JSONL ledger and flush to disk."""
        with self._lock:
            try:
                line = json.dumps(entry.model_dump(mode="json"), ensure_ascii=False) + "\n"
                with open(self.file_path, "a", encoding="utf-8") as fp:
                    fp.write(line)
                    fp.flush()
                    os.fsync(fp.fileno())
            except Exception as exc:
                raise AuditPersistenceError(f"Failed to append audit entry to JSONL file '{self.file_path}': {exc}") from exc

    def append_event(
        self,
        request_id: str,
        component: str,
        sanitized_text: str,
        redaction_count: int,
        contains_pii: bool,
        metadata: Dict[str, Any],
    ) -> AuditLogEntry:
        with self._lock:
            tip = self.get_tip()
            prev_hash = tip.payload_sha256 if tip is not None else GENESIS_HASH
            hash_input = f"{prev_hash}:{request_id}:{component}:{sanitized_text}"
            payload_hash = hashlib.sha256(hash_input.encode("utf-8")).hexdigest()
            audit_id = f"audit-{hashlib.sha256(f'{request_id}:{component}:{sanitized_text}'.encode('utf-8')).hexdigest()[:16]}"
            entry = AuditLogEntry(
                audit_id=audit_id,
                timestamp=datetime.now(timezone.utc),
                request_id=request_id,
                component=component,
                sanitized_text=sanitized_text,
                redaction_count=redaction_count,
                contains_pii=contains_pii,
                prev_hash=prev_hash,
                payload_sha256=payload_hash,
                metadata=metadata,
            )
            # Write directly while holding lock
            try:
                line = json.dumps(entry.model_dump(mode="json"), ensure_ascii=False) + "\n"
                with open(self.file_path, "a", encoding="utf-8") as fp:
                    fp.write(line)
                    fp.flush()
                    os.fsync(fp.fileno())
            except Exception as exc:
                raise AuditPersistenceError(f"Failed to append audit entry to JSONL file '{self.file_path}': {exc}") from exc
            return entry

    def fetch_all(self) -> List[AuditLogEntry]:
        """Read and validate all audit records from the JSONL file."""
        with self._lock:
            if not self.file_path.exists():
                return []
            entries: List[AuditLogEntry] = []
            try:
                with open(self.file_path, "r", encoding="utf-8", errors="replace") as fp:
                    for line_num, line in enumerate(fp, start=1):
                        stripped = line.strip()
                        if not stripped:
                            continue
                        try:
                            data = json.loads(stripped)
                            entries.append(AuditLogEntry.model_validate(data))
                        except Exception as parse_err:
                            raise AuditChainIntegrityError(
                                f"Corrupted JSONL record at line {line_num} in '{self.file_path}': {parse_err}"
                            ) from parse_err
                return entries
            except AuditChainIntegrityError:
                raise
            except Exception as exc:
                raise AuditPersistenceError(f"Failed to read audit records from '{self.file_path}': {exc}") from exc

    def fetch_range(self, offset: int, limit: int) -> List[AuditLogEntry]:
        all_entries = self.fetch_all()
        return all_entries[offset : offset + limit]

    def get_tip(self) -> Optional[AuditLogEntry]:
        entries = self.fetch_all()
        return entries[-1] if entries else None

    def get_count(self) -> int:
        return len(self.fetch_all())

    def verify_integrity(self) -> Tuple[bool, str]:
        """Verify JSON parsing, hash chain linkage, and payload digests."""
        try:
            entries = self.fetch_all()
        except Exception as exc:
            return False, f"Failed to load records for integrity check: {exc}"

        expected_prev = GENESIS_HASH
        for idx, entry in enumerate(entries):
            if entry.prev_hash != expected_prev:
                return False, (
                    f"Chain broken at entry {idx} (audit_id='{entry.audit_id}'): "
                    f"expected prev_hash '{expected_prev}', found '{entry.prev_hash}'."
                )
            hash_input = f"{entry.prev_hash}:{entry.request_id}:{entry.component}:{entry.sanitized_text}"
            recomputed = hashlib.sha256(hash_input.encode("utf-8")).hexdigest()
            if entry.payload_sha256 != recomputed:
                return False, (
                    f"Digest mismatch at entry {idx} (audit_id='{entry.audit_id}'): "
                    f"payload_sha256 '{entry.payload_sha256}' does not match recomputed '{recomputed}'."
                )
            expected_prev = entry.payload_sha256

        return True, f"JSONL audit ledger verified successfully ({len(entries)} entries)."


def get_audit_ledger_ddl(table_name: str = "audit_log_entries") -> str:
    """Generate idempotent DDL for the append-only audit ledger with immutability trigger."""
    validate_sql_identifier(table_name, kind="audit ledger table")
    fn_name = "prevent_audit_log_modification" if table_name == "audit_log_entries" else f"prevent_{table_name}_modification"
    trg_name = "trg_prevent_audit_log_modification" if table_name == "audit_log_entries" else f"trg_prevent_{table_name}_modification"
    validate_sql_identifier(fn_name, kind="trigger function")
    validate_sql_identifier(trg_name, kind="trigger")

    return f"""
CREATE TABLE IF NOT EXISTS {table_name} (
    sequence_number BIGSERIAL PRIMARY KEY,
    audit_id VARCHAR(64) UNIQUE NOT NULL,
    timestamp TIMESTAMPTZ NOT NULL,
    request_id VARCHAR(128) NOT NULL,
    component VARCHAR(64) NOT NULL,
    sanitized_text TEXT NOT NULL,
    redaction_count INT NOT NULL DEFAULT 0,
    contains_pii BOOLEAN NOT NULL DEFAULT FALSE,
    prev_hash VARCHAR(64) NOT NULL,
    payload_sha256 VARCHAR(64) NOT NULL,
    metadata JSONB DEFAULT '{{}}'::jsonb,
    created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_{table_name}_request_id ON {table_name}(request_id);
CREATE INDEX IF NOT EXISTS idx_{table_name}_component ON {table_name}(component);
CREATE INDEX IF NOT EXISTS idx_{table_name}_payload_sha256 ON {table_name}(payload_sha256);
CREATE INDEX IF NOT EXISTS idx_{table_name}_timestamp ON {table_name}(timestamp);

-- Immutability Guard: Trigger strictly blocking UPDATE and DELETE
CREATE OR REPLACE FUNCTION {fn_name}()
RETURNS TRIGGER AS $$
BEGIN
    RAISE EXCEPTION 'Audit ledger records are strictly append-only: UPDATE and DELETE operations are forbidden.';
END;
$$ LANGUAGE plpgsql;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_trigger WHERE tgname = '{trg_name}'
    ) THEN
        CREATE TRIGGER {trg_name}
        BEFORE UPDATE OR DELETE ON {table_name}
        FOR EACH ROW
        EXECUTE FUNCTION {fn_name}();
    END IF;
END $$;
"""

POSTGRES_AUDIT_LEDGER_DDL = get_audit_ledger_ddl("audit_log_entries")


class PostgresAuditBackend(AuditStorageBackend):
    """Production-grade PostgreSQL append-only audit ledger backend with connection pooling."""

    def __init__(
        self,
        db_url: Optional[str] = None,
        table_name: str = "audit_log_entries",
        connect_timeout: int = 5,
        auto_init: bool = True,
        use_pool: bool = True,
        pool_min_size: int = 2,
        pool_max_size: int = 10,
        pool_timeout: float = 5.0,
        pool: Optional[Any] = None,
    ):
        self.db_url = db_url or os.environ.get("TERRA_AUDIT_DB_URL") or get_test_database_url()
        self.table_name = validate_sql_identifier(table_name, kind="audit ledger table")
        self.connect_timeout = connect_timeout
        self.use_pool = use_pool
        self.pool_min_size = pool_min_size
        self.pool_max_size = pool_max_size
        self.pool_timeout = pool_timeout
        self._pool = pool
        self._pool_lock = threading.RLock()

        if not self.db_url:
            raise AuditPersistenceError(
                "No PostgreSQL database URL provided. Set TERRA_AUDIT_DB_URL or TERRA_TEST_DB_URL."
            )

        if auto_init:
            self.init_schema()

    def _get_or_create_pool(self):
        if self._pool is None:
            with self._pool_lock:
                if self._pool is None:
                    try:
                        from psycopg_pool import ConnectionPool
                        self._pool = ConnectionPool(
                            conninfo=self.db_url,
                            min_size=self.pool_min_size,
                            max_size=self.pool_max_size,
                            timeout=self.pool_timeout,
                            open=True,
                        )
                    except Exception as exc:
                        clean_err = sanitize_db_credentials(exc)
                        raise AuditPersistenceError(f"Database connection pool initialization failed: {clean_err}") from exc
        return self._pool

    @contextmanager
    def _get_connection(self, timeout: Optional[float] = None):
        t_val = timeout if timeout is not None else self.pool_timeout
        if self.use_pool:
            try:
                pool = self._get_or_create_pool()
                with pool.connection(timeout=t_val) as conn:
                    yield conn
                return
            except Exception as exc:
                clean_err = sanitize_db_credentials(exc)
                raise AuditPersistenceError(f"Database connection pool error ({type(exc).__name__}): {clean_err}") from exc

        # Unpooled direct TCP connection fallback
        try:
            import psycopg
            conn = psycopg.connect(self.db_url, connect_timeout=int(t_val or self.connect_timeout))
        except Exception as exc:
            clean_err = sanitize_db_credentials(exc)
            raise AuditPersistenceError(f"Database connection failed: {clean_err}") from exc

        try:
            yield conn
        finally:
            try:
                conn.close()
            except Exception:
                pass

    def close(self) -> None:
        """Release connection pool sockets and terminate background threads."""
        with self._pool_lock:
            if self._pool is not None:
                try:
                    self._pool.close()
                except Exception:
                    pass
                self._pool = None

    def get_pool_status(self) -> Dict[str, Any]:
        """Inspect operational metrics and health of the audit connection pool."""
        if not self.use_pool or self._pool is None:
            return {"use_pool": self.use_pool, "status": "uninitialized"}
        stats_fn = getattr(self._pool, "get_stats", None)
        stats = stats_fn() if callable(stats_fn) else {}
        return {
            "use_pool": True,
            "min_size": self.pool_min_size,
            "max_size": self.pool_max_size,
            "timeout": self.pool_timeout,
            "stats": stats,
        }

    def init_schema(self) -> None:
        """Create audit_log_entries table, indexes, and immutability trigger idempotently."""
        try:
            ddl = get_audit_ledger_ddl(self.table_name)
            with self._get_connection(timeout=max(5.0, self.pool_timeout)) as conn:
                with conn.cursor() as cur:
                    cur.execute(ddl)
                conn.commit()
        except Exception as exc:
            clean_err = sanitize_db_credentials(exc)
            raise AuditPersistenceError(f"Failed to initialize PostgreSQL audit schema: {clean_err}") from exc

    def append(self, entry: AuditLogEntry) -> None:
        """Persist a pre-built entry within an ACID transaction with advisory lock."""
        try:
            with self._get_connection() as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT pg_advisory_xact_lock(88812345);")

                    insert_sql = f"""
                        INSERT INTO {self.table_name} (
                            audit_id, timestamp, request_id, component,
                            sanitized_text, redaction_count, contains_pii,
                            prev_hash, payload_sha256, metadata
                        ) VALUES (
                            %s, %s, %s, %s,
                            %s, %s, %s,
                            %s, %s, %s
                        );
                    """
                    meta_json = json.dumps(entry.metadata, default=str)
                    cur.execute(
                        insert_sql,
                        (
                            entry.audit_id,
                            entry.timestamp,
                            entry.request_id,
                            entry.component,
                            entry.sanitized_text,
                            entry.redaction_count,
                            entry.contains_pii,
                            entry.prev_hash,
                            entry.payload_sha256,
                            meta_json,
                        ),
                    )
                conn.commit()
        except Exception as exc:
            clean_err = sanitize_db_credentials(exc)
            raise AuditPersistenceError(
                f"Failed to persist audit entry '{entry.audit_id}' to PostgreSQL: {clean_err}"
            ) from exc

    def append_event(
        self,
        request_id: str,
        component: str,
        sanitized_text: str,
        redaction_count: int,
        contains_pii: bool,
        metadata: Dict[str, Any],
    ) -> AuditLogEntry:
        """Atomically query tip, compute hash chain, and insert entry within advisory lock."""
        try:
            with self._get_connection() as conn:
                with conn.cursor() as cur:
                    # Advisory lock serializes transaction across all concurrent connections
                    cur.execute("SELECT pg_advisory_xact_lock(88812345);")

                    # Read latest committed tip
                    cur.execute(f"SELECT payload_sha256 FROM {self.table_name} ORDER BY sequence_number DESC LIMIT 1;")
                    tip_row = cur.fetchone()
                    prev_hash = tip_row[0] if tip_row else GENESIS_HASH

                    # Compute cryptographic hashes
                    hash_input = f"{prev_hash}:{request_id}:{component}:{sanitized_text}"
                    payload_hash = hashlib.sha256(hash_input.encode("utf-8")).hexdigest()
                    audit_id = (
                        f"audit-{hashlib.sha256(f'{prev_hash}:{request_id}:{component}:{sanitized_text}:{secrets.token_hex(4)}'.encode('utf-8')).hexdigest()[:20]}"
                    )
                    now = datetime.now(timezone.utc)

                    entry = AuditLogEntry(
                        audit_id=audit_id,
                        timestamp=now,
                        request_id=request_id,
                        component=component,
                        sanitized_text=sanitized_text,
                        redaction_count=redaction_count,
                        contains_pii=contains_pii,
                        prev_hash=prev_hash,
                        payload_sha256=payload_hash,
                        metadata=metadata,
                    )

                    insert_sql = f"""
                        INSERT INTO {self.table_name} (
                            audit_id, timestamp, request_id, component,
                            sanitized_text, redaction_count, contains_pii,
                            prev_hash, payload_sha256, metadata
                        ) VALUES (
                            %s, %s, %s, %s,
                            %s, %s, %s,
                            %s, %s, %s
                        );
                    """
                    meta_json = json.dumps(metadata, default=str)
                    cur.execute(
                        insert_sql,
                        (
                            entry.audit_id,
                            entry.timestamp,
                            entry.request_id,
                            entry.component,
                            entry.sanitized_text,
                            entry.redaction_count,
                            entry.contains_pii,
                            entry.prev_hash,
                            entry.payload_sha256,
                            meta_json,
                        ),
                    )
                conn.commit()
            return entry
        except Exception as exc:
            clean_err = sanitize_db_credentials(exc)
            raise AuditPersistenceError(f"Failed to append audit event to PostgreSQL: {clean_err}") from exc

    def fetch_all(self) -> List[AuditLogEntry]:
        """Fetch all audit entries ordered by sequence_number ASC."""
        try:
            with self._get_connection() as conn:
                with conn.cursor() as cur:
                    query = f"""
                        SELECT
                            audit_id, timestamp, request_id, component,
                            sanitized_text, redaction_count, contains_pii,
                            prev_hash, payload_sha256, metadata
                        FROM {self.table_name}
                        ORDER BY sequence_number ASC;
                    """
                    cur.execute(query)
                    rows = cur.fetchall()

            entries: List[AuditLogEntry] = []
            for r in rows:
                meta = r[9] if isinstance(r[9], dict) else (json.loads(r[9]) if r[9] else {})
                entries.append(
                    AuditLogEntry(
                        audit_id=r[0],
                        timestamp=r[1],
                        request_id=r[2],
                        component=r[3],
                        sanitized_text=r[4],
                        redaction_count=r[5],
                        contains_pii=r[6],
                        prev_hash=r[7],
                        payload_sha256=r[8],
                        metadata=meta,
                    )
                )
            return entries
        except Exception as exc:
            clean_err = sanitize_db_credentials(exc)
            raise AuditPersistenceError(f"Failed to fetch audit entries from PostgreSQL: {clean_err}") from exc

    def fetch_range(self, offset: int, limit: int) -> List[AuditLogEntry]:
        """Fetch slice of entries by offset and limit ordered by sequence_number ASC."""
        try:
            with self._get_connection() as conn:
                with conn.cursor() as cur:
                    query = f"""
                        SELECT
                            audit_id, timestamp, request_id, component,
                            sanitized_text, redaction_count, contains_pii,
                            prev_hash, payload_sha256, metadata
                        FROM {self.table_name}
                        ORDER BY sequence_number ASC
                        OFFSET %s LIMIT %s;
                    """
                    cur.execute(query, (offset, limit))
                    rows = cur.fetchall()

            entries: List[AuditLogEntry] = []
            for r in rows:
                meta = r[9] if isinstance(r[9], dict) else (json.loads(r[9]) if r[9] else {})
                entries.append(
                    AuditLogEntry(
                        audit_id=r[0],
                        timestamp=r[1],
                        request_id=r[2],
                        component=r[3],
                        sanitized_text=r[4],
                        redaction_count=r[5],
                        contains_pii=r[6],
                        prev_hash=r[7],
                        payload_sha256=r[8],
                        metadata=meta,
                    )
                )
            return entries
        except Exception as exc:
            clean_err = sanitize_db_credentials(exc)
            raise AuditPersistenceError(f"Failed to fetch range from PostgreSQL: {clean_err}") from exc

    def get_tip(self) -> Optional[AuditLogEntry]:
        """Fetch the most recent entry by sequence_number DESC LIMIT 1."""
        try:
            with self._get_connection() as conn:
                with conn.cursor() as cur:
                    query = f"""
                        SELECT
                            audit_id, timestamp, request_id, component,
                            sanitized_text, redaction_count, contains_pii,
                            prev_hash, payload_sha256, metadata
                        FROM {self.table_name}
                        ORDER BY sequence_number DESC
                        LIMIT 1;
                    """
                    cur.execute(query)
                    row = cur.fetchone()
            if not row:
                return None
            meta = row[9] if isinstance(row[9], dict) else (json.loads(row[9]) if row[9] else {})
            return AuditLogEntry(
                audit_id=row[0],
                timestamp=row[1],
                request_id=row[2],
                component=row[3],
                sanitized_text=row[4],
                redaction_count=row[5],
                contains_pii=row[6],
                prev_hash=row[7],
                payload_sha256=row[8],
                metadata=meta,
            )
        except Exception as exc:
            clean_err = sanitize_db_credentials(exc)
            raise AuditPersistenceError(f"Failed to fetch ledger tip from PostgreSQL: {clean_err}") from exc

    def get_count(self) -> int:
        """Return total count of records in audit_log_entries."""
        try:
            with self._get_connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(f"SELECT COUNT(*) FROM {self.table_name};")
                    count = cur.fetchone()[0]
                    return int(count)
        except Exception as exc:
            clean_err = sanitize_db_credentials(exc)
            raise AuditPersistenceError(f"Failed to count audit records from PostgreSQL: {clean_err}") from exc

    def verify_integrity(self) -> Tuple[bool, str]:
        """Verify strict sequence continuity, hash-chain links, and payload hashes."""
        try:
            with self._get_connection() as conn:
                with conn.cursor() as cur:
                    query = f"""
                        SELECT
                            sequence_number, audit_id, request_id, component,
                            sanitized_text, prev_hash, payload_sha256
                        FROM {self.table_name}
                        ORDER BY sequence_number ASC;
                    """
                    cur.execute(query)
                    rows = cur.fetchall()

            if not rows:
                return True, "PostgreSQL audit ledger is empty (0 entries)."

            expected_seq = 1
            expected_prev = GENESIS_HASH

            for idx, r in enumerate(rows):
                seq, a_id, req_id, comp, sanitized, prev_h, payload_h = r

                # 1. Sequence continuity verification (detects missing/deleted middle rows)
                if seq != expected_seq:
                    return False, (
                        f"Sequence gap detected at position {idx}: "
                        f"expected sequence_number {expected_seq}, but found {seq} (audit_id='{a_id}')."
                    )

                # 2. Hash linkage verification
                if prev_h != expected_prev:
                    return False, (
                        f"Hash chain linkage broken at sequence {seq} (audit_id='{a_id}'): "
                        f"expected prev_hash '{expected_prev}', but found '{prev_h}'."
                    )

                # 3. Payload SHA-256 verification
                hash_input = f"{prev_h}:{req_id}:{comp}:{sanitized}"
                recomputed = hashlib.sha256(hash_input.encode("utf-8")).hexdigest()
                if payload_h != recomputed:
                    return False, (
                        f"Payload SHA-256 mismatch at sequence {seq} (audit_id='{a_id}'): "
                        f"stored '{payload_h}' does not match recomputed '{recomputed}'."
                    )

                expected_seq += 1
                expected_prev = payload_h

            return True, f"PostgreSQL audit ledger verified successfully ({len(rows)} entries)."

        except Exception as exc:
            clean_err = sanitize_db_credentials(exc)
            return False, f"Integrity verification query failed: {clean_err}"
