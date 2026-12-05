-- Migration 001: Initial Core Schema & Immutability Triggers for Terra Trace
-- Idempotent baseline defining evidence_records and audit_log_entries.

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

CREATE TABLE IF NOT EXISTS audit_log_entries (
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
    metadata JSONB DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_audit_log_entries_request_id ON audit_log_entries(request_id);
CREATE INDEX IF NOT EXISTS idx_audit_log_entries_component ON audit_log_entries(component);
CREATE INDEX IF NOT EXISTS idx_audit_log_entries_payload_sha256 ON audit_log_entries(payload_sha256);
CREATE INDEX IF NOT EXISTS idx_audit_log_entries_timestamp ON audit_log_entries(timestamp);

CREATE OR REPLACE FUNCTION prevent_audit_log_modification()
RETURNS TRIGGER AS $$
BEGIN
    RAISE EXCEPTION 'Audit ledger records are strictly append-only: UPDATE and DELETE operations are forbidden.';
END;
$$ LANGUAGE plpgsql;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_trigger WHERE tgname = 'trg_prevent_audit_log_modification'
    ) THEN
        CREATE TRIGGER trg_prevent_audit_log_modification
        BEFORE UPDATE OR DELETE ON audit_log_entries
        FOR EACH ROW
        EXECUTE FUNCTION prevent_audit_log_modification();
    END IF;
END $$;
