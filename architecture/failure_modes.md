# Terra Trace — Failure Modes & Fail-Closed Guarantees

| Subsystem | Failure Mode | Expected Behavior | Verification Test |
|---|---|---|---|
| **Audit Ledger** | PostgreSQL connection loss during `verify_endpoint` | **Fail Closed** (`HTTP 503`, `Audit Persistence Failure`); response withheld | `test_persistent_audit_ledger.py::test_fail_closed_on_database_disconnect` |
| **Policy Gate** | Exception raised inside `policy_gate.evaluate()` | **Fail Closed** (`VerifierDecision.BLOCK`, `published=False`) | `packages/orchestrator/adaptive_reasoning.py:188-204` |
| **Evidence Repository** | Mutation/overwrite of `VERIFIED`/`PUBLISHED` record | Blocked by BOTH app lock (`EvidenceOverwriteError`) AND PostgreSQL trigger | `test_postgres_integration.py`, `trg_protect_verified_evidence` |
| **LLM Provider** | External HTTP 429/5xx/timeout or missing API key | Bounded retry with backoff+jitter -> circuit breaker -> safe `HERMETIC_OFFLINE_FALLBACK` without falsely claiming cloud origin | `packages/providers/llm.py` |
| **Optional KMS (`boto3`/`hvac`)**| Missing credentials / unconfigured daemon | Raises typed `KMSError` / `KMSUnavailableError`; never hangs or leaks keys | `test_packaging_and_runtime_boundaries.py` |
| **Vision / OCR** | Corrupt image payload / oversized dimensions (>64 MP) / PII in metadata | Rejected pre-OCR (`IngestionStatus.REJECTED`) with structured reasons | `test_vision_ingestion.py` |
