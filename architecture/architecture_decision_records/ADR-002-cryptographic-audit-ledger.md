# ADR-002: Append-Only Cryptographic Audit Ledger with DB Triggers

- **Status:** Accepted (Active)
- **Context:** Application-level checks alone cannot prevent privileged SQL `UPDATE`/`DELETE` tampering or concurrent tail forks across ASGI worker processes.
- **Decision:** Persist audit records using `pg_advisory_xact_lock` serialization in PostgreSQL, link entries via SHA-256 `prev_hash -> payload_sha256`, enforce sequence continuity via `BIGSERIAL`, attach `BEFORE UPDATE OR DELETE` PostgreSQL triggers, and support HMAC-signed external checkpoints (`ExternalAnchorManager`).
- **Consequences:** Serializes audit appends cleanly under multi-worker concurrency (~0.5–1.5 ms overhead per event) while detecting truncation, middle deletion, or history re-chaining.
