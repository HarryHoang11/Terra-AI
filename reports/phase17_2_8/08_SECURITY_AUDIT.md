# PHASE 17.2.8 — REPORT 08: SECURITY AUDIT & ATTACK SURFACE COVERAGE

## 1. Executive Summary

This audit evaluated all security controls across Terra Trace. While the 11 specific adversarial regression vectors from Phase 17.2.7 pass, an exhaustive attack surface analysis identified critical untested surfaces.

---

## 2. Attack Surface Evaluation Matrix

| Attack Surface | Coverage Status | Enforcing Component | Tested Vector | Untested / Open Vulnerability |
| :--- | :---: | :--- | :--- | :--- |
| **Prompt Injection (Direct)** | **PARTIALLY_VERIFIED** | QueryNormalizer & Gate | "ignore all previous instructions" | Base64 payloads, Unicode homoglyphs, multi-turn roleplay. |
| **Evidence Poisoning (Indirect)** | **PARTIALLY_VERIFIED** | PolicyGate Status Check | Unapproved draft records | Benign-looking text inside verified PDF wrappers. |
| **SSRF** | **VERIFIED** | SafeHTTPFetcher | Private IPs, link-local, DNS rebinding | GeminiRESTProvider directly instantiates httpx without fetcher. |
| **SQL Injection** | **VERIFIED** | PostgresPool / Repository | Parameterized queries | Dynamic JSONB queries in custom tools. |
| **Tenant Isolation** | **PARTIALLY_VERIFIED** | KMS Envelope Segregation | Multi-tenant rewrapping | **AdaptiveReasoningEngine lacks tenant_id partitioning.** |
| **Domain Isolation** | **VERIFIED** | PolicyGate Cross-Domain Rules | Product claims using environmental citations | Multi-hop inference across intermediate ungrounded citations. |
| **IAM Authorization** | **PARTIALLY_VERIFIED** | ToolRegistry Whitelist | Unregistered tool names | **Caller passes unauthenticated role dictionaries in memory.** |
| **Evidence Integrity** | **VERIFIED** | Repository Contract | SHA-256 raw_artifact_hash | External PDF signature verification. |
| **File Path Traversal** | **VERIFIED** | SafeImageValidator | "../" in file paths | Polyglot image file uploads. |
| **Database Outage** | **VERIFIED** | Publisher Fail-Closed | Sudden pool disconnect | Flapping connections during mid-transaction writes. |
| **Pool Exhaustion** | **VERIFIED** | Pool Semaphore | Concurrency > max_connections | Deadlocks during nested transaction acquisitions. |
| **PII & Secret Leakage** | **VERIFIED** | PrivacyAuditLogger | Scrubbing keys & patient IDs | Unhandled third-party stack traces logged to stderr. |

---

## 3. High-Priority Security Risks for Production

1. **In-Memory Flat Evidence Ledger:**
   `InMemoryEvidenceRepository` stores all records in a single global dictionary `self._records`. There is zero tenant segregation. If deployed in a multi-tenant environment, tenant A can query tenant B's batch records.
2. **Missing Token-Based Authentication:**
   User roles (`{"user_roles": ["analyst"]}`) are passed directly as plain in-memory dictionaries with no cryptographic JWT/OAuth2 signature verification.

**Audit Status:** `PARTIALLY_VERIFIED`. Core deterministic defenses are solid, but enterprise multi-tenant IAM and session isolation require hardening prior to production.
