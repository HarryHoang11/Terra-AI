# Phase 17.9 — Residual Operational Risks Before Staging Provisioning

| Risk ID | Risk Description | Severity | Likelihood | Mitigation Strategy |
| :--- | :--- | :--- | :--- | :--- |
| **RSK-01** | Uncapped spending beyond $100 if traffic surges occur | Medium | Low | Budget alert notifies owner; manual intervention or automated PubSub disablement required. |
| **RSK-02** | Cloud SQL single-zone availability in staging | Low | Low | Staging utilizes ZONAL for cost containment; production architecture must enforce REGIONAL HA. |
| **RSK-03** | Cloud Build first-run latency or permission errors | Low | Medium | Ensure Cloud Build Service Account has required IAM permissions before build submission. |
| **RSK-04** | Transient Gemini API rate limiting | Medium | Low | Circuit breaker with automated model fallback to `gemini-2.0-flash-lite`. |
| **RSK-05** | Cold start delay on initial container provisioning | Low | Medium | `minScale: 1` keeps 1 warm instance continuously ready for health probes. |

**Verdict: RESIDUAL RISKS ARE LOW AND MITIGATED BY DOCUMENTED CONTROLS.**
