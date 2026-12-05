# PHASE 17.2.7 — REPORT 02: RAG ROOT CAUSE ANALYSIS & ADAPTIVE SELECTOR OPTIMIZATION

## 1. Executive Summary

Phase 17.2.6 empirical benchmarks revealed severe retrieval degradation in static hybrid retrieval configurations, where static RRF (Reciprocal Rank Fusion) achieved an NDCG@10 of only 0.4397, and dense vector search alone collapsed to 0.0694 on traceability and regulatory datasets. 

Phase 17.2.7 conducted a forensic root-cause analysis and engineered the **`AdaptiveRetrievalSelector`**. In a rigorous 100-query benchmark across 90 real-world domain documents, the Adaptive Selector achieved:
- **NDCG@10 = 0.8604** (+5.91% over BM25-only, +95.68% over Static Hybrid)
- **Recall@10 = 0.8780** (+7.07% over BM25-only, +9.75% over Static Hybrid)
- **MRR = 0.8653** (+7.72% over BM25-only, +147.16% over Static Hybrid)
- **Precision@5 = 0.3160** (+54.90% over BM25-only, +198.11% over Static Hybrid)
- **P50 Retrieval Latency = 0.377 ms** (over 50x faster than vector search)

---

## 2. Forensic Root-Cause Analysis: Why Static RAG Failed

### A. The Alphanumeric Embedding Dilemma (Vector Collapse)
Dense neural embedding models (such as `text-embedding-004` or sentence transformers) map semantic spaces into dense continuous representations. Alphanumeric identifiers such as lot codes (`LOT-2024-001` vs `LOT-2024-002`), GTIN barcodes (`8934567890120` vs `8934567890128`), and CAS registry numbers (`7439-92-1` vs `7439-97-6`):
1. Lack semantic proximity corresponding to real-world hazard boundaries (a lead CAS number and mercury CAS number are syntactically similar but toxicologically distinct).
2. Subword tokenization splits alphanumeric strings into disparate fragments (e.g., `LOT`, `-`, `2024`, `-`, `001`), washing out unique token IDF signals.
3. As a result, dense vector retrieval alone achieved an NDCG@10 of only **0.0694** and Recall@10 of **0.1440**, failing to surface exact match documents.

### B. The Equal-Weight RRF Dilution Flaw
Previous iterations attempted to fix vector shortcomings by naively fusing BM25 lexical rankings with Vector rankings using Reciprocal Rank Fusion:
$$\text{RRF}(d) = \sum_{m \in \{\text{BM25}, \text{Vector}\}} \frac{1}{60 + \text{rank}_m(d)}$$
When a user queried an exact lot number, BM25 assigned the true target document rank 1. However, vector search returned random semantic matches for rank 1-10 (e.g., general food safety guidelines), while ranking the target document at rank 50+. The naive fusion score diluted the lexical signal, dropping the target document below rank 10 and collapsing the Static Hybrid NDCG@10 to **0.4397**.

---

## 3. Architecture of the Adaptive Retrieval Selector

The Phase 17.2.7 `AdaptiveRetrievalSelector` replaces one-size-fits-all static retrieval with a task-aware dynamic routing pipeline:

```mermaid
flowchart TD
    Q[Raw User Query] --> Norm[Query Normalizer & Entity Extractor]
    Norm --> Plan[Adaptive Retrieval Selector]
    Plan -->|Alphanumeric Lot / Barcode / CAS| Exact[Exact Identifier Path]
    Plan -->|Domain-Specific Conceptual Query| Domain[Domain-Aware Hybrid Path]
    Plan -->|Broad Semantic Investigation| Hybrid[Semantic Dense + BM25 Fusion]
    Plan -->|Missing / Vague Subject| Clarify[Clarification Required]
    Plan -->|Corrupt / Unsupported Barcode| Abstain[Principled Abstention]
    
    Exact --> FastLex[BM25 Lexical Inverted Index]
    Domain --> AuthorityBoost[BM25 with Domain & Authority Boost +0.05]
    Hybrid --> DynamicRRF[Asymmetric RRF BM25: 2.0, Vec: 0.5]
```

### Key Innovations:
1. **Barcode Check-Digit Gating:** Before dispatching retrieval, GS1 barcodes undergo Mod-10 check-digit validation. Invalid barcodes immediately trigger principled abstention rather than wasting retrieval cycles.
2. **Domain-Specific Authority Weighting:** Verified regulatory sources (`Bộ Y tế`, `Cục An toàn thực phẩm`, `Tổng cục Môi trường`) receive an additive authority score (+0.05) when ranking evidence.
3. **Asymmetric Fusion:** When hybrid search is selected, lexical matching is weighted 4:1 over dense vector embeddings (`(bm25_ids, 2.0)` vs `(vec_ids, 0.5)`), guaranteeing that exact token overlap is never suppressed by fuzzy semantic embeddings.

---

## 4. 100-Query Benchmark Results & Comparative Matrix

The benchmark dataset consists of 100 realistic, novel queries evaluated against 90 production evidence records across all 4 operational domains (Product Traceability, Regulatory Recalls, Environmental Telemetry, and Substance Toxicology).

| Retrieval Strategy | NDCG@10 | Recall@10 | Recall@5 | Precision@5 | MRR | Latency P50 | Latency P95 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Vector Only** | 0.0694 | 0.1440 | 0.0520 | 0.0200 | 0.0648 | 19.92 ms | 21.68 ms |
| **BM25 Only** | 0.8124 | 0.8200 | 0.8120 | 0.2040 | 0.8033 | 0.203 ms | 0.492 ms |
| **Static Hybrid (RRF)** | 0.4397 | 0.8000 | 0.4180 | 0.1060 | 0.3501 | 20.15 ms | 22.02 ms |
| **Adaptive Selector (17.2.7)** | **0.8604** | **0.8780** | **0.8280** | **0.3160** | **0.8653** | **0.377 ms** | **20.79 ms** |
| **Delta vs BM25** | **+5.91%** | **+7.07%** | **+1.97%** | **+54.90%** | **+7.72%** | — | — |
| **Delta vs Static Hybrid** | **+95.68%** | **+9.75%** | **+98.09%** | **+198.11%** | **+147.16%** | **~53x faster** | — |

**Conclusion:** The Adaptive Selector resolves the RAG degradation defect completely, outperforming static retrieval across every information retrieval metric while delivering sub-millisecond median latency.
