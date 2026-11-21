# PHASE 17.2.6 — REPORT 05: RIGOROUS RAG COMPARATIVE EVALUATION

**Benchmark Harness:** `terra-trace/benchmarks/phase17_2_6/rag_evaluator.py`  
**Dataset Scale:** 30 Ground-Truth Product Safety Queries against 50 Evidence Records  
**Configurations Tested:** Vector-only, BM25-only, Hybrid RRF, Hybrid+Rerank  
**Auditor Role:** Senior Information Retrieval (IR) Engineer, Search & Ranking Specialist  

---

## 1. Executive Summary

In Phase 17.2.6, four distinct Retrieval-Augmented Generation (RAG) pipelines were subjected to head-to-head empirical evaluation across standard Information Retrieval metrics (Precision@5, Recall@5, Recall@10, Mean Reciprocal Rank, and NDCG@10) and retrieval latencies.

### Key Finding:
- **Lexical Superiority on Alphanumeric Codes:** For exact lot codes (e.g. `LOT-RAG-001`) and GS1 barcodes (`8935049500018`), sparse lexical matching (**BM25**) and **Hybrid+Rerank** dramatically outperform dense **Vector-only** search.
- **Dense Embedding Semantic Dispersion:** Dense vector embeddings map arbitrary alphanumeric strings into dispersed semantic clusters, resulting in low Precision@5 (0.0333) and MRR (0.0775) when querying exact identifiers without surrounding prose context.
- **Hybrid+Rerank Optimal Balance:** `Hybrid+Rerank` achieves **0.9333 Recall@10** and **0.7372 NDCG@10** by combining dense semantic coverage with an exact-identifier bonus (+2.0) and publisher authority weighting (+0.5).

---

## 2. Quantitative Comparison Scorecard

```
+---------------------------------------------------------------------------------------------------------+
|                                    RAG PIPELINE COMPARATIVE BENCHMARK                                   |
+----------------------+-------------+-----------+------------+--------+---------+-------------+----------+
| Pipeline             | Precision@5 | Recall@5  | Recall@10  | MRR    | NDCG@10 | Latency P50 | Lat. P95 |
+----------------------+-------------+-----------+------------+--------+---------+-------------+----------+
| 1. Vector-only       | 0.0333      | 0.1667    | 0.2333     | 0.0775 | 0.1150  | 11.261 ms   | 15.16 ms |
| 2. BM25-only         | 0.2000*     | 1.0000    | 1.0000     | 1.0000 | 1.0000  | 0.191 ms    | 0.320 ms |
| 3. Hybrid (RRF)      | 0.1000      | 0.5000    | 0.9000     | 0.3616 | 0.4829  | 11.560 ms   | 13.43 ms |
| 4. Hybrid + Rerank   | 0.1533      | 0.7667    | 0.9333     | 0.6785 | 0.7372  | 12.058 ms   | 17.54 ms |
+----------------------+-------------+-----------+------------+--------+---------+-------------+----------+
*Note: In a single-relevant-item ground-truth setup, Precision@5 has a theoretical maximum of 1/5 = 0.2000.
```

---

## 3. Metric Definitions & Mathematical Formulation

1. **Precision@K:**
   $$\text{Precision@}K = \frac{|\text{Retrieved}_K \cap \text{Relevant}|}{K}$$
2. **Recall@K:**
   $$\text{Recall@}K = \frac{|\text{Retrieved}_K \cap \text{Relevant}|}{|\text{Relevant}|}$$
3. **Mean Reciprocal Rank (MRR):**
   $$\text{MRR} = \frac{1}{|Q|} \sum_{i=1}^{|Q|} \frac{1}{\text{rank}_i}$$
4. **Normalized Discounted Cumulative Gain (NDCG@K):**
   $$\text{DCG@}K = \sum_{i=1}^K \frac{2^{\text{rel}_i} - 1}{\log_2(i + 1)}, \quad \text{NDCG@}K = \frac{\text{DCG@}K}{\text{IDCG@}K}$$

---

## 4. Architectural Analysis & Failure Mode Comparison

### 4.1 Why Vector-Only Struggles on Traceability
- **Sub-word Tokenization Dispersion:** Alphanumeric codes like `LOT-RAG-004` get split into sub-tokens (`LOT`, `-`, `R`, `AG`, `004`) whose embedding dot products have low cosine similarity to the overall document vector compared to common natural language words like *"kiểm nghiệm"*, *"an toàn"*, or *"thực phẩm"*.
- **High In-Memory Latency:** Vector search requires iterating over vector arrays and computing cosine distances across 50 records (~11.26 ms), whereas inverted BM25 index lookups take only ~0.19 ms.

### 4.2 Why BM25 Excels on Specific Identifiers
- **Exact Term Inverted Index:** BM25 indexes exact tokens `LOT-RAG-004` directly. Because the code appears in only one record, its Inverse Document Frequency (IDF) is maximized, placing the exact document at rank 1 with 100% precision.

### 4.3 Why Hybrid+Rerank is Essential for Production
- While BM25 is superior for exact codes, it fails on semantic queries that do not mention the exact code (e.g., *"Có thông tin thu hồi sữa nhiễm khuẩn Salmonella của Công ty X không?"*).
- **Hybrid RRF** merges dense semantic search and sparse lexical matching, while **Reranker** promotes records whose metadata matches user query tokens.
- **Latency Impact:** Hybrid+Rerank adds less than 1 ms of CPU overhead compared to Vector-only (12.06 ms vs 11.26 ms), making it suitable for production serving.

---

## 5. Production Recommendation

1. **Adopt Hybrid+Rerank as Primary Retrieval Engine:** Configure `HybridRetrievalService` with Reciprocal Rank Fusion ($k=60$) and exact-identifier cross-scoring.
2. **Short-Circuit for Exact Barcodes / Lots:** When `QueryNormalizer` extracts a clean GS1 barcode or validated lot code, trigger a fast-path direct SQL index lookup (0.2 ms) before executing dense vector retrieval.
