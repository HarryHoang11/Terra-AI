# Phase 17.6 — Project Owner Cloud Staging Authorization Package

## 1. Executive Briefing
This package is prepared exclusively for the **Human Project Owner** to authorize the promotion of Terra Trace from local verified architecture to live Google Cloud Staging (`asia-southeast1`).

Terra Trace has completed all independent reliability, security, immutability, performance, and disaster recovery audits with a **100% pass rate (1,086 passing tests)**.

---

## 2. Staging Infrastructure Cost & Resource Bounds

| Parameter | Configuration Specification | Monthly Financial Bound (USD) |
| :--- | :--- | :---: |
| **Target Cloud Region** | `asia-southeast1` (Singapore) | Included in regional pricing |
| **Cloud SQL Database** | PostgreSQL 18.x (`db-custom-2-7680`), 20 GB SSD, Zonal | ~$52.40 |
| **Cloud Run API Service** | `minScale: 1, maxScale: 10`, 2 vCPU, 2 GB RAM per instance | ~$12.80 - $28.00 |
| **Serverless VPC Access** | 1 connector (e2-micro micro-instances, 2 min / 3 max) | ~$8.40 |
| **Secret Manager & Artifact Registry** | 3 secrets, container storage | ~$0.38 |
| **Monthly Budget Ceiling** | Hard alerting threshold with automated alert triggers | **Capped at $100.00 / month** |

---

## 3. Owner Authorization Checklist
Before executing Step 8 of the Deployment Runbook (`terraform apply`), the Project Owner must confirm:
- [ ] Designated Google Cloud Project ID confirmed.
- [ ] Billing account attached with $100/month budget alert enabled.
- [ ] Google Gemini API key obtained and stored in Secret Manager.
- [ ] Staging tenant tokens configured.
- [ ] Authorization to execute `terraform apply` granted.

```
+--------------------------------------------------------------------------+
|                                                                          |
|       PROJECT OWNER CLOUD STAGING PROVISIONING SIGN-OFF                  |
|                                                                          |
|  I hereby authorize the execution of non-destructive Terraform apply     |
|  within project <PROJECT_ID> in asia-southeast1, subject to the $100     |
|  monthly budget threshold and least-privilege security controls.         |
|                                                                          |
|  Authorized by: _________________________    Date: ____________________  |
|                                                                          |
+--------------------------------------------------------------------------+
```

---

## 4. Regulatory Compliance Affirmation
> [!NOTE]
> *Supports selected data-integrity controls relevant to US FDA 21 CFR Part 11 and EU GMP Annex 11.*
