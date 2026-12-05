# TASK J — TARGET AI ARCHITECTURE BLUEPRINT
**System:** Terra Trace Compound AI System  
**Document:** Enterprise Target AI Architecture Specification  
**Phase:** 15 (AI Intelligence Evolution)  
**Date:** 2026-11-18  
**Author:** Principal AI Systems Architect & Enterprise Solutions Team  

---

## 1. END-TO-END TARGET SYSTEM ARCHITECTURE

The target architecture synthesizes the verified cryptographic security and audit invariants of Phases 12–14 with a state-of-the-art collaborative Multi-Agent AI Core:

```mermaid
flowchart TD
    User([User / Mobile Client / Partner API]) --> APIGW[API Gateway / Auth0 & IAM]
    
    subgraph SecurityShield [Enterprise Security & Privacy Boundary]
        APIGW --> URLGuard[SecureURLValidator SSRF Guard]
        URLGuard --> TenantGuard[CrossDomainAccessGuard Tenant Isolation]
        TenantGuard --> PromptGuard[Semantic Guardrails & Injection Filter]
    end
    
    PromptGuard --> MemLayer[(Session & Working Memory\nRedis + Encrypted PostgreSQL)]
    
    subgraph MultiAgentCore [Collaborative Multi-Agent Intelligence Core]
        MemLayer --> Supervisor[Supervisor & Orchestrator Agent]
        
        Supervisor -->|Decompose & Delegate| PIA[Product Intelligence Agent\n- GTIN / Barcode Verification\n- Recall History Tracking]
        Supervisor -->|Spatial & Temporal Query| EIA[Environmental Intelligence Agent\n- GIS Kriging Interpolation\n- Monitoring Station Telemetry]
        Supervisor -->|Toxicology & Exposure| SIA[Substance Intelligence Agent\n- ADI / RfD Reference Ingestion\n- EPA Chronic Dose Modeling]
        Supervisor -->|Epidemiological Context| HIA[Health Intelligence Agent\n- Population Sensitivity Scoring\n- Strict Anti-Diagnosis Boundary]
        
        PIA <-->|Peer Message Bus| SIA
        EIA <-->|Peer Message Bus| SIA
        SIA <-->|Peer Message Bus| HIA
    end
    
    subgraph HybridKnowledgeBase [Unified Hybrid Knowledge Subsystem]
        PIA & EIA & SIA & HIA --> HybridRAG[Hybrid RAG Engine]
        HybridRAG --> PGVector[(PostgreSQL + pgvector\nDense Semantic Embeddings)]
        HybridRAG --> BM25[(PostgreSQL tsvector\nSparse BM25 Keyword Search)]
        HybridRAG --> AGE[(PostgreSQL + Apache AGE\n12-Entity Scientific Knowledge Graph)]
        HybridRAG --> CrossEncoder[Cross-Encoder Reranker BGE-Large]
    end
    
    subgraph LLMGateway [Model Routing & LLM Gateway]
        Supervisor & PIA & EIA & SIA & HIA --> Router[Dynamic Model Router]
        Router -->|Tier 1 Fast <250ms| FastLLM[Fast Model: Gemini 2.0 Flash / Haiku]
        Router -->|Tier 2 Deep Reasoning| DeepLLM[Reasoning Model: Claude 3.7 / o3-mini]
        Router -->|Tier 3 Vision| VLM[Vision Model: Gemini Flash Vision]
        Router -->|Circuit Breaker Fallback| LocalRules[Deterministic Rule Engine]
    end
    
    subgraph VerificationRail [Non-Bypassable Verification & Audit Rails]
        Supervisor -->|Draft Response| PolicyGate[PolicyGateEngine Independent Verifier]
        PolicyGate -->|Citation Grounding Check| SignedEvidence[(Persistent Audit Ledger\nAES-256-GCM + KMS KEK/DEK)]
        PolicyGate -->|Medical Safety Validation| DisclaimerInjector[AIMedicalDisclaimerEnforcer]
        DisclaimerInjector --> ValidatedResponse([Cryptographically Verified Response])
        PolicyGate -->|Grounding / Policy Failure| FailClosed([Safe Fail-Closed Response])
    end
```

---

## 2. SUBSYSTEM SPECIFICATIONS

### 2.1. Ingestion & Multi-Modal Processing
- **Vision Pipeline:** Upgraded from rigid regex heuristics to a hybrid Vision-Language Model (VLM) + Tesseract OCR pipeline.
- **Normalization:** Automatically standardizes date formats (`YYYY-MM-DD`), volume/mass units (`mg/L`, `mg/kg`, `ug/m3`), and extracts tabular ingredient lists into structured JSON.

### 2.2. Hybrid Knowledge Representation
- **Relational Storage:** PostgreSQL 18.6 for structured tables (`evidence_records`, `products`, `substances`).
- **Dense Vector Embeddings:** `pgvector` HNSW cosine distance index (768 dimensions) for semantic retrieval.
- **Sparse Full-Text Index:** PostgreSQL `tsvector` with GIN indexing for exact lot numbers, barcodes, and CAS chemical numbers.
- **Scientific Knowledge Graph:** Integrated via **Apache AGE**, modeling 12 entity types (Product, Batch, Facility, Ingredient, Substance, Standard, Pathway, Endpoint, Population, Region, Station, Observation) and 9 relationships.

### 2.3. Multi-Agent Orchestration & Collaboration
- **Supervisor-Worker Pattern:** Supervisor agent decomposes incoming queries, coordinates task assignments, and aggregates domain findings.
- **Peer Dialogue Bus:** Agents communicate using strongly-typed `AgentMessageEnvelope` structures with correlation IDs and confidence metrics.
- **Arbitration Protocol:** Discrepancies between agent findings are resolved using authoritative source hierarchies (Regulatory Lab COA > Station Telemetry > Manufacturer Self-Declaration).

### 2.4. Reasoning & Scientific Intelligence
- **Exposure Modeling:** Extends EPA/WHO chronic intake formulas to support multi-route aggregate exposure (oral + inhalation + dermal).
- **Uncertainty Quantification:** Replaces discrete tiers with Monte Carlo probabilistic sampling generating 5th, 50th, and 95th percentile hazard quotients.
- **Epistemic Invariant:** Strict separation between spatial/temporal correlation and medical causality.

### 2.5. Memory & Context Subsystem
- **Working Memory:** Local in-process memory for active DAG execution.
- **Session Memory:** Redis-backed conversational state with a 30-minute sliding window and recursive context compaction.
- **Multi-Tenant Isolation:** Cryptographically salted keys (`HMAC-SHA256(tenant_id || user_id, session_id)`) ensuring zero cross-tenant leakage.

### 2.6. Security, Verification & Cryptographic Provenance
- **KMS / HSM Envelope Encryption:** Inherits Phase 14 AES-256-GCM DEK/KEK architecture for all encrypted evidence tables and audit ledgers.
- **Policy Gate:** Independent verifier validates that every declarative claim is anchored to a published `EvidenceRecord` ID.
- **SSRF & Network Boundary:** `SecureURLValidator` strictly blocks loopback, private, and cloud metadata IP ranges.

---

## 3. NON-FUNCTIONAL REQUIREMENTS & SERVICE LEVEL OBJECTIVES (SLOs)

| Dimension | Target Specification | Enforcement Mechanism |
|:---|:---|:---|
| **Simple Query Latency** | **P50 < 800 ms, P95 < 2,000 ms** | Fast Model (Tier 1) + Redis Session Cache |
| **Complex Multi-Agent Latency** | **P50 < 2,500 ms, P95 < 6,000 ms** | Parallel Fan-Out Execution + Streaming |
| **Throughput Capacity** | **$\ge 50$ queries/second** | Asyncio Task Engine + Connection Pooling |
| **System Availability** | **99.9% Uptime** | Multi-Cloud LLM Fallback + Circuit Breaker |
| **Average Query Cost** | **$ < \$0.008\text{ USD}$ per query** | Local Reranking + Aggressive Context Compaction |
| **Hallucination Rate** | **Strictly 0.0%** | Non-bypassable `PolicyGateEngine` Verification |

---

## 4. ARCHITECTURAL INVARIANTS PRESERVED FROM PHASES 12–14

The following enterprise invariants are strictly protected and cannot be circumvented by any AI capability:
1. **The Fail-Closed Invariant:** If any policy gate, access check, or cryptographic verification fails, the system must abort safely and return a sanitized advisory.
2. **The Independent Verifier Invariant:** Model generation and answer verification must execute as decoupled processes; an LLM cannot verify its own output.
3. **The Cryptographic Provenance Invariant:** Every evidence record must maintain an immutable SHA-256 hash linked to an append-only audit ledger.
4. **The Patient Privacy Invariant:** Clinical health domain records strictly require `requester_user_id == record.user_id` enforced by `CrossDomainAccessGuard`.
5. **The Clinical Boundary Invariant:** Prohibits diagnostic claims, medical prescriptions, and causal health guarantees.
