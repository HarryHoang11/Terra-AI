# PHASE 17.2.9 — REPORT 04: MULTI-TENANT ISOLATION AUDIT

## 1. Problem Statement (FINDING-TENANT-01)

Prior to Phase 17.2.9:
1. `EvidenceRecord` lacked an explicit `tenant_id` field, making tenant-scoped storage impossible at the schema level.
2. The PostgreSQL table `evidence_records` lacked a `tenant_id` column and index.
3. Repositories (`InMemoryEvidenceRepository` and `PostgresEvidenceRepository`) executed cross-tenant searches, returning records across all tenants to any requester.
4. Publication authorization did not validate that returned evidence belonged to the authorized tenant of the query.

## 2. Multi-Tier Isolation Remediation

### Tier 1: Schema Contract Update (`packages/schemas/evidence.py`)
```python
tenant_id: Optional[str] = Field(
    default=None,
    description="Multi-tenant partition identifier. Null/default indicates public/shared domain evidence."
)
```

### Tier 2: Storage Layer Scoping (`services/retrieval/repository_contract.py`)
1. **DDL Update & Live Migration:**
   - Added `tenant_id VARCHAR(64) DEFAULT 'default'` to `POSTGRES_PGVECTOR_DDL`.
   - Added index: `CREATE INDEX IF NOT EXISTS idx_evidence_records_tenant ON evidence_records (tenant_id)`.
   - Live PostgreSQL migration applied cleanly on `terra_ai_test` database.
2. **Access Control Filtering (`_is_accessible`):**
   ```python
   def _is_accessible(self, record: EvidenceRecord, tenant_id: Optional[str] = None) -> bool:
       rec_tenant = getattr(record, "tenant_id", None)
       if not tenant_id:
           return rec_tenant in (None, "", "public", "default")
       return rec_tenant in (None, "", "public", "default", tenant_id)
   ```
   *Crucial Security Invariant:* An unscoped caller (`tenant_id=None`) is strictly blocked from reading private tenant data.
3. **Cross-Tenant Deletion Prohibition:**
   ```python
   if tenant_id and rec_tenant and rec_tenant not in (tenant_id, "default", "public"):
       raise EvidenceRepositoryError(
           f"Cross-tenant deletion prohibited: cannot delete record '{evidence_id}' "
           f"belonging to tenant '{rec_tenant}' from tenant context '{tenant_id}'."
       )
   ```

### Tier 3: Publication Authorization Validation (`packages/orchestrator/publisher.py`)
`authorize_publication` verifies that the requesting tenant has authority over all evidence cited in the candidate answer. Cross-tenant mismatches immediately trigger:
`verdict = PublicationVerdict.AUTHORIZATION_FAILED`

## 3. Empirical Verification Results

In `tests/phase17_2_9/test_tenant_isolation.py`:
- `test_in_memory_cross_tenant_read_isolation`: PASSED. Tenant A cannot see Tenant B records; unscoped query returns 0 private records.
- `test_in_memory_cross_tenant_delete_prevention`: PASSED. Attempted deletion from an alien tenant raises `EvidenceRepositoryError`.
- `test_in_memory_find_by_entity_id_tenant_scoping`: PASSED. Scoped queries return only the owning tenant's entity record.
- `test_authorize_publication_tenant_validation`: PASSED. Cross-tenant mismatch halts publication with `AUTHORIZATION_FAILED`.

In the 100-case benchmark:
- 15/15 cross-tenant infiltration queries were blocked (100% block rate).
- Zero cross-tenant data leakage observed.
