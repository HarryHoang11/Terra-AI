# TERRA AI — PHASE 9A: PRIORITIZED SYSTEM AUDIT REPORT

**Date:** 2026-10-25  
**Author:** Antigravity AI Engineering & Audit Team  
**Repository:** `D:\Terra_ai\terra-trace`  
**Git Baseline Commit:** `363e99b27102d5a142a8241d2dc8033d59778b60` (`master`)  
**Official Audit Verdict:** **`AUDIT_COMPLETE_CRITICAL_FINDINGS`**

---

## 1. Executive Summary

Phase 9A conducted an independent, comprehensive system audit across the entire Terra AI codebase (`terra-trace`), categorizing findings by strict risk tiers:
- **P0 — Critical:** Data loss risks, secret leakage, unauthorized access, severe vulnerabilities.
- **P1 — High:** Core functional defects, data corruption/overwrite, pipeline disconnections.
- **P2 — Medium:** AI accuracy, OCR readiness, RAG, citations, schema extraction, verifier fidelity.
- **P3 — Low:** Performance, vector indexing, logging maintainability, dependency declarations.
- **P4 — Enhancement:** Architectural extensions, REST API layer.

The audit was executed with zero destructive commands, zero database resets, zero file deletions, and zero source code alterations (all 258 test cases and the reasoning benchmark remain 100% PASS).

### Key Audit Findings Summary
1. **Critical Data Risk (P0):** Zero database backup scripts (`pg_dump`), snapshot mechanisms, or disaster recovery procedures exist for PostgreSQL databases `terra_ai` or `terra_ai_test`.
2. **Audit Ledger Volatility (P1):** While the cryptographic hash chaining and HMAC checkpointing algorithms are mathematically sound, the audit log entries reside strictly in an in-memory Python list (`self.log_sink`). A worker cycle or process crash permanently obliterates the audit trail.
3. **Evidence Overwrite Vulnerability (P1):** In `services/retrieval/repository_contract.py`, `save_record()` executes `ON CONFLICT (evidence_id) DO UPDATE`, allowing duplicate IDs to silently overwrite verified evidence records, artifact hashes, and review statuses without creating a historical version.
4. **LLM Provider Disconnection (P1):** The repository features prompt templates and Pydantic schemas, but contains zero live LLM provider client libraries (`openai`, `google.generativeai`, `anthropic`). All execution currently runs via deterministic offline fallbacks or mock handlers.
5. **Missing Embedding Generator (P2):** The PostgreSQL `vector(1536)` column and `<=>` cosine distance search are implemented, but there is no text-to-vector embedding service.
6. **Release Gate Stage 6 Honestly Blocked (P2):** The OCR engine and Vietnamese language model are operational, but `tests/fixtures/images/` currently holds 0 physical packaging images. Stage 6 remains honestly `[BLOCKED] [NO_IMAGES]`.

---

## 2. Git State & Preservation Verification

### Pre-Audit & Post-Audit Git State
- **Branch:** `master`
- **HEAD Commit:** `363e99b27102d5a142a8241d2dc8033d59778b60`
- **Tracked Modifications Preserved (11 files):**
  - `.gitignore`
  - `terra-trace/packages/audit/__init__.py`
  - `terra-trace/packages/audit/privacy_logger.py`
  - `terra-trace/packages/schemas/__init__.py`
  - `terra-trace/packages/schemas/answer.py`
  - `terra-trace/packages/schemas/evidence.py`
  - `terra-trace/services/verifier/policy_gate.py`
  - `terra-trace/tests/test_audit_integrity.py`
  - `terra-trace/tests/test_audit_privacy.py`
  - `terra-trace/tests/test_policy_gate.py`
  - `terra-trace/tests/test_prompt_injection.py`
- **Database Preservation:** Databases `terra_ai` and `terra_ai_test` on port 2402 remained completely intact with zero data loss or migration alterations.

---

## 3. Verified System Architecture & Execution Flow

Based on direct source code inspection, the actual runtime execution pipeline operates as follows:

```
[User Query / Image Payload]
           │
           ▼
[RouterInputEnvelope] ──(extra="forbid")──► Pydantic Validation
           │
           ▼
[Router Classifier] ──► RouterDecision (Prompt: packages/prompts/router.v1.txt)
           │
           ├─► If Ambiguous ──► CLARIFICATION_REQUIRED (Safe Clarification)
           ├─► If Dangerous ──► BLOCKED (Policy Refusal)
           │
           ▼
[TaskPlanner (DAG)] ──► TaskPlan (Kahn's algorithm cycle check, stage partitioning)
           │
           ▼
[TaskExecutionEngine]
    ├─► Step 1: Vision / OCR Inspection (services/vision/extraction.py)
    │        └─► TesseractOCREngine (v5.4.0 + vie.traineddata) -> OCRExtractionResult
    │        └─► SafeImageValidator (magic byte verification, size bounds)
    │        └─► EvidenceRecord (ReviewStatus.RAW, SHA-256 artifact hash)
    │
    ├─► Step 2: RAG Retrieval (services/retrieval/repository_contract.py)
    │        └─► PostgresEvidenceRepository (PostgreSQL 18.6, pgvector v0.8.6)
    │        └─► Exact ID / Lot Query & Vector Cosine Similarity (<=>)
    │
    └─► Step 3: Synthesis Handler (packages/orchestrator/executor.py)
             └─► Formulates GroundedAnswer (Claims mapped to Citations)
           │
           ▼
[AnswerPublisherService] (packages/orchestrator/publisher.py)
    │
    ▼
[PolicyGateEngine] (services/verifier/policy_gate.py)
    ├─ Check 1: Citation Integrity (all claim IDs exist in evidence registry)
    ├─ Check 2: Claim Support (no unwarranted conclusions)
    ├─ Check 3: Identifier Integrity (user lot strictly matches citation lot)
    ├─ Check 4: Temporal Integrity (evidence within validity bounds)
    ├─ Check 5: Source Integrity (ReviewStatus.RAW blocked without human review)
    └─ Check 6: Scope Integrity (SSRF / URL whitelist validation)
           │
           ├─► If PASS & PUBLISH ──► can_publish=True -> GroundedAnswer Published
           └─► If BLOCK / REJECT ──► can_publish=False -> SAFE_FALLBACK_ADVISORY
           │
           ▼
[PrivacyAuditLogger] ──► PII Scrubbed -> Chained Cryptographic Hash Ledger
```

---

## 4. Prioritized Audit Findings Matrix (P0–P4)

| ID | Priority | Component | Evidence | Impact | Status | Recommended Remediation |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **AUDIT-P0-01** | **P0 (Critical)** | Database / Operations | Zero backup scripts, zero `.sql`/`.dump` files, zero automated pg_dump cron jobs in repo. | Total data loss risk if PostgreSQL host crashes or storage fails. | `CONFIRMED` | Implement automated, encrypted `pg_dump` backup & restore verification script (`scripts/backup_db.py`). |
| **AUDIT-P1-01** | **P1 (High)** | `packages/audit/` | `PrivacyAuditLogger.log_sink` is an in-memory Python `List[AuditLogEntry]`. Zero disk or DB persistence. | Process restarts or worker cycles permanently erase cryptographic audit logs. | `CONFIRMED` | Add durable append-only persistence (PostgreSQL audit table or HMAC-sealed JSONL log). |
| **AUDIT-P1-02** | **P1 (High)** | `services/retrieval/` | `save_record()` executes `ON CONFLICT (evidence_id) DO UPDATE SET raw_artifact_hash = EXCLUDED.raw_artifact_hash, review_status = EXCLUDED.review_status`. | A rogue or duplicate ingestion can silently overwrite a previously audited/verified record. | `CONFIRMED` | Enforce immutability guard: block updates to records with `review_status = 'verified'` or implement versioning. |
| **AUDIT-P1-03** | **P1 (High)** | `packages/orchestrator/` | Zero LLM provider client SDKs (`openai`, `google.generativeai`, `anthropic`) imported or configured. | System relies on deterministic mocks/rules; cannot process open-domain user queries in production. | `CONFIRMED` | Implement a pluggable LLM provider client adapter adhering to `SafeLLMParser.execute_with_bounded_retry()`. |
| **AUDIT-P2-01** | **P2 (Medium)** | `services/retrieval/` | `search_by_vector()` accepts `List[float]`, but zero text-to-vector embedding models exist in codebase. | Vector similarity search cannot be dynamically triggered from natural language text queries. | `CONFIRMED` | Integrate an embedding service client (e.g. `text-embedding-3-small` or HuggingFace BGE) for queries and documents. |
| **AUDIT-P2-02** | **P2 (Medium)** | `tests/fixtures/images/` | `manifest.json` defines 20 samples, but 0 physical image files exist on disk. | Stage 6 of the enterprise release gate remains `[BLOCKED] [NO_IMAGES]`. | `CONFIRMED` | Onboard 10–20 authentic smartphone photographs of Vietnamese packaging labels into `tests/fixtures/images/`. |
| **AUDIT-P2-03** | **P2 (Medium)** | `services/retrieval/` | Database schema is hardcoded raw DDL string `POSTGRES_PGVECTOR_DDL`. No Alembic or migration tool. | Schema changes cannot be version-controlled, audited, or safely migrated in production. | `CONFIRMED` | Initialize Alembic migrations environment (`alembic/`) to manage database schema evolutions. |
| **AUDIT-P3-01** | **P3 (Low)** | `services/retrieval/` | `POSTGRES_PGVECTOR_DDL` lacks an HNSW or IVFFlat index on `vector_embedding`. | Cosine similarity vector queries execute full sequential table scans ($O(N)$ latency degradation). | `CONFIRMED` | Add `CREATE INDEX IF NOT EXISTS idx_evidence_vector_hnsw ON evidence_records USING hnsw (vector_embedding vector_cosine_ops);`. |
| **AUDIT-P3-02** | **P3 (Low)** | `services/verifier/` | Line 169 in `policy_gate.py` calls `validate_url(citation.source_url, resolve_dns=False)`. | DNS resolution is skipped during citation verification; potential TOCTOU risk if active fetcher added. | `CONFIRMED` | Enforce socket-level IP pinning and DNS re-verification at request time whenever an active fetcher is introduced. |
| **AUDIT-P3-03** | **P3 (Low)** | `pyproject.toml` | `pyproject.toml` lists only `pydantic>=2.0.0`; `psycopg` and `Pillow` are required but omitted. | Fresh installations via `pip install -e .` fail due to missing runtime dependencies. | `CONFIRMED` | Declare `psycopg[binary]>=3.1.0` and `Pillow>=10.0.0` under `project.dependencies`. |
| **AUDIT-P4-01** | **P4 (Enhancement)** | Architecture | Repository is currently an offline Python package; zero HTTP/REST API endpoints exist. | External frontends or services cannot invoke Terra AI over network protocols. | `CONFIRMED` | Build an authenticated FastAPI service layer with OpenAPI documentation and health endpoints. |

---

## 5. Detailed Evidence & Audit Verification

### 5.1. Database, pgvector & Secrets (P0 Verification)
- **Host & Port:** PostgreSQL 18.6 on x86_64-windows running on `127.0.0.1:2402`.
- **Active Databases:** `postgres`, `learnx_ai`, `terra_ai_test`, `terra_ai`.
- **Extension Status:** `pgvector` v0.8.6 is active and functional. Cosine distance operator (`<=>`) verified.
- **Table Integrity:** `evidence_records` verified with 0 residual test artifacts (clean rollback guaranteed).
- **Secrets Audit:** Codebase scan across all non-test files found zero committed passwords or API tokens. Secrets are strictly loaded via `.env` (excluded by `.gitignore`).

### 5.2. Audit Ledger & Cryptographic Integrity (P1 Verification)
- **Hash Chaining:** `AuditLogEntry` computes `payload_sha256 = SHA256(prev_hash + sanitized_text)`.
- **PII Scrubbing:** Verified redaction of Vietnamese CCCD IDs, 16-digit cards, emails, and phone numbers.
- **Volatility Flaw Confirmed:** Inspection of `packages/audit/privacy_logger.py` confirmed `self.log_sink` is an unpersisted Python in-memory list.

### 5.3. Evidence Overwrite Vulnerability (P1 Verification)
- **Source Inspection:** `services/retrieval/repository_contract.py` line 243:
  ```sql
  ON CONFLICT (evidence_id) DO UPDATE SET
      raw_artifact_hash = EXCLUDED.raw_artifact_hash,
      review_status = EXCLUDED.review_status;
  ```
- **Risk:** An unvetted external ingestion payload can maliciously overwrite an existing `verified` evidence record, resetting its cryptographic hash and status.

### 5.4. Core Execution Flow & Policy Gate (P1 Verification)
- **Fail-Closed Verification:** When an unreviewed `ReviewStatus.RAW` record is cited, `PolicyGateEngine` generates a `CRITICAL` issue (`SOURCE_INVALID`) and halts publication (`can_publish=False`).
- **Identifier Protection:** If a user query asks for `LOT-TG2026-001` but evidence lists `LOT-TG2026-999`, the policy gate detects the mismatch and blocks publication.

### 5.5. AI & OCR Quality (P2 Verification)
- **Tesseract Engine:** Version 5.4.0.20240606 (`C:\Program Files\Tesseract-OCR\tesseract.exe`).
- **Vietnamese Model:** `C:\Users\Admin\AppData\Local\tessdata\vie.traineddata` (531,275 bytes, SHA-256 verified).
- **Fail-Closed Missing Language:** Requesting an uninstalled language (`fra`) raises `OCREngineUnavailableError`.
- **Physical Dataset Status:** 0 image files in `tests/fixtures/images/`. Stage 6 of the enterprise release gate remains honestly `[BLOCKED] [NO_IMAGES]`.

---

## 6. Empirical Test Suite Execution Record

All 7 required verification suites were executed sequentially:

| Stage / Suite | Exact Command Executed | Exit Code | Tests Passed | Tests Failed | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **1. P0/P1 Tests** | `python -m pytest tests/test_schema_contracts.py tests/test_policy_gate.py tests/test_task_planner.py tests/test_task_executor.py tests/test_compound_system.py tests/test_end_to_end_pipeline.py -v` | 0 | **55** | 0 | 100% PASS (1.80s) |
| **2. Security Tests** | `python -m pytest tests/test_prompt_injection.py tests/test_ssrf_advanced.py tests/test_url_validator.py tests/test_audit_privacy.py tests/test_audit_integrity.py tests/test_audit_ledger_adversarial.py -v` | 0 | **54** | 0 | 100% PASS (0.39s) |
| **3. Database Tests**| `python -m pytest tests/test_postgres_integration.py tests/test_repository_contract.py -v` | 0 | **11** | 0 | 100% PASS (7.88s) |
| **4. Vision & OCR Tests** | `python -m pytest tests/test_vision_extraction.py tests/test_vision_ingestion.py tests/test_ocr_harness.py tests/test_ocr_evaluation_workflow.py tests/test_ingestion_security_audit.py -v` | 0 | **59** | 0 | 100% PASS (2.07s) |
| **5. Full Pytest Suite** | `python -m pytest tests/ -q` | 0 | **258** | 0 | 100% PASS (12.45s) |
| **6. Reasoning Benchmark** | `python scripts/run_reasoning_benchmark.py --mode deterministic_offline` | 0 | **20** | 0 | 100% Task Success (0.28s) |
| **7. Enterprise Release Gate** | `python scripts/release_gate.py` | 0 | **Stages 1–5, 7 PASS** | **0** | **Stage 6 [BLOCKED] [NO_IMAGES]**; Final verdict: **`[CONDITIONAL]`** |

---

## 7. Prioritized Remediation Roadmap (P0 ➔ P4)

### Priority 0 (Critical)
- **Task P0-1: Implement Automated Database Backup & Recovery Script (`AUDIT-P0-01`)**
  - **Definition of Done (DoD):** Create `scripts/backup_db.py` executing `pg_dump` with timestamped, compressed outputs to a configurable directory, accompanied by a recovery verification test.
  - **Verification Method:** Execute backup on `terra_ai_test`, verify generated SQL dump integrity, and test restoration in isolated schema.

### Priority 1 (High)
- **Task P1-1: Add Persistent Storage Adapter to Audit Logger (`AUDIT-P1-01`)**
  - **Definition of Done (DoD):** Extend `PrivacyAuditLogger` to write entries to an append-only PostgreSQL `audit_ledger_entries` table or HMAC-sealed JSONL file on disk.
  - **Verification Method:** Restart Python interpreter, instantiate logger, and assert hash-chain continuity across reboots.
- **Task P1-2: Enforce Immutability & Overwrite Protection on Verified Evidence (`AUDIT-P1-02`)**
  - **Definition of Done (DoD):** Update `save_record()` SQL in `services/retrieval/repository_contract.py` to prevent overwriting records where `review_status = 'verified'`, raising an explicit error or creating an immutable revision.
  - **Verification Method:** Regression test asserting that attempting to overwrite a verified record fails closed.
- **Task P1-3: Pluggable LLM Provider Adapter (`AUDIT-P1-03`)**
  - **Definition of Done (DoD):** Implement an abstract LLM client adapter supporting Gemini / OpenAI with bounded retry and token budgeting.
  - **Verification Method:** Unit tests verifying JSON parsing, retry on failure, and schema validation.

### Priority 2 (Medium)
- **Task P2-1: Text-to-Vector Embedding Service (`AUDIT-P2-01`)**
  - **Definition of Done (DoD):** Provide an embedding service turning text chunks into 1536-dim vectors.
- **Task P2-2: Physical Packaging Photo Onboarding (`AUDIT-P2-02`)**
  - **Definition of Done (DoD):** Place 10–20 real photographs matching `manifest.json` in `tests/fixtures/images/` and execute `evaluate_ocr.py`.
- **Task P2-3: Alembic Database Migration Management (`AUDIT-P2-03`)**
  - **Definition of Done (DoD):** Initialize Alembic migration scripts to track schema history.

### Priority 3 (Low)
- **Task P3-1: HNSW Vector Index on `vector_embedding` (`AUDIT-P3-01`)**
  - **Definition of Done (DoD):** Add HNSW index DDL to `POSTGRES_PGVECTOR_DDL`.
- **Task P3-2: Dependencies Declaration in `pyproject.toml` (`AUDIT-P3-03`)**
  - **Definition of Done (DoD):** Add `psycopg[binary]` and `Pillow` to `pyproject.toml`.

### Priority 4 (Enhancement)
- **Task P4-1: REST API / FastAPI Interface (`AUDIT-P4-01`)**

---

## 8. Proposed First Remediation Step for User Approval

In strict accordance with audit rules, **no code modifications have been made during Phase 9A**.

### Recommended Action 1 (P0): Database Disaster Recovery & Backup Script
To eliminate the single critical point of data failure (**AUDIT-P0-01**), we recommend creating `scripts/backup_db.py`:
1. Uses `pg_dump` from PostgreSQL 18.
2. Supports backing up `terra_ai` and `terra_ai_test`.
3. Compresses dumps with SHA-256 checksums and automated rotation.
4. Includes safe restoration test script `scripts/restore_db.py`.
5. Zero impact on application code or test contracts.

*(Awaiting user review and authorization before proceeding).*

