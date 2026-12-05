# Phase 17.8 — Unresolved Residual Risks & Safeguards

| Risk ID | Risk Description | Severity | Probability | Safeguard & Mitigation |
| :--- | :--- | :--- | :--- | :--- |
| **RSK-01** | Cold start latency on Cloud Run scale-up | Low | Medium | Minimum instances pinned to `1` (`minScale: 1`), keeping 1 warm container at all times. |
| **RSK-02** | Cloud SQL single-zone availability in staging | Low | Low | Staging uses ZONAL for cost containment ($74-$95/mo); production requires REGIONAL HA. |
| **RSK-03** | Transient Gemini API quota or rate limiting | Medium | Low | Circuit breaker with exponential backoff and automated fallback to `gemini-2.0-flash-lite`. |
| **RSK-04** | Cloud SQL connection pool saturation under DDoS | Low | Low | Hard ceiling of 200 app connections enforced by `DB_POOL_MAX=5`, utilizing 45% of 500 limit. |
| **RSK-05** | Loss of external HMAC signing keys | Medium | Low | Checkpoint signing keys managed in Google Secret Manager with dual-region replication. |

**Verdict: RESIDUAL RISKS ARE LOW AND ARCHITECTURALLY BOUNDED.**
