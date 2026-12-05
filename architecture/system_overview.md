# Terra Trace — System Architecture Overview

**System:** Terra Trace (`D:\Terra_ai`)  
**Scope:** Environmental health analytics, product traceability, packaging OCR ingestion, product recall verification, and evidence-grounded compliance auditing.  
**Compliance Alignment:** *Supports selected data-integrity controls relevant to US FDA 21 CFR Part 11 and EU GMP Annex 11.*

---

## 1. Architectural Tiers

Terra Trace follows a **4-Tier Fail-Closed Architecture** where deterministic code gates and cryptographic integrity boundaries decouple untrusted AI/OCR outputs from authoritative publication:

```mermaid
flowchart TD
    Client["API Clients / External Integrators"] --> API["Tier 1: Entrypoint & Security Boundary<br/>apps/staging_app.py (Starlette ASGI + SecurityMiddleware)"]
    API --> Orch["Tier 2: AI Orchestration & Multi-Agent Coordination<br/>packages/orchestrator/* & packages/agents/*"]
    Orch --> Services["Tier 3: Domain Verification & Retrieval Services<br/>services/retrieval/* | services/verifier/* | services/vision/* | services/reasoning/* | services/exposure/*"]
    Services --> Foundation["Tier 4: Foundational Substrate<br/>packages/config | packages/schemas | packages/security | packages/audit | packages/providers | packages/observability"]
    Foundation --> PG[("PostgreSQL 18.6 + pgvector 0.8.6<br/>Evidence Records & Immutable Audit Ledger")]
    Foundation --> ExtLLM["External Model Providers (Optional)<br/>Gemini / OpenAI-Compatible (with Local Fallback)"]
```

## 2. Core Architectural Invariants

1. **Policy Gate Supremacy:** Neither LLM generation nor multi-agent votes can bypass `PolicyGateEngine` (`services/verifier/policy_gate.py`). Unverified, stale, missing, or lot/barcode-mismatched evidence blocks publication deterministically.
2. **Fail-Closed Regulatory Audit Trail:** Every verification execution commits a PII-scrubbed, SHA-256 hash-chained record into `PostgresAuditBackend` (`packages/audit/storage_backend.py`) protected by `pg_advisory_xact_lock` and PostgreSQL `BEFORE UPDATE OR DELETE` immutability triggers.
3. **Tenant Isolation & Cryptographic Binding:** Tenant scope propagates from API security context through `PostgresEvidenceRepository` queries (`tenant_id`) and AES-256-GCM canonical JSON AAD (`EnterpriseFieldEncryptor`).
4. **Strict Separation of Epistemic States:** Verified records (`ReviewStatus.VERIFIED` / `PUBLISHED`) cannot be overwritten or deleted (`trg_protect_verified_evidence` trigger + repository guard). Unverified OCR/AI hypotheses never auto-promote to authoritative evidence.
