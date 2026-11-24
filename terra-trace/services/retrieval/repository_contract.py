"""PostgreSQL / pgvector Repository Contract & Live Implementation (Section G / Phase 9D).

Formal contract and implementations for EvidenceRecord persistence:
1. In-memory representation for offline testing and fast mock pipelines.
2. Production-grade PostgreSQL + pgvector repository supporting relational storage,
   cryptographic hash-locking, and 1536-dimensional cosine vector similarity search.
3. Phase 9D: Strict overwrite protection preventing accidental or malicious mutation
   of verified evidence records (review_status='verified' or 'published').
"""

from __future__ import annotations

from abc import ABC
from contextlib import contextmanager
import json
import math
import os
from pathlib import Path
import threading
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from packages.schemas.evidence import (
    EvidenceRecord,
    GeoPoint,
    ReviewStatus,
    validate_review_status_transition,
)


class EvidenceRepositoryError(Exception):
    """Base exception for evidence repository errors."""
    pass


class DatabaseConnectionError(EvidenceRepositoryError):
    """Raised when the evidence repository or database becomes unreachable."""
    pass


class EvidenceOverwriteError(EvidenceRepositoryError):
    """Raised when attempting an unauthorized or illegal overwrite of a verified evidence record."""
    pass


class EvidenceConflictError(EvidenceRepositoryError):
    """Raised when saving an evidence record with conflicting hash/payload without authorization."""
    pass


VERIFIED_STATUSES: Set[str] = {"verified", "published"}


POSTGRES_PGVECTOR_DDL = """
CREATE TABLE IF NOT EXISTS evidence_records (
    evidence_id VARCHAR(128) PRIMARY KEY,
    source_id VARCHAR(128) NOT NULL,
    source_url TEXT,
    publisher VARCHAR(256) NOT NULL,
    entity_type VARCHAR(64) NOT NULL,
    entity_id VARCHAR(128),
    tenant_id VARCHAR(64) DEFAULT 'default',
    published_at TIMESTAMPTZ,
    fetched_at TIMESTAMPTZ NOT NULL,
    valid_from TIMESTAMPTZ,
    valid_to TIMESTAMPTZ,
    lot_or_barcode VARCHAR(128),
    geo_point JSONB,
    raw_artifact_hash VARCHAR(64) NOT NULL,
    extracted_fields JSONB DEFAULT '{}'::jsonb,
    confidence_components JSONB DEFAULT '{}'::jsonb,
    review_status VARCHAR(32) NOT NULL,
    vector_embedding vector(1536),
    created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_evidence_entity ON evidence_records(entity_type, entity_id);
CREATE INDEX IF NOT EXISTS idx_evidence_lot_barcode ON evidence_records(lot_or_barcode);
CREATE INDEX IF NOT EXISTS idx_evidence_review_status ON evidence_records(review_status);
CREATE INDEX IF NOT EXISTS idx_evidence_tenant ON evidence_records(tenant_id);

-- Phase 9D: Database-Level Trigger Protecting Verified Records Against SQL Overwrites/Deletes
CREATE OR REPLACE FUNCTION protect_verified_evidence()
RETURNS TRIGGER AS $$
BEGIN
    IF OLD.review_status IN ('verified', 'published') THEN
        IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Verified evidence records (review_status=%) are immutable and cannot be deleted.', OLD.review_status;
        END IF;
        IF TG_OP = 'UPDATE' THEN
            IF NEW.raw_artifact_hash <> OLD.raw_artifact_hash THEN
                RAISE EXCEPTION 'Cannot alter raw_artifact_hash of verified evidence record (id=%).', OLD.evidence_id;
            END IF;
            IF NEW.review_status NOT IN ('verified', 'published') THEN
                RAISE EXCEPTION 'Cannot downgrade review_status of verified evidence record (id=%) from % to %.', OLD.evidence_id, OLD.review_status, NEW.review_status;
            END IF;
            IF NEW.source_id <> OLD.source_id OR NEW.publisher <> OLD.publisher THEN
                RAISE EXCEPTION 'Cannot alter provenance of verified evidence record (id=%).', OLD.evidence_id;
            END IF;
            IF NEW.extracted_fields <> OLD.extracted_fields THEN
                RAISE EXCEPTION 'Cannot alter extracted_fields of verified evidence record (id=%).', OLD.evidence_id;
            END IF;
            IF NEW.lot_or_barcode IS DISTINCT FROM OLD.lot_or_barcode OR NEW.entity_type <> OLD.entity_type OR NEW.entity_id IS DISTINCT FROM OLD.entity_id THEN
                RAISE EXCEPTION 'Cannot alter entity metadata of verified evidence record (id=%).', OLD.evidence_id;
            END IF;
        END IF;
    END IF;
    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    ELSE
        RETURN NEW;
    END IF;
END;
$$ LANGUAGE plpgsql;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_trigger WHERE tgname = 'trg_protect_verified_evidence'
    ) THEN
        CREATE TRIGGER trg_protect_verified_evidence
        BEFORE UPDATE OR DELETE ON evidence_records
        FOR EACH ROW
        EXECUTE FUNCTION protect_verified_evidence();
    END IF;
END $$;
"""


def get_test_database_url() -> Optional[str]:
    """Retrieve test database URL from environment or gitignored local config file.
    
    Safe lookup hierarchy:
    1. Direct os.environ['TERRA_TEST_DB_URL']
    2. Local gitignored .env.local in current dir or terra-trace root
    3. Local gitignored .env in current dir or terra-trace root
    """
    url = os.environ.get("TERRA_TEST_DB_URL")
    if url:
        return url

    candidates = [
        Path.cwd() / ".env.local",
        Path.cwd() / "terra-trace" / ".env.local",
        Path(__file__).parent.parent.parent / ".env.local",
        Path.cwd() / ".env",
        Path.cwd() / "terra-trace" / ".env",
    ]
    for c in candidates:
        if c.exists() and c.is_file():
            try:
                for line in c.read_text(encoding="utf-8", errors="ignore").splitlines():
                    stripped = line.strip()
                    if stripped.startswith("TERRA_TEST_DB_URL=") and not stripped.startswith("#"):
                        val = stripped.split("=", 1)[1].strip().strip("\"'")
                        if val:
                            os.environ["TERRA_TEST_DB_URL"] = val
                            return val
            except Exception:
                pass
    return None


def sanitize_db_url(url: Optional[str]) -> str:
    """Mask password and credentials in database URL for safe, leak-free audit logging."""
    if not url:
        return "<unset>"
    try:
        import urllib.parse
        parsed = urllib.parse.urlparse(url)
        if parsed.password:
            netloc = f"{parsed.username}:***@{parsed.hostname}"
            if parsed.port:
                netloc += f":{parsed.port}"
            return urllib.parse.urlunparse((parsed.scheme, netloc, parsed.path, parsed.params, parsed.query, parsed.fragment))
        return url
    except Exception:
        return "postgresql://***:***@***"


def sanitize_error_message(msg: Any) -> str:
    """Strip any embedded credentials (e.g. user:password@host, API keys, tokens) from error messages."""
    import re
    text = str(msg)
    # 1. Redact URL passwords: user:password@host -> user:***@host
    text = re.sub(r":([^:@\s]+)@", ":***@", text)
    # 2. Redact Google / Gemini API keys (AIza...)
    text = re.sub(r"AIza[0-9A-Za-z-_]{35}", "[REDACTED_API_KEY]", text)
    # 3. Redact key-value secrets: api_key=..., token=..., secret=..., password=...
    text = re.sub(r"(?i)(api[_-]?key|token|secret|password)\s*[:=]\s*([^\s,;]+)", r"\1=[REDACTED]", text)
    # 4. Redact Bearer tokens
    text = re.sub(r"(?i)bearer\s+[A-Za-z0-9\-\._~\+\/]+=*", "Bearer [REDACTED]", text)
    return text


class EvidenceRepositoryContract(ABC):
    """Abstract interface contract for evidence repositories with multi-tenant scoping."""

    def get_by_id(self, evidence_id: str, tenant_id: Optional[str] = None) -> Optional[EvidenceRecord]:
        raise NotImplementedError(f"{self.__class__.__name__} does not implement 'get_by_id'.")

    def get_evidence_by_id(self, evidence_id: str, tenant_id: Optional[str] = None) -> Optional[EvidenceRecord]:
        """Alias for get_by_id."""
        return self.get_by_id(evidence_id, tenant_id=tenant_id)

    def list_all(self, tenant_id: Optional[str] = None, limit: int = 1000) -> List[EvidenceRecord]:
        raise NotImplementedError(f"{self.__class__.__name__} does not implement 'list_all'.")

    def search_evidence(
        self,
        query: str,
        domains: Optional[List[Any]] = None,
        limit: int = 10,
        tenant_id: Optional[str] = None,
    ) -> List[EvidenceRecord]:
        records = self.list_all(tenant_id=tenant_id, limit=limit)
        q_lower = query.lower()
        matched: List[EvidenceRecord] = []
        for r in records:
            text = f"{r.publisher} {r.entity_type} {r.lot_or_barcode or ''} {r.extracted_fields}".lower()
            if any(term in text for term in q_lower.split()):
                matched.append(r)
        return matched[:limit]

    def get_evidence_for_domain(
        self,
        domain: Any,
        substance_id: Optional[str] = None,
        lot_number: Optional[str] = None,
        gtin: Optional[str] = None,
        limit: int = 10,
        tenant_id: Optional[str] = None,
    ) -> List[EvidenceRecord]:
        records = self.list_all(tenant_id=tenant_id, limit=limit)
        target_domain = domain.value if hasattr(domain, "value") else str(domain).lower()
        matched: List[EvidenceRecord] = []
        for r in records:
            r_domain = getattr(r, "domain", None) or r.entity_type or (r.extracted_fields.get("domain") if r.extracted_fields else None)
            if r_domain is not None:
                rd_str = r_domain.value if hasattr(r_domain, "value") else str(r_domain).lower()
                if target_domain in ("product", "recall") and not any(k in rd_str for k in ("product", "recall")):
                    continue
                elif target_domain in ("environment", "environmental") and not any(k in rd_str for k in ("environment", "air", "water")):
                    continue
                elif target_domain in ("health", "clinical") and not any(k in rd_str for k in ("health", "clinical", "patient")):
                    continue
                elif target_domain in ("substance", "chemical") and not any(k in rd_str for k in ("substance", "chemical", "cas")):
                    continue
            ef: Dict[str, Any] = r.extracted_fields or {}
            if lot_number:
                lot_match = (r.lot_or_barcode == lot_number) or (ef.get("lot") == lot_number or ef.get("lot_number") == lot_number or lot_number in str(ef))
                if not lot_match:
                    continue
            if gtin:
                gtin_match = (r.lot_or_barcode == gtin) or (ef.get("barcode") == gtin or ef.get("gtin") == gtin or gtin in str(ef))
                if not gtin_match:
                    continue
            matched.append(r)
        return matched[:limit]


class InMemoryEvidenceRepository(EvidenceRepositoryContract):
    """In-memory evidence repository conforming to PostgreSQL schema contracts and overwrite invariants."""

    def __init__(self, is_connected: bool = True, audit_logger: Optional[Any] = None):
        self._store: Dict[str, EvidenceRecord] = {}
        self._embeddings: Dict[str, List[float]] = {}
        self.is_connected = is_connected
        self.audit_logger = audit_logger
        self._lock = threading.RLock()

    def set_connected(self, state: bool) -> None:
        """Toggle simulated network/database connectivity."""
        self.is_connected = state

    def _is_accessible(self, record: EvidenceRecord, tenant_id: Optional[str] = None) -> bool:
        """Enforce strict tenant scoping: tenant-private records are only visible to their owning tenant."""
        rec_tenant = getattr(record, "tenant_id", None)
        if tenant_id is not None:
            clean_tenant = tenant_id.strip() if isinstance(tenant_id, str) else str(tenant_id)
            if not clean_tenant or "\x00" in clean_tenant:
                return False
            if clean_tenant in ("default", "public"):
                return rec_tenant in (None, "", "public", "default")
            return rec_tenant in (clean_tenant, "public")
        return rec_tenant in (None, "", "public", "default")

    def list_all(self, tenant_id: Optional[str] = None, limit: int = 1000) -> List[EvidenceRecord]:
        """Return all persisted evidence records scoped to authorized tenant."""
        with self._lock:
            return [r for r in self._store.values() if self._is_accessible(r, tenant_id)][:limit]

    def save(
        self,
        record: EvidenceRecord,
        embedding: Optional[List[float]] = None,
        allow_overwrite: bool = False,
    ) -> None:
        """Persist or safely update an evidence record conforming to Phase 9D invariants."""
        if not self.is_connected:
            raise DatabaseConnectionError("Cannot write to database: connection is offline.")

        with self._lock:
            existing = self._store.get(record.evidence_id)

            if existing is not None:
                existing_status_str = (
                    existing.review_status.value.lower()
                    if hasattr(existing.review_status, "value")
                    else str(existing.review_status).lower()
                )
                incoming_status_str = (
                    record.review_status.value.lower()
                    if hasattr(record.review_status, "value")
                    else str(record.review_status).lower()
                )

                # Check if existing record is verified/published
                if existing_status_str in VERIFIED_STATUSES:
                    # Invariant 1: Idempotent re-ingestion of verified record:
                    # If artifact hash, provenance, and payload match, preserve verified record
                    is_identical = (
                        record.raw_artifact_hash == existing.raw_artifact_hash
                        and record.source_id == existing.source_id
                        and record.publisher == existing.publisher
                        and record.entity_type == existing.entity_type
                        and record.entity_id == existing.entity_id
                        and record.lot_or_barcode == existing.lot_or_barcode
                        and record.extracted_fields == existing.extracted_fields
                    )
                    if is_identical:
                        return

                    # Invariant 2: Cannot change raw_artifact_hash
                    if record.raw_artifact_hash != existing.raw_artifact_hash:
                        self._log_audit("OVERWRITE_HASH_MUTATION_BLOCKED", record, existing)
                        raise EvidenceOverwriteError(
                            f"Cannot overwrite verified evidence record '{record.evidence_id}': "
                            f"verified artifact hash '{existing.raw_artifact_hash}' differs from incoming '{record.raw_artifact_hash}'."
                        )

                    # Invariant 3: Cannot alter provenance
                    if record.source_id != existing.source_id or record.publisher != existing.publisher:
                        self._log_audit("OVERWRITE_PROVENANCE_MUTATION_BLOCKED", record, existing)
                        raise EvidenceOverwriteError(
                            f"Cannot alter provenance of verified evidence record '{record.evidence_id}' "
                            f"(existing: source='{existing.source_id}', pub='{existing.publisher}'; "
                            f"incoming: source='{record.source_id}', pub='{record.publisher}')."
                        )

                    # Invariant 4: Cannot downgrade review status
                    if incoming_status_str not in VERIFIED_STATUSES:
                        self._log_audit("OVERWRITE_STATUS_DOWNGRADE_BLOCKED", record, existing)
                        raise EvidenceOverwriteError(
                            f"Cannot downgrade review_status of verified evidence record '{record.evidence_id}' "
                            f"from '{existing.review_status}' to '{record.review_status}'."
                        )

                    # Invariant 5: Cannot alter extracted fields
                    if record.extracted_fields != existing.extracted_fields:
                        self._log_audit("OVERWRITE_PAYLOAD_MUTATION_BLOCKED", record, existing)
                        raise EvidenceOverwriteError(
                            f"Cannot overwrite extracted payload of verified evidence record '{record.evidence_id}'."
                        )

                    # Invariant 6: Cannot alter entity metadata or lot/barcode
                    if (
                        record.lot_or_barcode != existing.lot_or_barcode
                        or record.entity_type != existing.entity_type
                        or record.entity_id != existing.entity_id
                    ):
                        self._log_audit("OVERWRITE_METADATA_MUTATION_BLOCKED", record, existing)
                        raise EvidenceOverwriteError(
                            f"Cannot alter metadata (lot_or_barcode, entity_type, entity_id) of verified evidence record '{record.evidence_id}'."
                        )

                    self._log_audit("OVERWRITE_VERIFIED_MUTATION_BLOCKED", record, existing)
                    raise EvidenceOverwriteError(
                        f"Verified evidence record '{record.evidence_id}' is immutable and cannot be mutated."
                    )

                else:
                    # Unverified existing record (raw, normalized, reviewed, rejected)
                    if record.raw_artifact_hash != existing.raw_artifact_hash:
                        if not allow_overwrite:
                            self._log_audit("UNVERIFIED_CONFLICT_DETECTED", record, existing)
                            raise EvidenceConflictError(
                                f"Evidence ID '{record.evidence_id}' already exists with different payload hash "
                                f"(existing: '{existing.raw_artifact_hash}', incoming: '{record.raw_artifact_hash}'). "
                                f"Set allow_overwrite=True to update unverified records."
                            )

            # Store new or authorized unverified update
            self._store[record.evidence_id] = record
            if embedding is not None:
                self._embeddings[record.evidence_id] = embedding

    def update_review_status(
        self,
        evidence_id: str,
        new_status: ReviewStatus | str,
        reviewer_note: Optional[str] = None,
    ) -> EvidenceRecord:
        """Advance review status obeying allowed lifecycle transitions."""
        if not self.is_connected:
            raise DatabaseConnectionError("Cannot write to database: connection is offline.")

        with self._lock:
            existing = self._store.get(evidence_id)
            if existing is None:
                raise EvidenceRepositoryError(f"Evidence record '{evidence_id}' does not exist.")

            target = ReviewStatus(new_status) if not isinstance(new_status, ReviewStatus) else new_status
            curr = existing.review_status if hasattr(existing.review_status, "value") else ReviewStatus(existing.review_status)

            validate_review_status_transition(curr, target)
            updated = existing.model_copy(update={"review_status": target})
            self._store[evidence_id] = updated
            return updated

    def get_by_id(self, evidence_id: str, tenant_id: Optional[str] = None) -> Optional[EvidenceRecord]:
        """Fetch a single record by ID scoped to tenant."""
        if not self.is_connected:
            raise DatabaseConnectionError("Cannot read from database: connection is offline.")
        with self._lock:
            rec = self._store.get(evidence_id)
            if rec and self._is_accessible(rec, tenant_id):
                return rec
            return None

    def get_records_by_ids(self, evidence_ids: List[str], tenant_id: Optional[str] = None) -> List[EvidenceRecord]:
        """Fetch multiple records by ID (satisfies publisher EvidenceRepository protocol)."""
        if not self.is_connected:
            raise DatabaseConnectionError("Cannot read from database: connection is offline.")
        with self._lock:
            results: List[EvidenceRecord] = []
            for eid in evidence_ids:
                rec = self._store.get(eid)
                if rec and self._is_accessible(rec, tenant_id):
                    results.append(rec)
            return results

    def find_by_lot_or_barcode(self, lot_or_barcode: str, tenant_id: Optional[str] = None) -> List[EvidenceRecord]:
        """Find records matching given lot or barcode scoped to tenant."""
        if not self.is_connected:
            raise DatabaseConnectionError("Cannot read from database: connection is offline.")
        with self._lock:
            return [
                r for r in self._store.values()
                if r.lot_or_barcode == lot_or_barcode and self._is_accessible(r, tenant_id)
            ]

    def find_by_entity_id(self, entity_id: str, tenant_id: Optional[str] = None) -> List[EvidenceRecord]:
        """Find records matching given entity ID scoped to tenant."""
        if not self.is_connected:
            raise DatabaseConnectionError("Cannot read from database: connection is offline.")
        with self._lock:
            return [
                r for r in self._store.values()
                if r.entity_id == entity_id and self._is_accessible(r, tenant_id)
            ]

    def delete(self, evidence_id: str, tenant_id: Optional[str] = None) -> bool:
        """Delete an EvidenceRecord by ID if unverified and belonging to authorized tenant."""
        if not self.is_connected:
            raise DatabaseConnectionError("Cannot write to database: connection is offline.")
        with self._lock:
            existing = self._store.get(evidence_id)
            if existing is None:
                return False
            rec_tenant = getattr(existing, "tenant_id", None)
            if tenant_id and rec_tenant and rec_tenant not in (tenant_id, "default", "public"):
                raise EvidenceRepositoryError(
                    f"Cross-tenant deletion prohibited: cannot delete record '{evidence_id}' "
                    f"belonging to tenant '{rec_tenant}' from tenant context '{tenant_id}'."
                )
            status_str = (
                existing.review_status.value.lower()
                if hasattr(existing.review_status, "value")
                else str(existing.review_status).lower()
            )
            if status_str in VERIFIED_STATUSES:
                raise EvidenceOverwriteError(f"Cannot delete verified evidence record '{evidence_id}'.")
            del self._store[evidence_id]
            if evidence_id in self._embeddings:
                del self._embeddings[evidence_id]
            return True

    def search_by_vector(
        self,
        query_embedding: List[float],
        top_k: int = 5,
        tenant_id: Optional[str] = None,
    ) -> List[Tuple[EvidenceRecord, float]]:
        """Perform exact cosine nearest-neighbor search over in-memory vector embeddings."""
        if not self.is_connected:
            raise DatabaseConnectionError("Cannot read from database: connection is offline.")

        if not query_embedding:
            return []

        query_dim = len(query_embedding)
        for idx, val in enumerate(query_embedding):
            if math.isnan(val) or math.isinf(val):
                raise ValueError(f"Query vector contains invalid float ({val}) at index {idx}.")

        query_norm = math.sqrt(sum(x * x for x in query_embedding))
        if query_norm == 0.0:
            return []

        with self._lock:
            candidates: List[Tuple[EvidenceRecord, float]] = []
            for eid, emb in self._embeddings.items():
                if len(emb) != query_dim:
                    continue
                rec = self._store.get(eid)
                if rec is None or not self._is_accessible(rec, tenant_id):
                    continue

                emb_norm = math.sqrt(sum(x * x for x in emb))
                if emb_norm == 0.0:
                    continue

                dot = sum(a * b for a, b in zip(query_embedding, emb))
                cosine_sim = dot / (query_norm * emb_norm)
                cosine_sim = max(-1.0, min(1.0, cosine_sim))
                cosine_dist = 1.0 - cosine_sim

                candidates.append((rec, round(cosine_dist, 6)))

            candidates.sort(key=lambda item: item[1])
            return candidates[:top_k]

    def vector_search(
        self,
        query_embedding: List[float],
        limit: int = 5,
        tenant_id: Optional[str] = None,
    ) -> List[EvidenceRecord]:
        """Convenience alias for vector similarity retrieval returning list of EvidenceRecord."""
        results = self.search_by_vector(query_embedding, top_k=limit, tenant_id=tenant_id)
        return [r for r, _ in results]

    def close(self) -> None:
        """Gracefully close in-memory repository (no-op for API parity with PostgreSQL)."""
        pass

    def _log_audit(self, event_type: str, incoming: EvidenceRecord, existing: EvidenceRecord) -> None:
        if self.audit_logger is not None:
            try:
                self.audit_logger.log_event(
                    event_type=event_type,
                    payload={
                        "evidence_id": incoming.evidence_id,
                        "source_id": incoming.source_id,
                        "publisher": incoming.publisher,
                        "incoming_hash": incoming.raw_artifact_hash,
                        "incoming_status": str(incoming.review_status),
                        "existing_status": str(existing.review_status),
                        "existing_hash": existing.raw_artifact_hash,
                    },
                    request_id=f"audit-{incoming.evidence_id[:16]}",
                    component="evidence_repository",
                )
            except Exception:
                pass

    def to_sql_row(self, record: EvidenceRecord) -> Dict[str, Any]:
        """Convert EvidenceRecord to PostgreSQL row dictionary mapping exactly to DDL columns."""
        return {
            "evidence_id": record.evidence_id,
            "source_id": record.source_id,
            "source_url": record.source_url,
            "publisher": record.publisher,
            "entity_type": record.entity_type,
            "entity_id": record.entity_id,
            "published_at": record.published_at,
            "fetched_at": record.fetched_at,
            "valid_from": record.valid_from,
            "valid_to": record.valid_to,
            "lot_or_barcode": record.lot_or_barcode,
            "geo_point": record.geo.model_dump() if record.geo else None,
            "raw_artifact_hash": record.raw_artifact_hash,
            "extracted_fields": record.extracted_fields,
            "confidence_components": record.confidence_components,
            "review_status": record.review_status.value if hasattr(record.review_status, "value") else str(record.review_status),
            "tenant_id": record.tenant_id or "default",
        }


class PostgresConnectionPoolManager:
    """Thread-safe connection pool manager for PostgreSQL & pgvector (Phase 17.2.4).
    
    Guarantees:
    1. Reusable connection pool across repository instances sharing identical DB URLs.
    2. Lazy initialization: Zero connection creation or sockets allocated on module import.
    3. Configurable min_size, max_size, and acquisition timeout.
    4. Automatically registers pgvector vector types on all pooled connections.
    5. Clean, leak-free connection checkout and return.
    6. Safe graceful shutdown via close_pool() and close_all().
    """
    _pools: Dict[str, Any] = {}
    _lock = threading.Lock()

    @classmethod
    def get_pool(
        cls,
        db_url: str,
        min_size: int = 2,
        max_size: int = 10,
        timeout: float = 5.0,
    ) -> Any:
        """Acquire or lazily initialize a shared ConnectionPool for db_url."""
        try:
            from psycopg_pool import ConnectionPool
            from pgvector.psycopg import register_vector
        except ImportError:
            return None

        key = db_url.strip()
        with cls._lock:
            pool = cls._pools.get(key)
            if pool is None or getattr(pool, "_closed", False):
                pool = ConnectionPool(
                    conninfo=key,
                    min_size=min_size,
                    max_size=max_size,
                    timeout=timeout,
                    configure=register_vector,
                    open=True,
                )
                cls._pools[key] = pool
            return pool

    @classmethod
    def close_pool(cls, db_url: str) -> None:
        """Close pool for the given db_url and release all open sockets."""
        key = db_url.strip()
        with cls._lock:
            pool = cls._pools.pop(key, None)
            if pool is not None:
                try:
                    pool.close()
                except Exception:
                    pass

    @classmethod
    def close_all(cls) -> None:
        """Close all managed pools and terminate all open background connection threads."""
        with cls._lock:
            for pool in cls._pools.values():
                try:
                    pool.close()
                except Exception:
                    pass
            cls._pools.clear()


class PostgresEvidenceRepository(EvidenceRepositoryContract):
    """Production-grade PostgreSQL & pgvector evidence repository with overwrite protection."""

    def __init__(
        self,
        db_url: Optional[str] = None,
        default_connect_timeout: int = 5,
        audit_logger: Optional[Any] = None,
        use_pool: bool = True,
        pool_min_size: int = 2,
        pool_max_size: int = 10,
        pool_timeout: float = 5.0,
    ):
        self.db_url = db_url or get_test_database_url()
        self.default_connect_timeout = default_connect_timeout
        self.audit_logger = audit_logger
        self.use_pool = use_pool
        self.pool_min_size = pool_min_size
        self.pool_max_size = pool_max_size
        self.pool_timeout = pool_timeout
        if not self.db_url:
            raise DatabaseConnectionError("No database URL provided or found in environment (TERRA_TEST_DB_URL).")

    @contextmanager
    def _get_connection(self, connect_timeout: Optional[int] = None):
        """Acquire a connection from the pool or via direct TCP connection with clean lifecycle."""
        import sys
        if not self.db_url:
            raise DatabaseConnectionError("No database URL provided or found in environment.")
        db_url: str = self.db_url
        if self.use_pool:
            timeout_val = float(connect_timeout if connect_timeout is not None else self.pool_timeout)
            try:
                pool = PostgresConnectionPoolManager.get_pool(
                    db_url,
                    min_size=self.pool_min_size,
                    max_size=self.pool_max_size,
                    timeout=timeout_val,
                )
            except Exception as exc:
                clean_err = sanitize_error_message(exc)
                raise DatabaseConnectionError(f"Database connection pool initialization error: {clean_err}")

            if pool is not None:
                try:
                    conn_ctx = pool.connection(timeout=timeout_val)
                    conn = conn_ctx.__enter__()
                except Exception as exc:
                    clean_err = sanitize_error_message(exc)
                    raise DatabaseConnectionError(f"Database connection error: {type(exc).__name__}: {clean_err}")

                try:
                    yield conn
                finally:
                    conn_ctx.__exit__(*sys.exc_info())
                return

        # Fallback to direct TCP connection if pool is explicitly disabled or psycopg_pool unavailable
        try:
            import psycopg
            from pgvector.psycopg import register_vector
            timeout = connect_timeout if connect_timeout is not None else self.default_connect_timeout
            conn = psycopg.connect(db_url, connect_timeout=timeout)
            register_vector(conn)
        except Exception as exc:
            clean_err = sanitize_error_message(exc)
            raise DatabaseConnectionError(f"Failed to connect to PostgreSQL database: {type(exc).__name__}: {clean_err}")

        try:
            yield conn
        finally:
            conn.close()

    def close(self) -> None:
        """Gracefully close the active connection pool associated with this repository."""
        if self.use_pool and self.db_url:
            PostgresConnectionPoolManager.close_pool(self.db_url)

    def get_pool_status(self) -> Dict[str, Any]:
        """Inspect the current operational metrics and health of the underlying connection pool."""
        if not self.use_pool or not self.db_url:
            return {"use_pool": False}
        pool = PostgresConnectionPoolManager.get_pool(
            self.db_url,
            min_size=self.pool_min_size,
            max_size=self.pool_max_size,
            timeout=self.pool_timeout,
        )
        if pool is None:
            return {"use_pool": False, "status": "unavailable"}
        stats_fn = getattr(pool, "get_stats", None)
        stats: Dict[str, Any] = stats_fn() if callable(stats_fn) else {}
        return {
            "use_pool": True,
            "min_size": self.pool_min_size,
            "max_size": self.pool_max_size,
            "timeout": self.pool_timeout,
            "stats": stats,
        }

    def init_schema(self) -> None:
        """Initialize pgvector extension, create evidence_records table, and attach immutability trigger."""
        try:
            with self._get_connection() as conn:
                with conn.cursor() as cur:
                    cur.execute("CREATE EXTENSION IF NOT EXISTS vector;")
                    cur.execute(POSTGRES_PGVECTOR_DDL)
                    cur.execute("ALTER TABLE evidence_records ADD COLUMN IF NOT EXISTS tenant_id VARCHAR(64) DEFAULT 'default';")
                    cur.execute("CREATE INDEX IF NOT EXISTS idx_evidence_tenant ON evidence_records(tenant_id);")
                conn.commit()
        except Exception as exc:
            clean_err = sanitize_error_message(exc)
            raise DatabaseConnectionError(f"Database schema initialization failed: {clean_err}")

    def ping(self) -> Tuple[bool, str, str]:
        """Verify database connectivity, PostgreSQL version, and vector extension version."""
        try:
            with self._get_connection() as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT version();")
                    row = cur.fetchone()
                    pg_ver = str(row[0]) if row else "unknown"
                    cur.execute("SELECT extversion FROM pg_extension WHERE extname = 'vector';")
                    row2 = cur.fetchone()
                    vec_ver = str(row2[0]) if row2 else "not_installed"
                    return True, pg_ver, vec_ver
        except Exception as exc:
            clean_err = sanitize_error_message(exc)
            raise DatabaseConnectionError(f"Database ping failed: {clean_err}")

    def save(
        self,
        record: EvidenceRecord,
        embedding: Optional[List[float]] = None,
        allow_overwrite: bool = False,
    ) -> None:
        """Persist or safely update an EvidenceRecord and its 1536-dim vector embedding.
        
        Guarantees:
        1. Verified records (review_status='verified' or 'published') are strictly immutable
           against payload mutation, hash mutation, provenance changes, or status downgrades.
        2. Idempotent re-ingestion of identical verified records succeeds safely without destroying verified state.
        3. Conflicting updates with different hashes on unverified records require allow_overwrite=True.
        4. Row-level advisory locking prevents multi-worker race conditions on the same evidence_id.
        """
        try:
            with self._get_connection() as conn:
                with conn.cursor() as cur:
                    # Step 1: Acquire row-level transaction advisory lock on this specific evidence_id.
                    cur.execute("SELECT pg_advisory_xact_lock(hashtext('evidence:' || %s));", (record.evidence_id,))

                    # Step 2: Query existing record with FOR UPDATE
                    cur.execute(
                        """
                        SELECT evidence_id, source_id, publisher, raw_artifact_hash, 
                               extracted_fields, review_status, lot_or_barcode, entity_type, entity_id
                        FROM evidence_records
                        WHERE evidence_id = %s
                        FOR UPDATE;
                        """,
                        (record.evidence_id,),
                    )
                    existing_row = cur.fetchone()

                    if existing_row is not None:
                        _e_id, e_source, e_pub, e_hash, e_fields, e_status, e_lot, e_ent_type, e_ent_id = existing_row
                        existing_status_str = e_status.lower() if isinstance(e_status, str) else str(e_status).lower()
                        incoming_status_str = (
                            record.review_status.value.lower()
                            if hasattr(record.review_status, "value")
                            else str(record.review_status).lower()
                        )
                        is_verified = existing_status_str in VERIFIED_STATUSES

                        if is_verified:
                            # Invariant 1: Idempotent re-ingestion of verified record:
                            # If artifact hash, provenance, metadata, and payload match, preserve verified record
                            existing_extracted: Dict[str, Any] = e_fields if isinstance(e_fields, dict) else (json.loads(str(e_fields)) if e_fields else {})
                            is_identical = (
                                record.raw_artifact_hash == e_hash
                                and record.source_id == e_source
                                and record.publisher == e_pub
                                and record.entity_type == e_ent_type
                                and record.entity_id == e_ent_id
                                and record.lot_or_barcode == e_lot
                                and record.extracted_fields == existing_extracted
                            )
                            if is_identical:
                                conn.commit()
                                return

                            # Invariant 2: Cannot change raw_artifact_hash
                            if record.raw_artifact_hash != e_hash:
                                self._log_audit_pg("OVERWRITE_HASH_MUTATION_BLOCKED", record, existing_row)
                                raise EvidenceOverwriteError(
                                    f"Cannot overwrite verified evidence record '{record.evidence_id}': "
                                    f"verified artifact hash '{e_hash}' differs from incoming '{record.raw_artifact_hash}'."
                                )

                            # Invariant 3: Cannot alter provenance
                            if record.source_id != e_source or record.publisher != e_pub:
                                self._log_audit_pg("OVERWRITE_PROVENANCE_MUTATION_BLOCKED", record, existing_row)
                                raise EvidenceOverwriteError(
                                    f"Cannot alter provenance of verified evidence record '{record.evidence_id}' "
                                    f"(existing: source='{e_source}', pub='{e_pub}'; incoming: source='{record.source_id}', pub='{record.publisher}')."
                                )

                            # Invariant 4: Cannot downgrade review status
                            if incoming_status_str not in VERIFIED_STATUSES:
                                self._log_audit_pg("OVERWRITE_STATUS_DOWNGRADE_BLOCKED", record, existing_row)
                                raise EvidenceOverwriteError(
                                    f"Cannot downgrade review_status of verified evidence record '{record.evidence_id}' "
                                    f"from '{e_status}' to '{record.review_status}'."
                                )

                            # Invariant 5: Cannot alter extracted fields
                            if record.extracted_fields != existing_extracted:
                                self._log_audit_pg("OVERWRITE_PAYLOAD_MUTATION_BLOCKED", record, existing_row)
                                raise EvidenceOverwriteError(
                                    f"Cannot overwrite extracted payload of verified evidence record '{record.evidence_id}'."
                                )

                            # Invariant 6: Cannot alter entity metadata or lot/barcode
                            if (
                                record.lot_or_barcode != e_lot
                                or record.entity_type != e_ent_type
                                or record.entity_id != e_ent_id
                            ):
                                self._log_audit_pg("OVERWRITE_METADATA_MUTATION_BLOCKED", record, existing_row)
                                raise EvidenceOverwriteError(
                                    f"Cannot alter metadata (lot_or_barcode, entity_type, entity_id) of verified evidence record '{record.evidence_id}'."
                                )

                            self._log_audit_pg("OVERWRITE_VERIFIED_MUTATION_BLOCKED", record, existing_row)
                            raise EvidenceOverwriteError(
                                f"Verified evidence record '{record.evidence_id}' is immutable and cannot be mutated."
                            )

                        else:
                            # Unverified existing record (raw, normalized, reviewed, rejected)
                            if record.raw_artifact_hash != e_hash:
                                if not allow_overwrite:
                                    self._log_audit_pg("UNVERIFIED_CONFLICT_DETECTED", record, existing_row)
                                    raise EvidenceConflictError(
                                        f"Evidence ID '{record.evidence_id}' already exists with different payload hash "
                                        f"(existing: '{e_hash}', incoming: '{record.raw_artifact_hash}'). Set allow_overwrite=True to update."
                                    )

                            # Perform UPDATE on unverified record
                            update_sql = """
                                UPDATE evidence_records SET
                                    source_id = %s,
                                    source_url = %s,
                                    publisher = %s,
                                    entity_type = %s,
                                    entity_id = %s,
                                    tenant_id = %s,
                                    published_at = %s,
                                    fetched_at = %s,
                                    valid_from = %s,
                                    valid_to = %s,
                                    lot_or_barcode = %s,
                                    geo_point = %s,
                                    raw_artifact_hash = %s,
                                    extracted_fields = %s,
                                    confidence_components = %s,
                                    review_status = %s,
                                    vector_embedding = %s
                                WHERE evidence_id = %s;
                            """
                            geo_json = json.dumps(record.geo.model_dump()) if record.geo else None
                            ext_json = json.dumps(record.extracted_fields)
                            conf_json = json.dumps(record.confidence_components)
                            rev_status = (
                                record.review_status.value
                                if hasattr(record.review_status, "value")
                                else str(record.review_status)
                            )
                            cur.execute(
                                update_sql,
                                (
                                    record.source_id,
                                    record.source_url,
                                    record.publisher,
                                    record.entity_type,
                                    record.entity_id,
                                    record.tenant_id or "default",
                                    record.published_at,
                                    record.fetched_at,
                                    record.valid_from,
                                    record.valid_to,
                                    record.lot_or_barcode,
                                    geo_json,
                                    record.raw_artifact_hash,
                                    ext_json,
                                    conf_json,
                                    rev_status,
                                    embedding,
                                    record.evidence_id,
                                ),
                            )
                            conn.commit()
                            return

                    # Step 3: Record does not exist -> INSERT
                    insert_sql = """
                        INSERT INTO evidence_records (
                            evidence_id, source_id, source_url, publisher, entity_type, entity_id,
                            tenant_id, published_at, fetched_at, valid_from, valid_to, lot_or_barcode,
                            geo_point, raw_artifact_hash, extracted_fields, confidence_components,
                            review_status, vector_embedding
                        ) VALUES (
                            %s, %s, %s, %s, %s, %s,
                            %s, %s, %s, %s, %s, %s,
                            %s, %s, %s, %s,
                            %s, %s
                        );
                    """
                    geo_json = json.dumps(record.geo.model_dump()) if record.geo else None
                    ext_json = json.dumps(record.extracted_fields)
                    conf_json = json.dumps(record.confidence_components)
                    rev_status = (
                        record.review_status.value
                        if hasattr(record.review_status, "value")
                        else str(record.review_status)
                    )
                    cur.execute(
                        insert_sql,
                        (
                            record.evidence_id,
                            record.source_id,
                            record.source_url,
                            record.publisher,
                            record.entity_type,
                            record.entity_id,
                            record.tenant_id or "default",
                            record.published_at,
                            record.fetched_at,
                            record.valid_from,
                            record.valid_to,
                            record.lot_or_barcode,
                            geo_json,
                            record.raw_artifact_hash,
                            ext_json,
                            conf_json,
                            rev_status,
                            embedding,
                        ),
                    )
                conn.commit()
        except (EvidenceOverwriteError, EvidenceConflictError):
            raise
        except Exception as exc:
            clean_err = sanitize_error_message(exc)
            raise DatabaseConnectionError(f"Failed to save record to database: {clean_err}") from exc

    def update_review_status(
        self,
        evidence_id: str,
        new_status: ReviewStatus | str,
        reviewer_note: Optional[str] = None,
    ) -> EvidenceRecord:
        """Advance review status obeying allowed lifecycle transitions."""
        target = new_status if isinstance(new_status, ReviewStatus) else ReviewStatus(new_status)
        try:
            with self._get_connection() as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT pg_advisory_xact_lock(hashtext('evidence:' || %s));", (evidence_id,))
                    cur.execute("SELECT review_status FROM evidence_records WHERE evidence_id = %s FOR UPDATE;", (evidence_id,))
                    row = cur.fetchone()
                    if not row:
                        raise EvidenceRepositoryError(f"Evidence record '{evidence_id}' does not exist.")

                    curr = ReviewStatus(row[0]) if row[0] in ReviewStatus._value2member_map_ else ReviewStatus.RAW
                    validate_review_status_transition(curr, target)

                    cur.execute(
                        "UPDATE evidence_records SET review_status = %s WHERE evidence_id = %s;",
                        (target.value, evidence_id),
                    )
                conn.commit()
            rec = self.get_by_id(evidence_id)
            if rec is None:
                raise EvidenceRepositoryError(f"Evidence record '{evidence_id}' could not be re-fetched after update.")
            return rec
        except (EvidenceOverwriteError, EvidenceRepositoryError, ValueError):
            raise
        except Exception as exc:
            clean_err = sanitize_error_message(exc)
            raise DatabaseConnectionError(f"Failed to update review status for '{evidence_id}': {clean_err}") from exc

    def _log_audit_pg(self, event_type: str, incoming: EvidenceRecord, existing_row: Sequence[Any]) -> None:
        if self.audit_logger is not None:
            try:
                self.audit_logger.log_event(
                    event_type=event_type,
                    payload={
                        "evidence_id": incoming.evidence_id,
                        "source_id": incoming.source_id,
                        "publisher": incoming.publisher,
                        "incoming_hash": incoming.raw_artifact_hash,
                        "incoming_status": str(incoming.review_status),
                        "existing_status": str(existing_row[5]),
                        "existing_hash": str(existing_row[3]),
                    },
                    request_id=f"audit-{incoming.evidence_id[:16]}",
                    component="evidence_repository",
                )
            except Exception:
                pass

    def _row_to_record(self, row: Sequence[Any]) -> EvidenceRecord:
        if len(row) < 16:
            raise EvidenceRepositoryError(
                f"Database row returned fewer columns than expected ({len(row)} < 16)."
            )

        geo_data = row[11]
        geo_dict = geo_data if isinstance(geo_data, dict) else (json.loads(geo_data) if geo_data else None)
        geo = GeoPoint.model_validate(geo_dict) if geo_dict else None

        extracted: Dict[str, Any] = (
            row[13] if isinstance(row[13], dict) else (json.loads(row[13]) if row[13] else {})
        )
        conf: Dict[str, Any] = (
            row[14] if isinstance(row[14], dict) else (json.loads(row[14]) if row[14] else {})
        )
        tenant_id: str = str(row[18]) if len(row) > 18 and row[18] is not None else "default"

        return EvidenceRecord(
            evidence_id=str(row[0]),
            source_id=str(row[1]),
            source_url=row[2],
            publisher=str(row[3]),
            entity_type=str(row[4]),
            entity_id=str(row[5]) if row[5] is not None else None,
            tenant_id=tenant_id,
            published_at=row[6],
            fetched_at=row[7],
            valid_from=row[8],
            valid_to=row[9],
            lot_or_barcode=row[10],
            geo=geo,
            raw_artifact_hash=str(row[12]),
            extracted_fields=extracted,
            confidence_components=conf,
            review_status=ReviewStatus(row[15]) if row[15] in ReviewStatus._value2member_map_ else ReviewStatus.RAW,
        )

    def get_by_id(self, evidence_id: str, tenant_id: Optional[str] = None) -> Optional[EvidenceRecord]:
        """Retrieve an EvidenceRecord by its primary identifier scoped to tenant."""
        try:
            with self._get_connection() as conn:
                with conn.cursor() as cur:
                    query = (
                        "SELECT evidence_id, source_id, source_url, publisher, entity_type, "
                        "entity_id, published_at, fetched_at, valid_from, valid_to, lot_or_barcode, "
                        "geo_point, raw_artifact_hash, extracted_fields, confidence_components, "
                        "review_status, vector_embedding, created_at, tenant_id "
                        "FROM evidence_records WHERE evidence_id = %s"
                    )
                    params: List[Any] = [evidence_id]
                    if tenant_id is not None:
                        clean_tenant = tenant_id.strip() if isinstance(tenant_id, str) else str(tenant_id)
                        if not clean_tenant or "\x00" in clean_tenant:
                            return None
                        query += " AND (tenant_id = %s OR tenant_id = 'public' OR tenant_id IS NULL);"
                        params.append(clean_tenant)
                    else:
                        query += " AND (tenant_id = 'public' OR tenant_id = 'default' OR tenant_id IS NULL);"
                    cur.execute(query, tuple(params))
                    row = cur.fetchone()
                    if not row:
                        return None
                    return self._row_to_record(row)
        except Exception as exc:
            clean_err = sanitize_error_message(exc)
            raise DatabaseConnectionError(f"Failed to query database for ID {evidence_id}: {clean_err}") from exc

    def get_records_by_ids(self, evidence_ids: List[str], tenant_id: Optional[str] = None) -> List[EvidenceRecord]:
        """Batch retrieve multiple records scoped to tenant."""
        if not evidence_ids:
            return []
        try:
            with self._get_connection() as conn:
                with conn.cursor() as cur:
                    query = (
                        "SELECT evidence_id, source_id, source_url, publisher, entity_type, "
                        "entity_id, published_at, fetched_at, valid_from, valid_to, lot_or_barcode, "
                        "geo_point, raw_artifact_hash, extracted_fields, confidence_components, "
                        "review_status, vector_embedding, created_at, tenant_id "
                        "FROM evidence_records WHERE evidence_id = ANY(%s)"
                    )
                    params: List[Any] = [evidence_ids]
                    if tenant_id is not None:
                        clean_tenant = tenant_id.strip() if isinstance(tenant_id, str) else str(tenant_id)
                        if not clean_tenant or "\x00" in clean_tenant:
                            return []
                        query += " AND (tenant_id = %s OR tenant_id = 'public' OR tenant_id IS NULL);"
                        params.append(clean_tenant)
                    else:
                        query += " AND (tenant_id = 'public' OR tenant_id = 'default' OR tenant_id IS NULL);"
                    cur.execute(query, tuple(params))
                    rows = cur.fetchall()
                    return [self._row_to_record(r) for r in rows]
        except Exception as exc:
            clean_err = sanitize_error_message(exc)
            raise DatabaseConnectionError(f"Failed to batch query database for IDs {evidence_ids}: {clean_err}") from exc

    def list_all(self, tenant_id: Optional[str] = None, limit: int = 1000) -> List[EvidenceRecord]:
        """Retrieve all records up to limit scoped to tenant."""
        try:
            with self._get_connection() as conn:
                with conn.cursor() as cur:
                    query = (
                        "SELECT evidence_id, source_id, source_url, publisher, entity_type, "
                        "entity_id, published_at, fetched_at, valid_from, valid_to, lot_or_barcode, "
                        "geo_point, raw_artifact_hash, extracted_fields, confidence_components, "
                        "review_status, vector_embedding, created_at, tenant_id "
                        "FROM evidence_records"
                    )
                    params: List[Any] = []
                    if tenant_id is not None:
                        clean_tenant = tenant_id.strip() if isinstance(tenant_id, str) else str(tenant_id)
                        if not clean_tenant or "\x00" in clean_tenant:
                            return []
                        query += " WHERE (tenant_id = %s OR tenant_id = 'public' OR tenant_id IS NULL)"
                        params.append(clean_tenant)
                    else:
                        query += " WHERE (tenant_id = 'public' OR tenant_id = 'default' OR tenant_id IS NULL)"
                    query += " ORDER BY created_at DESC LIMIT %s;"
                    params.append(limit)
                    cur.execute(query, tuple(params))
                    rows = cur.fetchall()
                    return [self._row_to_record(r) for r in rows]
        except Exception as exc:
            clean_err = sanitize_error_message(exc)
            raise DatabaseConnectionError(f"Failed to list evidence records: {clean_err}") from exc

    def find_by_lot_or_barcode(self, lot_or_barcode: str, tenant_id: Optional[str] = None) -> List[EvidenceRecord]:
        """Query records by lot_or_barcode scoped to tenant."""
        try:
            with self._get_connection() as conn:
                with conn.cursor() as cur:
                    query = (
                        "SELECT evidence_id, source_id, source_url, publisher, entity_type, "
                        "entity_id, published_at, fetched_at, valid_from, valid_to, lot_or_barcode, "
                        "geo_point, raw_artifact_hash, extracted_fields, confidence_components, "
                        "review_status, vector_embedding, created_at, tenant_id "
                        "FROM evidence_records WHERE lot_or_barcode = %s"
                    )
                    params: List[Any] = [lot_or_barcode]
                    if tenant_id is not None:
                        clean_tenant = tenant_id.strip() if isinstance(tenant_id, str) else str(tenant_id)
                        if not clean_tenant or "\x00" in clean_tenant:
                            return []
                        query += " AND (tenant_id = %s OR tenant_id = 'public' OR tenant_id IS NULL);"
                        params.append(clean_tenant)
                    else:
                        query += " AND (tenant_id = 'public' OR tenant_id = 'default' OR tenant_id IS NULL);"
                    cur.execute(query, tuple(params))
                    rows = cur.fetchall()
                    return [self._row_to_record(r) for r in rows]
        except Exception as exc:
            clean_err = sanitize_error_message(exc)
            raise DatabaseConnectionError(f"Failed to query database for lot/barcode '{lot_or_barcode}': {clean_err}") from exc

    def find_by_entity_id(self, entity_id: str, tenant_id: Optional[str] = None) -> List[EvidenceRecord]:
        """Query records by entity_id scoped to tenant."""
        try:
            with self._get_connection() as conn:
                with conn.cursor() as cur:
                    query = (
                        "SELECT evidence_id, source_id, source_url, publisher, entity_type, "
                        "entity_id, published_at, fetched_at, valid_from, valid_to, lot_or_barcode, "
                        "geo_point, raw_artifact_hash, extracted_fields, confidence_components, "
                        "review_status, vector_embedding, created_at, tenant_id "
                        "FROM evidence_records WHERE entity_id = %s"
                    )
                    params: List[Any] = [entity_id]
                    if tenant_id is not None:
                        clean_tenant = tenant_id.strip() if isinstance(tenant_id, str) else str(tenant_id)
                        if not clean_tenant or "\x00" in clean_tenant:
                            return []
                        query += " AND (tenant_id = %s OR tenant_id = 'public' OR tenant_id IS NULL);"
                        params.append(clean_tenant)
                    else:
                        query += " AND (tenant_id = 'public' OR tenant_id = 'default' OR tenant_id IS NULL);"
                    cur.execute(query, tuple(params))
                    rows = cur.fetchall()
                    return [self._row_to_record(r) for r in rows]
        except Exception as exc:
            clean_err = sanitize_error_message(exc)
            raise DatabaseConnectionError(f"Failed to query database for entity_id '{entity_id}': {clean_err}") from exc

    def search_by_vector(
        self,
        query_embedding: List[float],
        top_k: int = 5,
        tenant_id: Optional[str] = None,
    ) -> List[Tuple[EvidenceRecord, float]]:
        """Perform cosine similarity nearest-neighbor search using pgvector <=> operator scoped to tenant."""
        if not query_embedding:
            return []
        if len(query_embedding) != 1536:
            raise ValueError(
                f"Query vector dimension ({len(query_embedding)}) does not match pgvector schema vector(1536)."
            )
        try:
            with self._get_connection() as conn:
                with conn.cursor() as cur:
                    query = (
                        "SELECT evidence_id, source_id, source_url, publisher, entity_type, "
                        "entity_id, published_at, fetched_at, valid_from, valid_to, lot_or_barcode, "
                        "geo_point, raw_artifact_hash, extracted_fields, confidence_components, "
                        "review_status, vector_embedding, created_at, tenant_id, "
                        "(vector_embedding <=> %s::vector) AS cosine_dist "
                        "FROM evidence_records WHERE vector_embedding IS NOT NULL"
                    )
                    params: List[Any] = [query_embedding]
                    if tenant_id is not None:
                        clean_tenant = tenant_id.strip() if isinstance(tenant_id, str) else str(tenant_id)
                        if not clean_tenant or "\x00" in clean_tenant:
                            return []
                        query += " AND (tenant_id = %s OR tenant_id = 'public' OR tenant_id IS NULL)"
                        params.append(clean_tenant)
                    else:
                        query += " AND (tenant_id = 'public' OR tenant_id = 'default' OR tenant_id IS NULL)"
                    query += " ORDER BY cosine_dist ASC LIMIT %s;"
                    params.append(top_k)
                    cur.execute(query, tuple(params))
                    rows = cur.fetchall()
                    results: List[Tuple[EvidenceRecord, float]] = []
                    for r in rows:
                        rec = self._row_to_record(r[:-1])
                        dist = float(r[-1])
                        results.append((rec, dist))
                    return results
        except Exception as exc:
            clean_err = sanitize_error_message(exc)
            raise DatabaseConnectionError(f"Vector search failed: {clean_err}") from exc

    def vector_search(
        self,
        query_embedding: List[float],
        limit: int = 5,
        tenant_id: Optional[str] = None,
    ) -> List[EvidenceRecord]:
        """Convenience alias for vector similarity retrieval returning list of EvidenceRecord."""
        results = self.search_by_vector(query_embedding, top_k=limit, tenant_id=tenant_id)
        return [r for r, _ in results]

    def delete(self, evidence_id: str, tenant_id: Optional[str] = None) -> bool:
        """Delete an EvidenceRecord by ID if unverified and belonging to authorized tenant."""
        try:
            with self._get_connection() as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT pg_advisory_xact_lock(hashtext('evidence:' || %s));", (evidence_id,))
                    cur.execute("SELECT review_status, tenant_id FROM evidence_records WHERE evidence_id = %s FOR UPDATE;", (evidence_id,))
                    row = cur.fetchone()
                    if not row:
                        return False
                    status_str = row[0].lower() if isinstance(row[0], str) else str(row[0]).lower()
                    rec_tenant = row[1] if len(row) > 1 else None
                    if tenant_id is not None:
                        clean_tenant = tenant_id.strip() if isinstance(tenant_id, str) else str(tenant_id)
                        if not clean_tenant or "\x00" in clean_tenant:
                            raise EvidenceRepositoryError("Invalid or empty tenant context for deletion.")
                        if rec_tenant and rec_tenant not in (clean_tenant, "default", "public"):
                            raise EvidenceRepositoryError(
                                f"Cross-tenant deletion prohibited: cannot delete record '{evidence_id}' "
                                f"belonging to tenant '{rec_tenant}' from tenant context '{clean_tenant}'."
                            )
                    else:
                        if rec_tenant and rec_tenant not in ("default", "public"):
                            raise EvidenceRepositoryError(
                                f"Cross-tenant deletion prohibited: cannot delete private tenant record '{evidence_id}' "
                                f"belonging to tenant '{rec_tenant}' without tenant authorization context."
                            )
                    if status_str in VERIFIED_STATUSES:
                        raise EvidenceOverwriteError(f"Cannot delete verified evidence record '{evidence_id}'.")
                    cur.execute("DELETE FROM evidence_records WHERE evidence_id = %s;", (evidence_id,))
                    deleted = cur.rowcount > 0
                conn.commit()
                return deleted
        except (EvidenceOverwriteError, EvidenceRepositoryError):
            raise
        except Exception as exc:
            clean_err = sanitize_error_message(exc)
            raise DatabaseConnectionError(f"Failed to delete record {evidence_id}: {clean_err}") from exc
