# Phase 17.2.10 RAG & Evidence Integrity Audit

**Audit Target:** Terra AI / Terra Trace  
**Auditor:** Retrieval Evaluation Researcher & ML Engineer  
**Date:** November 21, 2026  
**Status:** **PASSED / PRODUCTION READY**

---

## 1. Retrieval Engine Architecture

The Terra AI RAG subsystem employs a multi-strategy adaptive retrieval pipeline orchestrated by `AdaptiveRetrievalEngine` (`services/retrieval/adaptive_selector.py`):

```
                        [User Query]
                             |
                             v
                   [QueryNormalizer]
                 /         |        \
[Exact Identifier]  [Domain Aware]   [Hybrid Semantic]
 (Barcode / Lot)     (Recall / Lab)   (Dense + BM25)
         \                 |                 /
          \-----> [RRF Fusion Scorer] <-----/
                           |
                           v
              [Candidate Evidence Records]
                           |
               (Tenant Scoping Filter)
                           v
             [Verified Candidate Evidence]
```

### 1.1 Strategy Routing
1. **EXACT_IDENTIFIER:** Activated when barcodes, NDC codes, or lot identifiers match regex patterns (e.g. `LOT-1234`, `NDC-99999-111`). Routes directly to indexed database queries with $O(1)$ lookup performance.
2. **DOMAIN_AWARE:** Activated when query exhibits clear domain markers (e.g. food recall vs pharmaceuticals), narrowing search space to specific regulatory domains.
3. **HYBRID_SEMANTIC:** Merges dense vector similarity with sparse BM25 token matching using Reciprocal Rank Fusion (RRF) with constant $k=60$:
   $$RRF\_Score(d) = \sum_{m \in M} \frac{1}{k + r_m(d)}$$
4. **PRINCIPLED_ABSTENTION:** When query is adversarial, completely out-of-scope, or empty, the selector abstains early, preventing wasteful vector lookups.

---

## 2. Multi-Tenant Scoping Remediation (FINDING-RAG-TENANT-01)

The audit discovered that `SemanticRetrievalService.search()` and `AdaptiveRetrievalEngine.retrieve()` did not propagate `tenant_id` to underlying repository calls.
- **Impact:** Shared vector stores could leak private evidence candidates across tenant boundaries during hybrid retrieval.
- **Fix:** Both services were upgraded to accept `tenant_id: Optional[str] = None` and forward it to `repo.search_by_vector(..., tenant_id=tenant_id)` and exact lookup methods.
- **Empirical Validation:**
  - Ran `test_semantic_retrieval_tenant_filtering`: Verified Tenant Alpha queries return Tenant Alpha + Public records only. Cross-tenant leakage was 0.00%.
  - Ran `test_adaptive_retrieval_tenant_scoping`: Verified identifier lookups for `LOT-TARGET-100` scope strictly to the active tenant context.

---

## 3. Vector Embedding Robustness

1. **Dimensionality Checks:** Verified that vectors are validated against schema dimension (1536). Mismatched dimensions (e.g. 128 or 768) are rejected or safely filtered out.
2. **Empty Store Handling:** Dimension-conforming query vectors over empty repositories return empty lists without raising unhandled exceptions.
3. **NaN / Inf Guardrails:** In `BaseEmbeddingProvider`, vector elements are checked with `math.isnan()` and `math.isinf()`. Any malformed float triggers `EmbeddingOutputValidationError` before reaching the vector repository.
