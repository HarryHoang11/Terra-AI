# Terra Trace — Trust Boundaries & Security Controls

```mermaid
flowchart LR
    Untrusted["Untrusted Zone<br/>(API Clients, Uploaded Images, External URLs, Raw LLM Text)"] -->|Auth + 10MB Cap + JSON Dict Check| B1["API Security Boundary<br/>(SecurityMiddleware)"]
    Untrusted -->|64MP Guard + Magic Header + PII Reject| B2["Vision/OCR Ingestion Boundary<br/>(services/vision/ingestion.py)"]
    B1 --> AppZone["Trusted Application Zone"]
    B2 --> AppZone
    AppZone -->|DNS + RFC1918 + Metadata Block| B3["Outbound SSRF Boundary<br/>(SecureURLValidator + SafeHTTPFetcher)"]
    AppZone -->|PolicyGateEngine Supremacy| B4["Publication Gate<br/>(services/verifier/policy_gate.py)"]
    AppZone -->|pg_advisory_xact_lock + Triggers| B5["Database Integrity Boundary<br/>(PostgreSQL Triggers + Tenant Filter)"]
    B3 --> External["External Web / Model APIs"]
    B5 --> PG[("PostgreSQL 18.6")]
```

| Boundary | Threat Mitigated | Enforcement Mechanism |
|---|---|---|
| **HTTP API Ingress** | Unauthenticated calls, timing side channels, oversized payloads, cross-tenant spoofing | `hmac.compare_digest`, fail-closed prod auth, streaming body cap, tenant header format & key scope check |
| **Outbound Evidence Fetch** | SSRF to cloud metadata `169.254.169.254`, DNS rebinding, redirect smuggling | Pre-hop DNS resolution, RFC1918/loopback/IPv4-mapped IPv6 deny, socket peer IP check, 5 MB limit |
| **Uploaded Documents/Images** | Decompression bombs, path traversal, MIME spoofing, PII ingestion leaks | 64 MP Pillow limit, magic byte inspection, basename containment, regex PII blocker |
| **Field Encryption & IAM** | Key misuse, delimiter AAD injection, token forgery/replay | AES-256-GCM, SHA-256 canonical JSON AAD, HMAC-SHA256 `SecurityContext`, revocation store |
| **Evidence & Audit Storage** | Record mutation, log truncation, SQL identifier injection | PostgreSQL triggers (`BEFORE UPDATE OR DELETE`), SHA-256 hash chain, `validate_sql_identifier` |
