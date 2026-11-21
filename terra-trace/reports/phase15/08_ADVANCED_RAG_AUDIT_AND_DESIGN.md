# TASK E — ADVANCED RAG AUDIT & ARCHITECTURAL DESIGN
**System:** Terra Trace Compound AI System  
**Repository:** `D:\Terra_ai\terra-trace`  
**Phase:** 15 (AI Intelligence Evolution)  
**Date:** 2026-11-18  
**Auditor:** Principal RAG & Information Retrieval Architect  

---

## 1. AUDIT OF CURRENT RETRIEVAL SUBSYSTEM

### 1.1. Existing Implementations
1. **`InMemoryEvidenceRepository` (`services/retrieval/repository_contract.py`):**
   - The default retrieval backend in all test suites and mock environments.
   - Retrieval is implemented via Python string substring search:
     ```python
     return [rec for rec in self._records.values() if rec.lot_or_barcode.lower() in query.lower()]
     ```
   - **Limitations:** Zero semantic search, zero vector similarity, zero typo tolerance, and strict exact substring dependence.
2. **`SemanticRetrievalService` (`services/retrieval/semantic_retrieval.py`):**
   - Implements semantic vector retrieval using cosine similarity over local or remote embeddings.
   - Computes dot product over normalized float vectors.
3. **`PostgresEvidenceRepository` (`services/retrieval/postgres_repository.py`):**
   - Integrates with PostgreSQL and the `pgvector` extension.
   - Utilizes `HNSW` (Hierarchical Navigable Small World) index with cosine distance operator (`<=>`).
   - Default dimensionality: **768 dimensions** (compatible with models such as `nomic-embed-text` and `all-mpnet-base-v2`).

### 1.2. Baseline Retrieval Metrics (from Phase 12D Benchmark)
- **Mean Reciprocal Rank (MRR):** 0.88 (Clean queries with exact lot identifiers).
- **Recall@K (k=5):** 0.91 on single-domain regulatory recalls.
- **Critical Failure Mode:** Retrieval drops to **Recall@5 < 0.35** when user queries use non-exact natural language phrasing (e.g., *"Is Da Nang tap water contaminated with lead?"* vs cataloged record *"Quan Trắc Trạm Cấp Nước Sơn Trà: Chỉ số Pb"*).

### 1.3. Key Deficiencies Identified
- **No Document Chunking Pipeline:** Whole evidence records are serialized and embedded as a single monolithic JSON blob. Large regulatory documents (e.g., 50-page ministerial safety circulars) exceed embedding context windows or dilute specific toxicological parameters.
- **Absence of Reranker:** Top-$k$ candidates from vector search are passed directly to downstream modules without second-pass cross-attention scoring.
- **Lack of Multi-Domain Query Decomposition:** A single user query cannot retrieve across diverse schemas without manual user framing.

---

## 2. TARGET ADVANCED RAG ARCHITECTURE SPECIFICATION

```mermaid
flowchart TD
    RawQuery([Raw User Query]) --> QD[Query Decomposition & Expansion]
    QD -->|Dense Semantic Query| Dense[pgvector HNSW Dense Retrieval]
    QD -->|Sparse Lexical Query| Sparse[PostgreSQL tsvector BM25 Search]
    
    Dense --> Candidates[Candidate Pool: Top 50 Records]
    Sparse --> Candidates
    
    Candidates --> RRF[Reciprocal Rank Fusion - RRF]
    RRF --> Top20[Top 20 Fused Candidates]
    
    Top20 --> Rerank[Cross-Encoder Reranker\ne.g., bge-reranker-large]
    Rerank --> Top5[Top 5 High-Precision Passages]
    
    Top5 --> CC[Contextual Compression & Citation Anchor]
    CC --> Synthesizer[Grounded LLM Synthesizer]
    Synthesizer --> PolicyGate[PolicyGate Citation Verifier]
```

---

## 3. CORE SUBSYSTEM DESIGNS

### 3.1. Hybrid Retrieval: Dense (pgvector) + Sparse (BM25) with RRF
Neither dense nor sparse search alone is sufficient for regulatory safety:
- **BM25** is mandatory for exact chemical CAS numbers (`7439-92-1`), lot codes (`LOT-2026-X8`), and regulatory decree codes (`Nghị định 15/2018/NĐ-CP`).
- **Dense pgvector** is mandatory for conceptual questions (*"Can heavy metals in baby formula harm neurological development?"*).

We merge both streams using **Reciprocal Rank Fusion (RRF)**:
$$RRF(d) = \sum_{m \in \{dense, sparse\}} \frac{1}{k + \text{rank}_m(d)}, \quad \text{where } k = 60$$

### 3.2. Hierarchical & Scientific Table-Aware Chunking
Regulatory circulars and certificates of analysis contain tabular data that standard text chunkers destroy.
1. **Parent-Child Chunking:**
   - **Parent Chunk:** Full section / regulatory clause (1,000 tokens) providing broad context.
   - **Child Chunk:** Individual measurement / table row / limit clause (150 tokens) for dense embedding match.
   - When a child chunk matches, the parent chunk is retrieved into context.
2. **Markdown Table Normalization:**
   Convert regulatory limit tables into key-value sentence equivalents before embedding:
   *`"Substance: Lead (Pb) | Food Matrix: Infant Formula | Maximum Residue Limit: 0.02 mg/kg | Standard: QCVN 8-2:2011/BYT"`*

### 3.3. Cross-Encoder Reranking
Pass the top 20 candidates through a local cross-encoder model (e.g., `BAAI/bge-reranker-large` running on CPU/GPU via ONNX Runtime):
- Evaluates the query-passage pair simultaneously, capturing token-level interactions.
- Filters out false positives where embeddings were close in vector space but logically irrelevant.

### 3.4. Cryptographic Citation Verification & Non-Repudiation
To prevent LLM hallucination and ensure auditability:
1. Every evidence passage passed to the LLM is tagged with a markdown citation anchor: `[ref:EVID-UUID]`.
2. The synthesizer prompt mandates that every factual claim must end with `[ref:EVID-UUID]`.
3. `PolicyGateEngine` parses every citation tag and checks:
   - Does `EVID-UUID` exist in the retrieved candidate set?
   - Is `review_status == PUBLISHED`?
   - Does the cryptographic hash (`raw_artifact_hash`) match the tamper-evident audit ledger?
   If any citation is fabricated or unverified, the policy gate **fails closed**.
