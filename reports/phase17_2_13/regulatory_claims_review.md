# Phase 17.2.13 — Regulatory Claims Review
## Independent Audit of Compliance Language & 21 CFR Part 11 Guarantees

**Standard Evaluated:** US FDA 21 CFR Part 11 (Electronic Records; Electronic Signatures) & EU GMP Annex 11  
**Audit Scope:** Technical Controls vs. Organizational Validation Claims  
**Audit Date:** 2026-11-21  

---

### 1. Executive Compliance Finding

A critical responsibility of an independent auditor is preventing over-promoted or legally vulnerable regulatory claims.

**Audit Determination:**
Terra Trace **CANNOT** claim to be *"FDA 21 CFR Part 11 Compliant"* as a standalone software package. 

Under FDA regulations and international GAMP 5 guidance, **software by itself is never 21 CFR Part 11 compliant**. Compliance is a property of the complete socio-technical computerized system—encompassing software, hosting infrastructure, operational standard operating procedures (SOPs), workforce training, access governance, and formal validation documentation (IQ, OQ, PQ).

**Approved Standard Phrasing:**
> *"Terra Trace supports selected data-integrity controls relevant to US FDA 21 CFR Part 11 and EU GMP Annex 11."*

All documentation, marketing materials, sales decks, and API contracts must adhere to this phrasing.

---

### 2. Evaluation of Technical Controls vs. Regulatory Requirements

| 21 CFR Part 11 Requirement | Terra Trace Technical Control | Audit Status | Scope Boundary |
| :--- | :--- | :---: | :--- |
| **§ 11.10(a) Validation** | Automated regression test suite (991/991 passing tests) | **PARTIAL** | Software verification complete. Institutional OQ/PQ required by deploying organization. |
| **§ 11.10(c) Protection of Records** | PostgreSQL trigger `trg_protect_verified_evidence` physically blocks record deletion & status downgrade | **SUPPORTED** | Database engine prevents modification of verified/published evidence. |
| **§ 11.10(d) Limiting System Access** | Multi-tenant isolation, role-based access control, RLS | **SUPPORTED** | Requires deployment integration with corporate SSO / MFA. |
| **§ 11.10(e) Audit Trails** | HMAC-pseudonymized tamper-evident audit logger (`packages/audit/`) | **SUPPORTED** | Technical trail exists. Requires organizational procedures for regular audit log review. |
| **§ 11.10(g) Authority Checks** | Centralized `AnswerPublisherService` and `PolicyGateEngine` | **SUPPORTED** | Guarantees only authorized, policy-passing outputs can be published. |
| **Subpart C: Electronic Signatures** | Cryptographic digital signatures & approval tracking | **INCOMPLETE** | Electronic signature ceremonies (e.g. dual-factor signature execution) require application-tier UI integration and institutional identity verification. |

---

### 3. Mandatory Remediation Items for Regulated Deployment

Before Terra Trace can be deployed in a regulated Life Sciences or GxP environment:
1. **Computerized System Validation (CSV):** Produce formal Validation Plan, Requirements Traceability Matrix (RTM), IQ/OQ/PQ protocols, and Validation Summary Report.
2. **SOP Governance:** Author SOPs covering System Administration, Backup & Disaster Recovery, User Access Management, and Audit Trail Periodic Review.
3. **Electronic Signature Workflow:** Implement formal Subpart C dual-authentication signature challenge prior to manual evidence verification or status modification.
