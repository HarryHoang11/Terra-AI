# PHASE 17.2.9 — REPORT 08: REGULATORY & TEMPORAL REASONING

## 1. Problem Statement

Historical reasoning pipelines lacked dynamic timeline and regulatory authority awareness:
1. When multiple regulations or test reports existed for the same product, systems often picked whichever record was retrieved first by BM25 or vector search.
2. An expired regulation (e.g. from 2020) could be cited as current standard even when a newer decree (2025) had superseded it.
3. Manufacturer self-declarations were often given equal epistemic weight to government inspection and recall orders.

## 2. Dynamic Evaluation Logic in `AdaptiveReasoningEngine`

In Phase 17.2.9, `packages/orchestrator/adaptive_reasoning.py` was enhanced to perform dynamic temporal and authority evaluation:

### Temporal Ordering:
- Compares `published_at`, `valid_from`, and `valid_to` timestamps across records.
- If an older record's `valid_to` is prior to the query date, or if a newer record with later `published_at` exists for the same regulatory scope, the engine dynamically marks the older standard as `superseded` and promotes the newer standard as `active`.

### Authority Hierarchy Weighting:
The engine categorizes sources by jurisdictional authority:
1. **National Regulators (Weight: 1.0):**
   `Bộ Y Tế`, `Cục An toàn thực phẩm`, `Cục ATTP`, `FDA`, `Chi cục ATVSTP`, `Bộ NN&PTNT`, `Sở Y Tế`, `WHO`.
2. **Accredited Testing Laboratories (Weight: 0.85):**
   Certified third-party laboratories (ISO 17025 accredited).
3. **Manufacturer Internal Documents (Weight: 0.60):**
   Internal COAs, factory batch release sheets.
4. **Third-Party / Unverified Claims (Weight: 0.30):**
   Social media, unverified blogs, anonymous forums.

### Conflict Resolution Invariant:
When an official regulatory recall order conflicts with a manufacturer self-declaration:
- The regulatory recall order **strictly supersedes** the self-declaration.
- Epistemic status reflects the violation, a $-0.30$ contradiction penalty is deducted, and confidence is capped at $\le 0.45$.
- Grounded citations include the regulatory decree and cite the supersession rationale.

## 3. Test Verification Results

All tests in `tests/phase17_2_9/test_regulatory_temporal_reasoning.py` pass:
- `test_dynamic_temporal_supersession`: Newer 2025 standard dynamically supersedes expired 2022 standard based on datetime arithmetic.
- `test_authority_hierarchy_weighting`: Ministry inspection report correctly prioritized over third-party unverified claim.
