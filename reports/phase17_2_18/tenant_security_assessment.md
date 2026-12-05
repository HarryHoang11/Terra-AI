# ADVERSARIAL TENANT SECURITY & ISOLATION ASSESSMENT — PHASE 17.2.18

**Project:** Terra AI / Terra Trace  
**Auditor:** Principal Security Auditor  
**Date:** 2026-11-22  
**Test Suite:** `tests/phase17_2_18/test_adversarial_tenant_security.py`

---

## 1. Scope & Security Objectives

Multi-tenant pharmaceutical supply chain tracking requires strict tenant isolation. In Phase 17.2.18, we conducted an adversarial security evaluation focusing on:
1. Unicode homoglyph injection attacks in tenant identifiers.
2. Vector embedding similarity leakage across tenant boundaries.
3. Cross-tenant mutation and deletion unauthorized access.
4. SQL injection attacks via lot and tenant input parameters.
5. Repository contract consistency (fail-closed semantics).

---

## 2. Adversarial Test Results

### Test 1: Unicode Homoglyph Attack (`test_unicode_homoglyph_tenant_isolation`)
- **Attack Vector:** An attacker registers `phаrmа_corp` using Cyrillic characters (`\u0430`) designed to visually spoof Latin `pharma_corp`.
- **Target:** Attempting to retrieve lot records belonging to `pharma_corp` while authenticated as `phаrmа_corp`.
- **Observed Behavior:** Repository enforces exact binary/byte-level string comparison. Query for `phаrmа_corp` returned 0 records belonging to `pharma_corp`. Cross-tenant data was completely isolated.
- **Result:** **PASS**.

### Test 2: Cross-Tenant Vector Similarity Search Isolation (`test_vector_similarity_tenant_leakage`)
- **Attack Vector:** Tenant B queries the vector retriever with an embedding identical to high-value proprietary pharmaceutical formulation events owned by Tenant A.
- **Target:** Vector HNSW nearest-neighbor index returning Tenant A's documents due to spatial proximity.
- **Observed Behavior:** The vector query applies mandatory SQL predicate `WHERE tenant_id = %s` prior to returning nearest neighbors. Tenant B received zero results from Tenant A's dataset.
- **Result:** **PASS**.

### Test 3: Cross-Tenant Unauthorized Deletion Attempt (`test_cross_tenant_deletion_protection`)
- **Attack Vector:** Tenant B attempts to delete or invalidate lot records created by Tenant A by directly specifying Tenant A's event IDs.
- **Target:** Bypassing tenant verification during record lifecycle changes.
- **Observed Behavior:** Repository mutation methods enforce dual-predicate matching (`WHERE id = %s AND tenant_id = %s`). Tenant B's deletion command updated 0 rows. Tenant A's data remained completely intact.
- **Result:** **PASS**.

### Test 4: SQL Injection via Tenant & Lot Parameters (`test_sql_injection_adversarial_parameters`)
- **Attack Vector:** Passing SQL payloads such as `' OR '1'='1` or `tenant_a' UNION SELECT * FROM lots --` into `tenant_id` and `lot_or_barcode`.
- **Target:** Forcing syntax leakage, table dump, or bypassing tenant isolation.
- **Observed Behavior:** All SQL queries utilize parameterized queries (`%s` placeholders via `psycopg`). The injection string was treated as a literal search term; 0 unexpected records returned, zero SQL syntax exceptions raised.
- **Result:** **PASS**.

---

## 3. Code Inspection Across Repositories

| Component | Tenant Filter Enforced | Parameterized SQL | Fail-Closed on None/Empty |
|---|---|---|---|
| `SupplyChainRepository` | Yes (`WHERE tenant_id = %s`) | Yes | Yes (raises `ValueError`) |
| `LotGenealogyStore` | Yes (`WHERE tenant_id = %s`) | Yes | Yes (raises `ValueError`) |
| `VectorRetriever` | Yes (`WHERE tenant_id = %s`) | Yes | Yes (raises `ValueError`) |
| `PostgresAuditBackend` | Yes (Ledger entry metadata) | Yes | Yes |
| `AdaptiveReasoningEngine` | Yes (Passed through pipeline) | N/A | Yes (Validation at boundary) |

---

## 4. Verdict: SECURE
Tenant isolation is robust, fail-closed, and immune to homoglyph spoofing and SQL injection attacks.
