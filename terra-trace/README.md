# Terra AI (terra-trace)

Multi-tiered AI Orchestration, Grounded Ingestion, and Verification System for Product Safety, Recalls, Material Recognition, and Environmental Monitoring.

## Architectural Governance Checklist

- [x] **Bốn file prompt có version và được quản lý trong repository** (`packages/prompts/registry.py`)
- [x] **Pydantic schemas khớp với hợp đồng JSON đầu vào/đầu ra** (`packages/schemas/`)
- [x] **Có test chống prompt injection cho mọi tầng nhận dữ liệu không đáng tin cậy** (`tests/test_prompt_injection.py`)
- [x] **Có test lot/barcode mismatch, nguồn stale và citation giả** (`tests/test_audit_integrity.py`)
- [x] **Policy gate chạy độc lập với quyết định của LLM** (`services/verifier/policy_gate.py`)
- [x] **Có benchmark baseline và điều kiện rollback** (`training/evaluation/benchmark_runner.py`)
- [x] **Có log kiểm toán nhưng không lưu PII không cần thiết** (`packages/audit/privacy_logger.py`)

## Directory Structure

```text
terra-trace/
├── packages/
│   ├── schemas/              # Pydantic V2 JSON Schema contracts
│   │   ├── router.py         # RouterDecision, RouterInputEnvelope
│   │   ├── extraction.py     # OCRExtractionResult, ExtractionField
│   │   ├── answer.py         # GroundedAnswer, GroundedCitation
│   │   ├── verification.py   # VerificationResult, IssueCode
│   │   └── evidence.py       # EvidenceRecord, GeoPoint
│   ├── prompts/              # Versioning & cryptographic registry
│   │   └── registry.py       # PromptRegistry, SHA-256 validation
│   └── audit/                # Privacy-preserving audit logging
│       └── privacy_logger.py # PII sanitization (Phone, Email, CCCD, Cards)
├── services/
│   ├── ai-orchestrator/prompts/router.v1.txt
│   ├── vision/prompts/ocr_extractor.v1.txt
│   ├── retrieval/prompts/grounded_synthesizer.v1.txt
│   └── verifier/
│       ├── prompts/verifier.v1.txt
│       └── policy_gate.py    # Deterministic code-level policy gate
├── training/
│   └── evaluation/
│       └── benchmark_runner.py # Pareto baselines & automated rollback
├── tests/
│   ├── prompts/              # Component-level prompt & schema tests
│   ├── test_prompt_registry.py
│   ├── test_schema_contracts.py
│   ├── test_prompt_injection.py
│   ├── test_audit_integrity.py
│   ├── test_policy_gate.py
│   ├── test_benchmark_baseline.py
│   └── test_audit_privacy.py
└── docs/
    └── ai/prompt-evaluation.md
```

## Running Tests

From `d:\Terra_ai` or `d:\Terra_ai\terra-trace`:

```bash
pytest -v
```
