# Phase 17.2.9 — Contract Compatibility & Architectural Audit

**Auditor:** Independent QA & Senior Python Architect  
**Target:** `EvidenceRepositoryContract`, `InMemoryEvidenceRepository`, `PostgresEvidenceRepository`

---

## 1. Abstract Base Contract Analysis (`EvidenceRepositoryContract`)

`EvidenceRepositoryContract` defines the formal read and retrieval contract consumed by `AdaptiveReasoningEngine` and `AdaptiveEvidenceSelector`.

### 1.1 Method Signatures and Parameter Compatibility

| Method | Declared Signature | Default Implementations | Subclass Status |
| :--- | :--- | :--- | :--- |
| `get_by_id` | `(self, evidence_id: str, tenant_id: Optional[str] = None) -> Optional[EvidenceRecord]` | Raises `NotImplementedError` | Implemented in `InMemory`, `Postgres`, and all Mock/Benchmark classes |
| `get_evidence_by_id` | `(self, evidence_id: str, tenant_id: Optional[str] = None) -> Optional[EvidenceRecord]` | Dispatches to `self.get_by_id(...)` | Inherited cleanly |
| `list_all` | `(self, tenant_id: Optional[str] = None, limit: int = 1000) -> List[EvidenceRecord]` | Raises `NotImplementedError` | Implemented in `InMemory`, `Postgres`, and all Mock/Benchmark classes |
| `search_evidence` | `(self, query: str, domains: Optional[List[Any]] = None, limit: int = 10, tenant_id: Optional[str] = None) -> List[EvidenceRecord]` | Full text search filter over `self.list_all()` | Inherited by `InMemory`; overridden with vector search in `Postgres` |
| `get_evidence_for_domain`| `(self, domain: Any, substance_id: Optional[str] = None, lot_number: Optional[str] = None, gtin: Optional[str] = None, limit: int = 10, tenant_id: Optional[str] = None) -> List[EvidenceRecord]` | Domain taxonomy & barcode/lot filter over `self.list_all()` | Inherited cleanly |

### 1.2 Audit of `get()` and `_store` Historical Reflection

- **Historical Code Smell**: Previous implementations inspected `hasattr(self, "get")` and `hasattr(self, "_store")` inside the base class.
- **Architectural Risk**:
  1. No repository class in Terra Trace defines a public `.get()` method (the standard is `get_by_id`). Probing for `get` was fragile monkey-patching.
  2. Probing for `_store` assumed an in-memory dictionary backing on arbitrary subclasses, violating encapsulation.
- **Remediation**: Removed dynamic attribute reflection. Base methods now raise explicit `NotImplementedError(f"{self.__class__.__name__} does not implement ...")`. Subclasses that fail to provide an implementation fail fast with clear diagnostic traces rather than returning empty results.

---

## 2. Parity Between `InMemoryEvidenceRepository` and `PostgresEvidenceRepository`

All public persistence, retrieval, lifecycle, and vector search methods are now 100% aligned:

```
Method                   InMemoryEvidenceRepository          PostgresEvidenceRepository          Parity
-------------------------------------------------------------------------------------------------------
get_by_id                (id, tenant_id=None)                (id, tenant_id=None)                IDENTICAL
get_evidence_by_id       (id, tenant_id=None)                (id, tenant_id=None)                IDENTICAL
get_records_by_ids       (ids, tenant_id=None)               (ids, tenant_id=None)               IDENTICAL
list_all                 (tenant_id=None, limit=1000)        (tenant_id=None, limit=1000)        IDENTICAL
find_by_lot_or_barcode   (lot_or_barcode, tenant_id=None)    (lot_or_barcode, tenant_id=None)    IDENTICAL
find_by_entity_id        (entity_id, tenant_id=None)         (entity_id, tenant_id=None)         IDENTICAL
search_by_vector         (embedding, top_k=5, tenant_id=None)(embedding, top_k=5, tenant_id=None)IDENTICAL
vector_search            (embedding, limit=5, tenant_id=None)(embedding, limit=5, tenant_id=None)IDENTICAL
save                     (record, embedding=None, allow=F)   (record, embedding=None, allow=F)   IDENTICAL
update_review_status     (id, new_status, note=None)         (id, new_status, note=None)         IDENTICAL
delete                   (id, tenant_id=None)                (id, tenant_id=None)                IDENTICAL
close                    () -> None                          () -> None                          IDENTICAL
```

---

## 3. Subclass Compatibility Verification

The following hermetic test and benchmark subclasses inherit from `EvidenceRepositoryContract` and were verified:
1. `BenchmarkRepository` (`benchmarks/phase17_2_5/runner.py`) — Implements `get_by_id`, `list_all`, `get_evidence_for_domain`.
2. `Benchmark200Repository` (`benchmarks/phase17_2_6/runner_200.py`) — Implements `get_by_id`, `list_all`, `get_evidence_for_domain`.
3. `MockEvidenceRepository` (`tests/phase17_2_5/test_advanced_reasoning.py`) — Implements `get_by_id`, `list_all`, `search_evidence`, `get_evidence_for_domain`.
4. `SecurityMockRepository` (`tests/phase17_2_5/test_security_audit.py`) — Implements `get_by_id`, `list_all`, `get_evidence_for_domain`.
5. `DummyRepository` (`tests/phase17_2_6/test_adversarial_multi_agent.py`) — Implements `get_by_id`, `list_all`, `get_evidence_for_domain`.

All subclasses conform to parameter ordering and return type specifications without exceptions.
