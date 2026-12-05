# Terra Trace — Component Inventory

| Component | Path | Layer | Primary Responsibility |
|---|---|---|---|
| **Staging ASGI App** | `apps/staging_app.py` | Entrypoint | Starlette ASGI app, lifespan pool management, health probes, `SecurityMiddleware`, `/api/v1/verify` |
| **Config & Sanitization** | `packages/config/settings.py` | Substrate | Centralized `RuntimeSettings`, DSN lookup, SQL identifier allowlisting, credential/secret redaction |
| **Pydantic V2 Contracts** | `packages/schemas/*.py` | Substrate | 15 strict schema modules (`extra="forbid"`), including `audit.py`, `evidence.py`, `answer.py`, `verification.py` |
| **Observability** | `packages/observability/*.py` | Substrate | Contextvar correlation IDs, JSON log formatter (secret-scrubbed), thread-safe `MetricsRegistry` |
| **Cryptographic Engine** | `packages/security/crypto_engine.py` | Security | AES-256-GCM AEAD envelope encryption, canonical AAD, DEK rewrapping, memory zeroization |
| **Zero-Trust IAM** | `packages/security/iam.py` | Security | 6 orthogonal roles, HMAC-SHA256 `SecurityContext` signing/verification, token revocation store |
| **KMS Providers** | `packages/security/kms_provider.py` | Security | FileBacked KMS, optional `boto3` AWS KMS & `hvac` Vault adapters, `AuthorizedKeyBroker` |
| **SSRF / URL Guards** | `packages/security/url_validator.py`, `http_fetcher.py` | Security | RFC1918/metadata/IPv4-mapped IPv6 blocking, DNS rebinding check, 5 MB redirect-audited fetcher |
| **Audit Ledger & Anchors**| `packages/audit/privacy_logger.py`, `storage_backend.py`, `external_anchoring.py` | Security/Audit | PII scrubbing, SHA-256 hash chain, PostgreSQL/JSONL/Memory backends, HMAC checkpoints |
| **LLM & Embedding Adapters**| `packages/providers/llm.py`, `embedding.py` | Substrate | `BaseLLMProvider`/`BaseEmbeddingProvider`, circuit breaker, bounded retry, hermetic fallbacks |
| **Prompt Registry** | `packages/prompts/registry.py` | Substrate | Versioned prompt storage and SHA-256 integrity validation |
| **Orchestration Engine** | `packages/orchestrator/*` | Coordination | `AdaptiveReasoningEngine`, `TaskPlanner`, `TaskExecutor`, `Tools`, `Publisher`, `SafeParser` |
| **Multi-Agent Swarm** | `packages/agents/*` | Coordination | `Supervisor`, `Orchestrator`, `QueryNormalizer`, `CriticAgent`, `Synthesizer`, domain agents |
| **Evidence Repository** | `services/retrieval/repository_contract.py` | Service | `PostgresConnectionPoolManager`, `PostgresEvidenceRepository`, overwrite protection triggers |
| **Hybrid RAG Retrieval** | `services/retrieval/hybrid_retrieval.py`, `adaptive_selector.py`, `evaluator.py` | Service | Dense + lexical hybrid search, adaptive strategy selection, Precision/Recall/MRR/nDCG evaluator |
| **Policy & Verification** | `services/verifier/policy_gate.py`, `independent_verifier.py` | Service | Deterministic pre-action and post-synthesis policy gates (TTL, citations, lot/barcode integrity) |
| **Vision & OCR** | `services/vision/ingestion.py`, `extraction.py`, `ocr_harness.py` | Service | Safe image validation (64MP bomb guard), PII rejection, Tesseract/mock OCR, CER/WER harness |
| **Reasoning & Exposure** | `services/reasoning/*`, `services/exposure/*` | Service | Conflict/temporal-spatial/uncertainty detectors, environmental unit conversion & risk characterization |
