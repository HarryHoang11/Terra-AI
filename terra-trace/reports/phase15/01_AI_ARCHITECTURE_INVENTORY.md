# TERRA TRACE — PHASE 15: AI ARCHITECTURE INVENTORY
## Deliverable 01 — Complete AI Architecture Discovery & Component Classification

**Date:** 2026-11-18  
**Audit Team:** Principal AI Architect, Senior AI/ML Engineer, Independent Technical Auditor  
**Repository:** `D:\Terra_ai\terra-trace`  
**Git Baseline Commit:** `363e99b27102d5a142a8241d2dc8033d59778b60`  
**Branch:** `master`  

---

## 1. Executive Summary

Phase 15 shifts engineering priority from cryptographic security hardening to genuine AI capability, reasoning, multi-agent collaboration, scientific data intelligence, and empirical evaluation.
A thorough inspection of all source code in `packages/`, `services/`, `scripts/`, `benchmarks/`, and `tests/` was conducted to establish the true reality of Terra Trace's current AI capabilities.

### Key Inventory Findings
1. **Pervasive Rule-Based Automation vs. Genuine AI:** Most components advertised as "Reasoning Engine", "Router", "Multi-Domain Intelligence", and "Verifier" are in fact **100% deterministic rule-based Python algorithms**, regex pattern matchers, or mathematical formula implementations (e.g. WHO/EPA exposure equations).
2. **Absence of Autonomous Multi-Agent Framework:** There are **zero** actual agent classes, autonomous agent loops, or agent-to-agent communication protocols. The four intelligence domains (Product, Environmental, Substance, Health) exist only as Enum identifiers (`DomainID`) and deterministic domain adapters querying an evidence table.
3. **Pluggable LLM/Embedding Provider Layer:** A robust, typed LLM and embedding adapter framework exists (`packages/providers/llm.py` and `embedding.py`), with adapters for Google Gemini REST, OpenAI-compatible REST, offline mocks, and deterministic fallbacks. However, by default, the system operates in offline/mock/fallback mode unless external API keys are injected.
4. **pgvector Storage vs. Naive In-Memory Cosine Math:** PostgreSQL 18.6 with pgvector 0.5.1 is integrated via `PostgresEvidenceRepository`. However, when offline or in default unit tests, semantic search falls back to brute-force NumPy/Python loop cosine similarity.
5. **Zero Long-Term Memory / Conversational Context:** Terra Trace is strictly stateless. There is no conversation session management, no message history store, and no cross-turn memory. Context exists only ephemerally within a single DAG task execution.
6. **No Knowledge Graph:** There is no graph database (Neo4j, NetworkX graph storage, triple store) or graph query language (Cypher, SPARQL). Relationships exist only as isolated records in a Pydantic model (`EvidenceRelationship`).

---

## 2. Component Classification Scheme

Every component is classified using the mandatory standard:
- **REAL:** Fully implemented and operational in code.
- **PARTIAL:** Implemented but incomplete, missing critical features, or bounded.
- **MOCK:** Simulated integration or canned responses for testing.
- **RULE-BASED:** Deterministic logic, heuristic formulas, or regex; not a trained/probabilistic AI model.
- **PLACEHOLDER:** Interface stub or unfinished skeleton.
- **MISSING:** Not implemented at all.
- **UNVERIFIED:** Cannot establish functionality due to missing external dependencies or credentials.

---

## 3. Comprehensive AI Component Inventory Table

| Component Area | File Path | Main Class / Function | Responsibility | Input / Output | Implementation Status | Test Coverage | Integration Status | Known Limitations |
|---|---|---|---|---|---|---|---|---|
| **1. Master Orchestrator** | `packages/orchestrator/compound_system.py` | `CompoundAISystem` | Master orchestrator coordinating routing, planning, DAG execution, and dual publishing | Input: `RouterInputEnvelope`<br>Output: `CompoundSystemResponse` | **REAL** (Orchestration)<br>**RULE-BASED** (Default routing/synthesis) | 95% (`test_compound_system.py`) | Integrated with Planner, Executor, Publisher | Defaults to deterministic heuristics; LLM mode requires explicit opt-in |
| **2. LLM Provider Framework** | `packages/providers/llm.py` | `BaseLLMProvider`, `get_llm_provider` | Pluggable LLM abstraction with retries, exponential backoff, and secret scrubbing | Input: `LLMRequest`<br>Output: `LLMResponse` | **REAL** | 98% (`test_llm_provider_adapter.py`) | Fully integrated into Planner, Executor, SafeLLMParser | Standard library `requests` used; streaming not supported |
| **3. Concrete LLM Adapters** | `packages/providers/llm.py` | `GeminiRESTProvider`, `OpenAICompatibleProvider`, `MockLLMProvider`, `DeterministicFallbackProvider` | Low-level REST adapters for Google AI Studio, OpenAI/Ollama, Mock, and Fallback | Input: `LLMRequest`<br>Output: `LLMResponse` | **REAL** (Mock, Fallback)<br>**UNVERIFIED / MOCK** (Gemini, OpenAI live without API keys) | 98% (`test_llm_provider_adapter.py`) | Selectable via `TERRA_LLM_PROVIDER` | Live API calls require external network credentials |
| **4. Embedding Framework** | `packages/providers/embedding.py` | `BaseEmbeddingProvider`, `get_embedding_provider` | Pluggable vector embedding generation with dimension validation (1536-d) | Input: `EmbeddingInput`<br>Output: `EmbeddingVector` | **REAL** | 96% (`test_embedding_service.py`) | Integrated with `SemanticRetrievalService` | Defaults to deterministic hash-seeded vector in mock mode |
| **5. Model Configuration** | `packages/schemas/llm.py`, `packages/schemas/embedding.py` | `LLMGenerationParams`, `LLMRequest` | Data schemas for temperature, top_p, stop sequences, max tokens, response format | Pydantic contracts | **REAL** | 100% | Used across providers | No YAML/JSON external dynamic model configuration registry |
| **6. Agent Classes & Interfaces** | `packages/schemas/domain.py` (Docstrings only) | *None* | Autonomous domain agents | N/A | **MISSING** | 0% | No autonomous agent classes exist | "Agents" in documentation are actually deterministic tool adapters |
| **7. Intent & Route Classifier** | `packages/orchestrator/compound_system.py`<br>`packages/schemas/cross_domain_router.py` | `_default_classify_route`<br>`llm_classify_route`<br>`CrossDomainRouter` | Classifies user intent, risk level, route type, and required tools | Input: `RouterInputEnvelope`<br>Output: `RouterDecision` / `CrossDomainRouterDecision` | **RULE-BASED** (Default)<br>**PARTIAL** (LLM Router) | 92% (`test_router.py`, `test_phase12d_benchmark.py`) | Master entry point for Compound System | Default router uses regex keyword lists; easily bypassed by rephrasing |
| **8. Task Planner** | `packages/orchestrator/planner.py` | `TaskPlanner` | Generates dependency-aware DAG task plan with cycle prevention | Input: `RouterDecision`<br>Output: `TaskPlan` | **RULE-BASED** (Default)<br>**PARTIAL** (LLM Planner) | 94% (`test_task_planner.py`, `test_adaptive_replanning.py`) | Feeds directly into `TaskExecutionEngine` | Deterministic template templates fixed step graphs (e.g. 1a, 1b -> 2 -> 3) |
| **9. DAG Task Executor** | `packages/orchestrator/executor.py` | `TaskExecutionEngine` | Executes DAG steps concurrently with dependency tracking, retries, and cascading block | Input: `TaskPlan`<br>Output: `TaskPlan` (Executed) | **REAL** | 97% (`test_task_executor.py`, `test_concurrent_executor.py`) | Manages `ToolRegistry`, audit logging, replanning | Single-node thread pool (`max_workers=4`); no distributed task queue |
| **10. Failure Classifier & Replanner** | `packages/orchestrator/failure_classifier.py`<br>`packages/orchestrator/replanner.py` | `FailureClassifier`, `AdaptiveReplanner` | Classifies step errors (transient, timeout, empty, invalid) and rewires DAG dynamically | Input: Failed Step<br>Output: Replacement Steps | **REAL** (Execution)<br>**RULE-BASED** (Decision logic) | 93% (`test_adaptive_replanning.py`) | Hooked into `TaskExecutionEngine` loop | Maximum 2 replans; rule-based replacement tool mapping |
| **11. Policy Gate (Tier 1 Verifier)** | `services/verifier/policy_gate.py` | `PolicyGateEngine` | Independent deterministic policy validation against candidate claims, citations, lot match | Input: `GroundedAnswer`<br>Output: `VerificationResult` | **RULE-BASED** | 98% (`test_policy_gate.py`, `test_phase11c_benchmark.py`) | Mandatory gate before publishing answer | Hardcoded string heuristics; does not perform semantic entailment |
| **12. Independent Verifier (Tier 2)** | `services/verifier/independent_verifier.py` | `IndependentVerifier` | Dual verification validating claim support, evidence relevance, and source provenance | Input: `GroundedAnswer`, Evidence<br>Output: `IndependentVerificationReport` | **RULE-BASED** (Code-level)<br>**PLACEHOLDER** (LLM Verifier) | 96% (`test_dual_verification.py`, `test_phase12e2_verifier_matrix.py`) | Publisher requirement for answer clearance | Code-level verifier uses token overlap; prompt file `verifier.v1.txt` is rarely invoked |
| **13. Hybrid Evidence Retrieval** | `services/retrieval/hybrid_retrieval.py` | `HybridRetrievalPipeline`, Domain Adapters | Multi-domain evidence retrieval across Product, Health, Environment, Substance | Input: `HybridRetrievalRequest`<br>Output: `HybridRetrievalResult` | **PARTIAL** | 90% (`test_retrieval_evaluation.py`, `test_phase12d_benchmark.py`) | Powers `HybridRetrievalTool` | Lexical search is naive substring matching; no BM25, no reciprocal rank fusion |
| **14. Semantic Vector Search** | `services/retrieval/semantic_retrieval.py` | `SemanticRetrievalService` | Vector indexing and nearest-neighbor search | Input: Query string<br>Output: `List[SemanticSearchResult]` | **REAL** | 95% (`test_embedding_service.py`, `test_postgres_integration.py`) | Bridges embedding provider and repository | Live pgvector verified in test; in-memory fallback uses $O(N)$ dot products |
| **15. Reranking & Query Expansion** | N/A | *None* | Reranking candidate documents using Cross-Encoders or query reformulation | N/A | **MISSING** | 0% | None | No reranker (Cohere, BGE-Reranker, CrossEncoder) implemented |
| **16. Knowledge Graph** | N/A | *None* | Entity graph storage, relationship traversal, Cypher/SPARQL queries | N/A | **MISSING** | 0% | None | Only disconnected schema model `EvidenceRelationship` exists |
| **17. OCR Inspection Engine** | `services/vision/extraction.py`<br>`services/vision/ocr_harness.py` | `VisionExtractionService`, `TesseractOCREngine`, `MockOCREngine` | Packaging label text extraction, diacritics, table parsing, CER/WER evaluation | Input: Image bytes<br>Output: `OCRExtractionResult` | **REAL** (Tesseract wrapper)<br>**MOCK** (MockOCREngine) | 95% (`test_ocr_harness.py`, `test_vision_extraction.py`) | Powers `OCRInspectionTool` | Tesseract accuracy degrades on curved/reflective packaging; no multimodal VLM |
| **18. Safe Tool Calling Registry** | `packages/orchestrator/tools.py` | `ToolRegistry`, 8 Safe Tools | Hardened, allowlist-only tool dispatch with Pydantic argument validation | Input: tool name, dict<br>Output: `ToolResult` | **REAL** | 98% (`test_task_executor.py`) | Integrated with `TaskExecutionEngine` | Strict allowlist prevents arbitrary code execution; 8 tools supported |
| **19. Multi-Evidence Reasoning Engine** | `services/reasoning/engine.py` | `CrossDomainReasoningEngine` | Correlates cross-domain evidence, detects conflicts, evaluates uncertainty | Input: `UnifiedEvidenceRecord` list<br>Output: `CrossDomainAssessment` | **RULE-BASED** | 96% (`test_phase12c_reasoning_benchmark.py`) | Powers `CrossDomainReasoningTool` | Heuristic matching (haversine, 7-day window); no probabilistic graph inference |
| **20. Scientific Exposure & Risk Engine** | `services/exposure/engine.py`<br>`services/exposure/risk_engine.py` | `ExposureAssessmentEngine`, `RiskAssessmentEngine` | Scientific toxicological exposure and Hazard Quotient / cancer risk calculations | Input: `ExposureScenario`<br>Output: `ExposureAssessment` | **REAL** (Scientific Math)<br>**RULE-BASED** (Formulas) | 97% (`test_phase12e_exposure_assessment.py`, `test_phase12e1_scientific_validation.py`) | Powers `ExposureAssessmentTool`, `RiskAssessmentTool` | Mathematical formulas (EPA/WHO standard); not an ML/AI model |
| **21. Memory & Conversation Context** | N/A | *None* | Multi-turn conversational memory, session management, context summarization | N/A | **MISSING** | 0% | None | System is purely single-turn stateless; context exists only within single DAG |
| **22. Prompt Registry** | `packages/prompts/registry.py` | `PromptRegistry` | Manages versioned prompt templates (`router.v1.txt`, `grounded_synthesizer.v1.txt`, `verifier.v1.txt`, `ocr_extractor.v1.txt`) | Input: Template name<br>Output: Prompt text | **REAL** | 100% (`test_prompt_registry.py`) | Loaded by LLM router, synthesizer, verifier | Static text files; no dynamic prompt optimization (DSPy, Few-Shot selection) |
| **23. Audit Ledger & Tracing** | `packages/audit/privacy_logger.py` | `PrivacyAuditLogger` | Tamper-evident cryptographic SHA-256 hash chaining of pipeline execution events | Input: Event type, payload<br>Output: Audit entry | **REAL** | 98% (`test_audit_integrity.py`, `test_audit_ledger_adversarial.py`) | Hooked into all orchestrator lifecycle hooks | Cryptographic hash chaining; not OpenTelemetry/distributed tracing |
| **24. Benchmarking & Evaluation** | `benchmarks/reasoning/runner.py`<br>`scripts/run_*_benchmark.py` | Benchmark runners | Automated evaluation of reasoning, verification, cross-domain, exposure, and OCR | Input: Case JSON<br>Output: Quantitative Metrics | **REAL** | 95% | 92 scenarios verified in Phase 14.3 | Benchmarks evaluate deterministic mock assertions rather than LLM reasoning quality |

---

## 4. Key Architectural Insights & Critical Gaps

1. **The "Reasoning" Illusion:**
   The current system achieves 100% pass rates on benchmarks because both the system under test and the benchmark assertions are **hardcoded deterministic rules**. For example, `CrossDomainReasoningEngine` does not "reason" via an LLM; it checks if two records have identical substance strings and flags a conflict if values differ.
2. **The "Agent" Illusion:**
   Terra Trace has no agents. It has a DAG task execution engine that executes tools in a fixed sequence. A true agent has autonomous decision loops, goal decomposition, reflective self-correction, and tool selection capabilities.
3. **The "RAG" Bottleneck:**
   Retrieval is limited to exact identifier matches and naive substring searches. Real-world user queries ("Is the milk powder recalled in Da Nang safe for my toddler?") cannot be answered without semantic search, query decomposition, reranking, and cross-domain knowledge graph traversal.
4. **The "Memory" Void:**
   Users cannot have a coherent dialogue. Every request starts from scratch. If a user provides an image and then asks "What about its sugar content?", the second query fails because the previous OCR extraction is forgotten.
