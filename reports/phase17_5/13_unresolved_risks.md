# Phase 17.5 — Unresolved Risks & Production Operational Mitigations

## 1. Executive Summary
Prior to deploying Terra Trace to live cloud staging or production environments, all residual technical and operational risks must be cataloged with documented mitigations.

This report confirms that no critical blocking defects remain, but identifies key production governance requirements.

---

## 2. Residual Operational Risks Matrix

| Risk ID | Risk Description | Inherent Severity | Residual Severity | Staging / Production Mitigation |
| :--- | :--- | :---: | :---: | :--- |
| **R-17.5-01** | Cloud Billing & Paid Resource Provisioning | Critical | Low | Strict prohibition against automated provisioning without signed project owner authorization. Terraform scripts are staged locally without `apply`. |
| **R-17.5-02** | External Gemini API Rate Limits & Quota Exhaustion | High | Low | Built-in circuit breaker automatically switches to hermetic offline fallback mode upon HTTP 429 / quota exhaustion. |
| **R-17.5-03** | Database Superuser Privilege Abuse | High | Low | Cloud SQL database user provisioned for Cloud Run will only receive `SELECT, INSERT` permissions on `audit_log_entries`. No superuser credentials stored in app configuration. |
| **R-17.5-04** | Cloud SQL Single-Zone Outage | High | Low | Staging will use standard regional instance; production will mandate regional High Availability (HA) with multi-zone synchronous replication. |
| **R-17.5-05** | Audit Ledger Long-Term Storage Growth | Medium | Low | `audit_log_entries` grows linearly with request volume. Architecture supports archival of older verified ledger segments to WORM Cloud Storage with cryptographic hash checkpoints. |

---

## 3. Regulatory Compliance Affirmation
> [!NOTE]
> *Supports selected data-integrity controls relevant to US FDA 21 CFR Part 11 and EU GMP Annex 11.*
