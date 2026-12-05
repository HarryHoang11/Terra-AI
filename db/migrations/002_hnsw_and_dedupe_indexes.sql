-- Migration 002: Vector Cosine Index (HNSW) & Redundant Audit Index Cleanup
-- Addresses Phase 18.0 DB baseline findings:
--   1. Adds HNSW vector similarity index on evidence_records(vector_embedding)
--   2. Adds composite (tenant_id, review_status) index
--   3. Removes legacy duplicate audit_log_entries indexes while preserving canonical idx_audit_log_entries_*

DROP INDEX IF EXISTS idx_audit_component;
DROP INDEX IF EXISTS idx_audit_payload_sha256;
DROP INDEX IF EXISTS idx_audit_request_id;
DROP INDEX IF EXISTS idx_audit_timestamp;

CREATE INDEX IF NOT EXISTS idx_evidence_tenant_status
    ON evidence_records(tenant_id, review_status);

CREATE INDEX IF NOT EXISTS idx_evidence_vector_hnsw
    ON evidence_records USING hnsw (vector_embedding vector_cosine_ops);
