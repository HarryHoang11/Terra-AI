# Phase 18.9 — Observability, Structured Logging & Metrics Report

**Compliance Alignment:** *Supports selected data-integrity controls relevant to US FDA 21 CFR Part 11 and EU GMP Annex 11.*

---

## 1. Observability Infrastructure Added

1. **Structured JSON Logging & Secret Scrubbing (`packages/observability/logging.py`):**
   - Implemented `StructuredJSONFormatter` outputting single-line structured JSON (`timestamp`, `severity`, `service`, `environment`, `logger`, `correlation_id`, `message`, optional `operation`, `request_id`, `duration_ms`, `error_category`, `status_code`, scrubbed `exception`).
   - Enforces automatic `sanitize_error_message()` scrubbing on every log line and stack trace to redact database passwords (`:***@`), Google API keys (`AIza...`), bearer tokens, and `api_key=` / `password=` pairs.
   - Activated cleanly via `TERRA_STRUCTURED_LOGS=1` in `RuntimeSettings`.
2. **Thread-Safe Correlation Context (`contextvars`):**
   - `set_correlation_id()`, `get_correlation_id()`, and `clear_correlation_id()` propagate request trace IDs across ASGI middleware, audit metadata, error JSON bodies, and `X-Correlation-ID` response headers.
3. **In-Process Thread-Safe Metrics (`packages/observability/metrics.py`):**
   - Implemented `MetricsRegistry` tracking counters (`verify_requests_total`, `verify_bad_requests_total`, `verify_execution_errors_total`, `audit_persistence_failures_total`, `auth_failures_total`, `tenant_binding_violations_total`, `health_ready_failures_total`, `llm_circuit_breaker_trips_total`), gauges (`app_ready`, `llm_circuit_breaker_state`), and bounded latency percentile summaries (`min`, `p50`, `p95`, `p99`, `max`, `mean`).
   - Exposed via authenticated `GET /metrics` (`apps/staging_app.py`) alongside live `PostgresAuditBackend.get_pool_status()` and `PostgresEvidenceRepository.get_pool_status()`.
4. **Honest Health Telemetry (`apps/staging_app.py`):**
   - `/health/ready` runs live `SHOW server_version;` and `SELECT extversion FROM pg_extension WHERE extname = 'vector';` queries rather than returning hardcoded strings.
   - `/health/llm` reports live state of `app_state["llm_circuit_breaker"]` isolated per app instance.
5. **Silent Failure Elimination:**
   - Replaced silent `except Exception: pass` audit fallback handlers with `logger.warning(...)` in `packages/orchestrator/publisher.py`, `services/retrieval/hybrid_retrieval.py`, `services/retrieval/evaluator.py`, and `services/retrieval/repository_contract.py`.

---

## 2. Empirical Verification

| Check | Exact Command | Status | Exit Code | Evidence |
|---|---|---|---|---|
| Structured Log Secret Scrubbing & Correlation Context | `pytest tests/test_phase18_hardening_and_domain.py::test_structured_logging_scrubs_secrets_and_propagates_correlation -v` | **PASS** | `0` | Verified secret removal & `correlation_id` JSON output (`final_pytest.log`) |
| Authenticated `/metrics` & Correlation Header Checks | `pytest tests/test_phase18_hardening_and_domain.py::test_staging_app_non_dict_json_and_metrics_auth -v` | **PASS** | `0` | HTTP `401` unauthenticated, `200` authenticated (`final_pytest.log`) |
| Live Metrics Snapshot Under 120-Req Concurrent Load | `python scratch/phase18_8_load_and_dr_benchmark.py` | **PASS** | `0` | `evidence/performance_load_p18.json` (`verify_requests_total: 125`, `app_ready: true`, `llm_circuit_breaker_state: CLOSED`) |

- **Remaining Limitations:** `MetricsRegistry` stores metrics in-process per worker; under multi-worker Uvicorn (`Dockerfile` `--workers 2`) or horizontal Cloud Run autoscale (`max_scale=10`), metrics should be scraped/exported to Cloud Monitoring or OpenTelemetry collector for unified fleet-wide percentiles.
