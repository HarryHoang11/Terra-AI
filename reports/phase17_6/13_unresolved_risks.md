# Phase 17.6 — Unresolved Risks & Operational Safeguards Report

## 1. Executive Summary
This report catalogs all residual risks, boundary conditions, and human approval gates required before activating Google Cloud Staging (`asia-southeast1`).

Zero critical code or architectural blockers remain within the repository.

---

## 2. Residual Operational Risks Matrix

| Risk ID | Risk Description | Inherent Severity | Residual Severity | Staging / Production Mitigation |
| :--- | :--- | :---: | :---: | :--- |
| **R-17.6-01** | Cloud Billing & Paid Resource Provisioning | Critical | Low | Strict prohibition against automated provisioning without signed project owner authorization. Terraform scripts are staged locally without `apply`. |
| **R-17.6-02** | External Gemini API Rate Limits & Quota Exhaustion | High | Low | Built-in circuit breaker automatically switches to hermetic offline fallback mode upon HTTP 429 / quota exhaustion. |
| **R-17.6-03** | Database Superuser Privilege Abuse | High | Low | Cloud SQL database user provisioned for Cloud Run will only receive `SELECT, INSERT` permissions on `audit_log_entries`. No superuser credentials stored in app configuration. |
| **R-17.6-04** | Cloud SQL Single-Zone Outage | High | Low | Staging will use standard regional instance; production will mandate regional High Availability (HA) with multi-zone synchronous replication. |
| **R-17.6-05** | External Anchoring Key Compromise | Medium | Low | Key rotation architecture implemented in `ExternalAnchorManager`. Keys stored in Google Cloud Secret Manager with strict IAM access restrictions. |

---

## 3. Regulatory Compliance Affirmation
> [!NOTE]
> *Supports selected data-integrity controls relevant to US FDA 21 CFR Part 11 and EU GMP Annex 11.*
