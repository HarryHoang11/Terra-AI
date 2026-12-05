# Phase 18.0 — Baseline Architecture Inventory

**Verification Objective:** Map system components, dependency direction, cycles, oversized modules, and static code defects from actual source AST inspection.  
**Evidence:** `reports/phase18/evidence/static_baseline_ast.json`

---

## 1. Component Layers

- **Entrypoint / HTTP API:** `apps/staging_app.py` (306 lines, Starlette ASGI + `SecurityMiddleware` + 4 routes).
- **Domain Orchestration:** `packages/orchestrator/` (`adaptive_reasoning.py`, `compound_system.py`, `executor.py`, `planner.py`, `replanner.py`, `publisher.py`, `tools.py`, `safe_parser.py`, `failure_classifier.py`).
- **Agents:** `packages/agents/` (`orchestrator.py`, `supervisor.py`, `synthesizer.py`, `critic.py`, `query_normalizer.py`, `registry.py`, `base.py`, `domain/*`).
- **Providers & Prompts:** `packages/providers/` (`llm.py`, `embedding.py`), `packages/prompts/` (`registry.py`).
- **Security & Audit:** `packages/security/` (`crypto_engine.py`, `kms_provider.py`, `iam.py`, `http_fetcher.py`, `url_validator.py`, `health_privacy.py`, `migration.py`), `packages/audit/` (`privacy_logger.py`, `storage_backend.py`, `external_anchoring.py`).
- **Schemas & Memory:** `packages/schemas/` (14 Pydantic v2 contracts), `packages/memory/`.
- **Services:** `services/retrieval/` (`repository_contract.py`, `hybrid_retrieval.py`, `adaptive_selector.py`, `evaluator.py`, `semantic_retrieval.py`), `services/verifier/` (`policy_gate.py`, `independent_verifier.py`), `services/vision/` (`ingestion.py`, `extraction.py`, `ocr_harness.py`, `document_intelligence.py`), `services/reasoning/`, `services/exposure/`.

## 2. Structural & Code-Quality Findings Detected

1. **Circular Module Dependency:**
   - `packages.audit.privacy_logger` <-> `packages.audit.storage_backend` (mitigated via delayed local imports inside `__init__`, but models/constants belong in a shared schema module).
2. **Layer Inversion:**
   - `packages/audit/storage_backend.py` imports upward from `services.retrieval.repository_contract` (`get_test_database_url`), breaking the `services -> packages` dependency rule.
3. **Oversized Core Modules (>= 600 lines):**
   - `services/retrieval/repository_contract.py` (1,346 lines — mixes DDL, pool manager, in-memory repo, Postgres repo, DSN config)
   - `services/verifier/policy_gate.py` (1,143 lines)
   - `packages/security/kms_provider.py` (1,142 lines)
   - `packages/providers/llm.py` (1,133 lines)
   - `packages/orchestrator/tools.py` (933 lines)
   - `packages/orchestrator/executor.py` (844 lines)
   - `packages/providers/embedding.py` (776 lines)
   - `packages/audit/storage_backend.py` (754 lines)
4. **Type Annotation Coverage (Core Modules):**
   - 635 functions/methods: **98.1% (623/635)** full parameter annotations; **81.6% (518/635)** explicit return annotations (117 missing return annotations).
5. **Exception Handling & Static Findings:**
   - 38 `except Exception: pass` patterns and 27 `except Exception: return ...` patterns flagged across `packages`, `services`, `apps`, and `scripts` requiring audit.
   - `packages/audit/storage_backend.py` interpolates `self.table_name` via Python f-strings into SQL/DDL without identifier validation.
   - 26 `.bak_phase17_*` backup files remain inside core package directories.
6. **Missing Formal Architecture Docs:** No `architecture/` directory exists yet.
