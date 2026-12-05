# Phase 17.9 — FinOps Cost Reassessment & Budget Alert Audit

## 1. Itemized Cost Breakdown (Google Cloud `asia-southeast1`)
An independent line-item audit was conducted for all required staging components:

| Component | Specification | Pricing Basis | Estimated Monthly Cost |
| :--- | :--- | :--- | :--- |
| **Cloud SQL Compute** | `db-custom-2-7680` (2 vCPU, 7.68 GB RAM) | Zonal, 730 hrs/mo | **$65.00 – $80.00** |
| **Cloud SQL Storage** | 10 GB SSD + 20 GB backup/PITR | $0.17/GB storage + $0.08/GB backup | **$3.30** |
| **Cloud Run Compute** | `minScale = 1`, 2 vCPU, 2 GiB | Idle memory + active CPU during requests | **$12.00 – $22.00** |
| **VPC Connector** | Serverless VPC Access (2 `e2-micro` instances) | $0.0084/hr per instance $\times 2 \times 730$ | **$12.26** |
| **Artifact Registry** | 1 image (~1.5 GB compressed) | $0.10 / GB-month | **$0.15** |
| **Cloud Logging** | ~2–5 GB log volume / month | First 50 GB free | **$0.00** |
| **Secret Manager** | 3 secrets, 6 versions, 10,000 accesses | First 10,000 operations free | **$0.18** |
| **Network Egress** | Internal private IP to Cloud SQL | Free within same zone/region | **$0.00** |

---

## 2. Usage Scenarios
- **Scenario A: Low Usage / Idle Staging:** Cloud SQL running, minimal test requests.  
  $$\text{Estimated Cost} = \mathbf{\$55.00 - \$70.00 / \text{month}}$$
- **Scenario B: Expected Staging Usage:** Regular daily automated smoke tests, CI runs, periodic verification.  
  $$\text{Estimated Cost} = \mathbf{\$85.00 - \$105.00 / \text{month}}$$
- **Scenario C: Peak Usage / Heavy Load:** Sustained autoscale to 10 Cloud Run instances, continuous benchmark stress testing.  
  $$\text{Estimated Cost} = \mathbf{\$180.00 - \$240.00 / \text{month}}$$

---

## 3. Critical FinOps Finding: Budget Alert vs Hard Spending Cap
> [!WARNING]
> **A Google Cloud Budget Alert is NOT a hard spending cap.**
> In Google Cloud, a billing budget sends email notifications when spending exceeds 50%, 80%, or 100% of the threshold ($100.00). **It does NOT automatically terminate, throttle, or stop running Cloud Run or Cloud SQL instances.**
> To prevent unexpected cost overruns during sustained testing, the Project Owner must either wire an automated Cloud Function / Cloud Run disablement via Pub/Sub or manually monitor Cloud Console billing.

**Verdict: PARTIALLY VERIFIED — Realistic expected cost is $85-$105/mo; budget alert is an alert, not an auto-kill switch.**
