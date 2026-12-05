# ADR-003: Configuration Layering & Audit Schema Decoupling (Phase 18.1)

- **Status:** Accepted (Implemented in Phase 18.1)
- **Context:** Phase 18.0 static analysis identified a leaf import cycle (`packages.audit.privacy_logger` <-> `packages.audit.storage_backend`), an upward layer inversion (`packages.audit.storage_backend` importing `services.retrieval.repository_contract`), and duplicate URL sanitization helpers.
- **Decision:**
  1. Extract `AuditLogEntry`, `AuditLedgerCheckpoint`, and `GENESIS_HASH` into `packages/schemas/audit.py`.
  2. Extract DSN lookup, `RuntimeSettings`, credential redaction, and `validate_sql_identifier` into `packages/config/settings.py`.
  3. Maintain backward-compatible re-exports in `privacy_logger.py`, `storage_backend.py`, and `repository_contract.py`.
- **Consequences:** Eliminates all circular module dependencies (`0` SCCs) and enforces strict downward dependencies across all substrate packages.
