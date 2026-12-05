# Terra Trace — Verification & Traceability Data Flow

```mermaid
sequenceDiagram
    autonumber
    participant C as Client
    participant MW as SecurityMiddleware<br/>(apps/staging_app.py)
    participant API as verify_endpoint
    participant QN as QueryNormalizer
    participant RET as AdaptiveRetrievalEngine<br/>(services/retrieval)
    participant CR as CriticAgent
    participant PG as PolicyGateEngine<br/>(services/verifier)
    participant AUD as PrivacyAuditLogger<br/>+ PostgresAuditBackend

    C->>MW: POST /api/v1/verify (API Key, X-Tenant-ID, JSON)
    MW->>MW: Constant-time auth + payload bound + correlation ID
    MW->>API: Forward validated request + tenant context
    API->>QN: Normalize query & extract lot/barcode/domain
    API->>RET: Query evidence scoped by tenant_id (hybrid + pgvector)
    RET-->>API: EvidenceRecord[]
    API->>CR: Critique candidate GroundedAnswer against evidence
    API->>PG: Deterministic PolicyGate evaluation (supremacy gate)
    PG-->>API: VerificationResult + PublicationAuthorization
    API->>AUD: record_event() (PII scrub -> pg_advisory_xact_lock -> SHA-256 chain)
    alt Audit write fails
        AUD-->>API: AuditPersistenceError
        API-->>C: HTTP 503 Fail Closed (no response published)
    else Audit write succeeds
        AUD-->>API: AuditLogEntry committed
        API-->>C: HTTP 200 Verification Response + X-Correlation-ID
    end
```
