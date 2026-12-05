-- Migration 003: PostgreSQL Row-Level Security (RLS) Tenant Isolation for evidence_records
-- Enforces tenant row boundaries when session variable `app.current_tenant` is bound,
-- while remaining compatible with unscoped maintenance connections.

ALTER TABLE evidence_records ENABLE ROW LEVEL SECURITY;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_policies
        WHERE schemaname = 'public'
          AND tablename = 'evidence_records'
          AND policyname = 'tenant_isolation_evidence'
    ) THEN
        CREATE POLICY tenant_isolation_evidence ON evidence_records
        USING (
            COALESCE(NULLIF(current_setting('app.current_tenant', true), ''), '') = ''
            OR tenant_id = current_setting('app.current_tenant', true)
            OR tenant_id IN ('public', 'default')
            OR tenant_id IS NULL
        )
        WITH CHECK (
            COALESCE(NULLIF(current_setting('app.current_tenant', true), ''), '') = ''
            OR tenant_id = current_setting('app.current_tenant', true)
            OR tenant_id IN ('public', 'default')
            OR tenant_id IS NULL
        );
    END IF;
END $$;
