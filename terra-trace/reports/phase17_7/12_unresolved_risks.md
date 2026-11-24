# Phase 17.7 — Unresolved Residual Risks & Staging Safeguards

| Risk ID | Risk Description | Severity | Probability | Staging Safeguard & Mitigation |
| :--- | :--- | :--- | :--- | :--- |
| **RSK-01** | Cold start latency on Cloud Run scale-up from 1 to 10 instances | Low | Medium | Minimum instances pinned to `1` (`minScale: "1"`) ensures zero cold-start for health probes. |
| **RSK-02** | Cloud SQL single-zone availability in staging | Low | Low | Staging utilizes `ZONAL` for cost containment ($74-$95/mo). Production must use `REGIONAL` HA. |
| **RSK-03** | Cloud SQL connection pool exhaustion during traffic surges | Low | Low | Hard ceiling of 200 app connections enforced by `DB_POOL_MAX=5`, utilizing only 45% of 500 limit. |
| **RSK-04** | Live Gemini API quota exhaustion or regional rate limiting | Medium | Low | Circuit breaker with exponential backoff and hermetic fallback to deterministic provider. |
| **RSK-05** | Loss of external HMAC signing keys | Medium | Low | Keys must be stored in Google Cloud Secret Manager with dual-region replication and IAM rotation. |

**Verdict: RESIDUAL RISKS ARE LOW AND MITIGATED BY ARCHITECTURAL CONTROLS.**
