# TENANT ISOLATION ROOT CAUSE ANALYSIS
**Phase:** 17.2.16  
**Project:** Terra AI / Terra Trace  
**Repository:** `D:\Terra_ai\terra-trace`

---

## 1. Background & Problem Statement

In Phase 17.2.15, modifications were made to `packages/orchestrator/adaptive_reasoning.py` to pass `tenant_id=tenant_id` to `get_evidence_for_domain` and `self.adaptive_retrieval.retrieve`. When initial regression runs encountered `TypeError` in historical test mocks, an exception handling fallback was introduced:

```python
# VULNERABLE CODE INTRODUCED IN PHASE 17.2.15:
try:
    records = self.repository.get_evidence_for_domain(..., tenant_id=tenant_id)
except TypeError:
    records = self.repository.get_evidence_for_domain(...)  # UNSCOPED CALL!
```

This audit investigated the severe security implications of this construct against the six mandatory audit questions.

---

## 2. Forensic Investigation of the Six Core Questions

### Q1: Where can `TypeError` arise?
`TypeError` can arise at multiple distinct points along the execution stack:
1. **Signature Mismatch at Call Site:** If the target function does not accept `tenant_id` as a keyword argument.
2. **Inside Repository Method Body:** Any runtime type mismatch inside `get_evidence_for_domain` (e.g. attempting string operations on `None`, invalid SQL parameter binding types, dict lookup on non-dict objects).
3. **In Sub-function Calls:** Any exception raised by third-party drivers (such as `psycopg` or `pydantic`) inside the repository call tree.

### Q2: Can `TypeError` originate from inside the repository implementation?
**YES.** In Python, `except TypeError:` catches *any* `TypeError` raised anywhere within the `try` block. If the repository implementation contains a bug, an unhandled `NoneType` attribute, or type validation error, Python bubbles up a `TypeError`.

### Q3: Could an exception be misinterpreted as "method does not support `tenant_id`"?
**YES.** This was the exact flaw in Phase 17.2.15. The orchestrator assumed that catching `TypeError` meant the repository was a legacy mock lacking the `tenant_id` parameter. In reality, an internal bug in a production repository would trigger the exact same exception, causing the system to misdiagnose an internal error as an interface incompatibility.

### Q4: Does any fallback call repository without `tenant_id`?
**YES.** Both lines 321–327 (`self.repository.get_evidence_for_domain`) and lines 337–342 (`self.adaptive_retrieval.retrieve`) contained fallback paths that called the methods **WITHOUT** `tenant_id`.

### Q5: Can any query return data from another tenant?
**YES.** If an unscoped call is executed against a shared multi-tenant database or repository, the absence of `tenant_id` causes the repository to return records across all tenants. This completely defeats tenant partitioning.

### Q6: Does any call path bypass tenant filtering?
**YES.** In addition to the unsafe `except TypeError` fallback, an empty string (`tenant_id=""`) or whitespace string was treated as falsy in Python (`if not resolved_tenant_id:`), causing the orchestrator to fall back to `norm_result.tenant_id` (None), resulting in an unpartitioned query.

---

## 3. Attack Vector Walkthrough

```mermaid
sequenceDiagram
    participant User as Tenant Alpha Client
    participant Orch as AdaptiveReasoningEngine
    participant Repo as Multi-Tenant Evidence Repository

    User->>Orch: Query for recalled lot
    Note over Orch: Invokes get_evidence_for_domain(..., tenant_id="tenant_alpha")
    Repo-->>Orch: Internal TypeError (e.g. type bug in query builder)
    Note over Orch: Catch TypeError & trigger unsafe fallback!
    Orch->>Repo: get_evidence_for_domain(...) [WITHOUT TENANT ID]
    Repo-->>Orch: Returns ALL records (including Tenant Beta records!)
    Note over Orch: Tenant Beta evidence enters candidate answer!
    Orch-->>User: Leaked Tenant Beta data in response!
```

---

## 4. Conclusion & Required Action

The `try ... except TypeError` fallback violated the fundamental security principle of **Fail-Closed Design**. Compatibility with legacy test fixtures must never be achieved by weakening production security guardrails.

All unsafe fallbacks have been permanently excised, and tenant-scoped interfaces are now strictly mandatory.
