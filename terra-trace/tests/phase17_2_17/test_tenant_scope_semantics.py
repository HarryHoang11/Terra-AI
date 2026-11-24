"""
Phase 17.2.17.1 - Tenant Scope Semantics & Multi-Tenant Security Verification.
Exhaustively tests tenant scope semantics across both InMemoryEvidenceRepository
and PostgresEvidenceRepository for all 7 repository methods:
- get_by_id
- get_records_by_ids
- list_all
- find_by_lot_or_barcode
- find_by_entity_id
- search_by_vector
- delete

Tests semantics for:
- tenant_id=None
- tenant_id=""
- tenant_id="   "
- tenant_id="public"
- tenant_id="default"
- Malicious tenant identifiers (SQL injection, path traversal, null bytes)
- Concurrent cross-tenant access
"""

import os
import uuid
import pytest
from datetime import datetime, timezone
from typing import List

from packages.schemas.evidence import EvidenceRecord, ReviewStatus
from services.retrieval.repository_contract import (
    InMemoryEvidenceRepository,
    PostgresEvidenceRepository,
    EvidenceRepositoryError,
)

DB_URL = os.getenv("TERRA_TEST_DB_URL", "postgresql://postgres:Hoang@127.0.0.1:2402/terra_ai_test")

def make_test_record(
    evidence_id: str,
    tenant_id: str = "default",
    lot: str = "LOT-SEMANTICS-01",
    entity_id: str = "ENT-SEMANTICS-01",
) -> EvidenceRecord:
    now = datetime.now(timezone.utc)
    return EvidenceRecord(
        evidence_id=evidence_id,
        source_id="test_source_semantics",
        source_url="https://example.com/test",
        publisher="Regulatory Body",
        entity_type="drug_batch",
        entity_id=entity_id,
        tenant_id=tenant_id,
        published_at=now,
        fetched_at=now,
        valid_from=now,
        valid_to=None,
        lot_or_barcode=lot,
        raw_artifact_hash="hash_" + uuid.uuid4().hex[:16],
        extracted_fields={"substance": "Paracetamol", "purity": "99.8%"},
        confidence_components={"ocr": 0.98},
        review_status=ReviewStatus.RAW,
    )


class TestInMemoryTenantScopeSemantics:
    """Validate in-memory repository tenant scoping semantics across all 7 contract methods."""

    @pytest.fixture(autouse=True)
    def setup_repo(self):
        self.repo = InMemoryEvidenceRepository()
        self.rec_alpha = make_test_record("ev-mem-alpha", tenant_id="tenant_alpha", lot="LOT-ALPHA", entity_id="ENT-ALPHA")
        self.rec_beta = make_test_record("ev-mem-beta", tenant_id="tenant_beta", lot="LOT-BETA", entity_id="ENT-BETA")
        self.rec_public = make_test_record("ev-mem-public", tenant_id="public", lot="LOT-PUB", entity_id="ENT-PUB")
        self.rec_default = make_test_record("ev-mem-default", tenant_id="default", lot="LOT-DEF", entity_id="ENT-DEF")

        dummy_vec = [0.01] * 1536
        for rec in [self.rec_alpha, self.rec_beta, self.rec_public, self.rec_default]:
            self.repo.save(rec, embedding=dummy_vec)

    def test_get_by_id_semantics(self):
        # 1. Private tenant can access its own record
        assert self.repo.get_by_id("ev-mem-alpha", tenant_id="tenant_alpha") is not None
        # 2. Private tenant CANNOT access another private tenant's record
        assert self.repo.get_by_id("ev-mem-beta", tenant_id="tenant_alpha") is None
        # 3. Private tenant CAN access public records
        assert self.repo.get_by_id("ev-mem-public", tenant_id="tenant_alpha") is not None
        # 4. Fail-closed on empty or whitespace tenant
        assert self.repo.get_by_id("ev-mem-alpha", tenant_id="") is None
        assert self.repo.get_by_id("ev-mem-alpha", tenant_id="   ") is None
        # 5. tenant_id=None gets public and default, but NOT private tenant records
        assert self.repo.get_by_id("ev-mem-alpha", tenant_id=None) is None
        assert self.repo.get_by_id("ev-mem-public", tenant_id=None) is not None
        assert self.repo.get_by_id("ev-mem-default", tenant_id=None) is not None

    def test_get_records_by_ids_semantics(self):
        ids = ["ev-mem-alpha", "ev-mem-beta", "ev-mem-public", "ev-mem-default"]
        # tenant_alpha should see only alpha and public
        res_alpha = self.repo.get_records_by_ids(ids, tenant_id="tenant_alpha")
        assert {r.evidence_id for r in res_alpha} == {"ev-mem-alpha", "ev-mem-public"}

        # Empty tenant fails closed
        assert self.repo.get_records_by_ids(ids, tenant_id="") == []
        assert self.repo.get_records_by_ids(ids, tenant_id="   ") == []

        # tenant_id=None sees public and default only
        res_none = self.repo.get_records_by_ids(ids, tenant_id=None)
        assert {r.evidence_id for r in res_none} == {"ev-mem-public", "ev-mem-default"}

    def test_list_all_semantics(self):
        all_alpha = self.repo.list_all(tenant_id="tenant_alpha")
        assert "ev-mem-beta" not in [r.evidence_id for r in all_alpha]
        assert "ev-mem-alpha" in [r.evidence_id for r in all_alpha]
        assert "ev-mem-public" in [r.evidence_id for r in all_alpha]

        assert self.repo.list_all(tenant_id="") == []
        assert self.repo.list_all(tenant_id="   ") == []

    def test_find_by_lot_and_entity_semantics(self):
        # find_by_lot_or_barcode
        assert self.repo.find_by_lot_or_barcode("LOT-BETA", tenant_id="tenant_alpha") == []
        assert len(self.repo.find_by_lot_or_barcode("LOT-ALPHA", tenant_id="tenant_alpha")) == 1
        assert len(self.repo.find_by_lot_or_barcode("LOT-PUB", tenant_id="tenant_alpha")) == 1

        # find_by_entity_id
        assert self.repo.find_by_entity_id("ENT-BETA", tenant_id="tenant_alpha") == []
        assert len(self.repo.find_by_entity_id("ENT-ALPHA", tenant_id="tenant_alpha")) == 1
        assert len(self.repo.find_by_entity_id("ENT-PUB", tenant_id="tenant_alpha")) == 1

    def test_search_by_vector_semantics(self):
        vec = [0.01] * 1536
        hits_alpha = self.repo.search_by_vector(vec, top_k=10, tenant_id="tenant_alpha")
        hit_ids_alpha = {r.evidence_id for r, _ in hits_alpha}
        assert "ev-mem-beta" not in hit_ids_alpha
        assert "ev-mem-alpha" in hit_ids_alpha
        assert "ev-mem-public" in hit_ids_alpha

        assert self.repo.search_by_vector(vec, top_k=10, tenant_id="") == []

    def test_delete_semantics(self):
        # Cannot delete another tenant's record
        with pytest.raises(EvidenceRepositoryError):
            self.repo.delete("ev-mem-beta", tenant_id="tenant_alpha")

        # Can delete own record
        assert self.repo.delete("ev-mem-alpha", tenant_id="tenant_alpha") is True
        assert self.repo.get_by_id("ev-mem-alpha", tenant_id="tenant_alpha") is None


class TestPostgresTenantScopeSemantics:
    """Validate PostgreSQL repository tenant scoping semantics across all 7 contract methods."""

    @pytest.fixture(autouse=True)
    def setup_pg_repo(self):
        self.repo = PostgresEvidenceRepository(db_url=DB_URL)
        self.uid = uuid.uuid4().hex[:8]
        self.rec_alpha = make_test_record(f"ev-pg-a-{self.uid}", tenant_id=f"t_alpha_{self.uid}", lot=f"LOT-A-{self.uid}", entity_id=f"ENT-A-{self.uid}")
        self.rec_beta = make_test_record(f"ev-pg-b-{self.uid}", tenant_id=f"t_beta_{self.uid}", lot=f"LOT-B-{self.uid}", entity_id=f"ENT-B-{self.uid}")
        self.rec_public = make_test_record(f"ev-pg-pub-{self.uid}", tenant_id="public", lot=f"LOT-PUB-{self.uid}", entity_id=f"ENT-PUB-{self.uid}")
        self.rec_default = make_test_record(f"ev-pg-def-{self.uid}", tenant_id="default", lot=f"LOT-DEF-{self.uid}", entity_id=f"ENT-DEF-{self.uid}")

        dummy_vec = [0.01] * 1536
        for rec in [self.rec_alpha, self.rec_beta, self.rec_public, self.rec_default]:
            self.repo.save(rec, embedding=dummy_vec)

        yield

        # Teardown
        try:
            with self.repo._get_connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "DELETE FROM evidence_records WHERE evidence_id IN (%s, %s, %s, %s);",
                        (self.rec_alpha.evidence_id, self.rec_beta.evidence_id, self.rec_public.evidence_id, self.rec_default.evidence_id)
                    )
                conn.commit()
            self.repo.close()
        except Exception:
            pass

    def test_pg_get_by_id_semantics(self):
        t_alpha = f"t_alpha_{self.uid}"
        # 1. Private tenant can access its own record
        assert self.repo.get_by_id(self.rec_alpha.evidence_id, tenant_id=t_alpha) is not None
        # 2. Private tenant CANNOT access another private tenant's record
        assert self.repo.get_by_id(self.rec_beta.evidence_id, tenant_id=t_alpha) is None
        # 3. Private tenant CAN access public records
        assert self.repo.get_by_id(self.rec_public.evidence_id, tenant_id=t_alpha) is not None
        # 4. Fail-closed on empty or whitespace tenant
        assert self.repo.get_by_id(self.rec_alpha.evidence_id, tenant_id="") is None
        assert self.repo.get_by_id(self.rec_alpha.evidence_id, tenant_id="   ") is None
        # 5. tenant_id=None gets public and default, but NOT private tenant records
        assert self.repo.get_by_id(self.rec_alpha.evidence_id, tenant_id=None) is None
        assert self.repo.get_by_id(self.rec_beta.evidence_id, tenant_id=None) is None
        assert self.repo.get_by_id(self.rec_public.evidence_id, tenant_id=None) is not None
        assert self.repo.get_by_id(self.rec_default.evidence_id, tenant_id=None) is not None

    def test_pg_get_records_by_ids_semantics(self):
        t_alpha = f"t_alpha_{self.uid}"
        ids = [self.rec_alpha.evidence_id, self.rec_beta.evidence_id, self.rec_public.evidence_id, self.rec_default.evidence_id]
        
        # tenant_alpha should see only alpha and public
        res_alpha = self.repo.get_records_by_ids(ids, tenant_id=t_alpha)
        assert {r.evidence_id for r in res_alpha} == {self.rec_alpha.evidence_id, self.rec_public.evidence_id}

        # Empty tenant fails closed
        assert self.repo.get_records_by_ids(ids, tenant_id="") == []
        assert self.repo.get_records_by_ids(ids, tenant_id="   ") == []

        # tenant_id=None sees public and default only
        res_none = self.repo.get_records_by_ids(ids, tenant_id=None)
        assert {r.evidence_id for r in res_none} == {self.rec_public.evidence_id, self.rec_default.evidence_id}

    def test_pg_find_by_lot_and_entity_semantics(self):
        t_alpha = f"t_alpha_{self.uid}"
        # find_by_lot_or_barcode
        assert self.repo.find_by_lot_or_barcode(self.rec_beta.lot_or_barcode, tenant_id=t_alpha) == []
        assert len(self.repo.find_by_lot_or_barcode(self.rec_alpha.lot_or_barcode, tenant_id=t_alpha)) == 1
        assert len(self.repo.find_by_lot_or_barcode(self.rec_public.lot_or_barcode, tenant_id=t_alpha)) == 1

        # find_by_entity_id
        assert self.repo.find_by_entity_id(self.rec_beta.entity_id, tenant_id=t_alpha) == []
        assert len(self.repo.find_by_entity_id(self.rec_alpha.entity_id, tenant_id=t_alpha)) == 1
        assert len(self.repo.find_by_entity_id(self.rec_public.entity_id, tenant_id=t_alpha)) == 1

    def test_pg_search_by_vector_semantics(self):
        t_alpha = f"t_alpha_{self.uid}"
        vec = [0.01] * 1536
        hits_alpha = self.repo.search_by_vector(vec, top_k=10, tenant_id=t_alpha)
        hit_ids_alpha = {r.evidence_id for r, _ in hits_alpha}
        assert self.rec_beta.evidence_id not in hit_ids_alpha
        assert self.rec_alpha.evidence_id in hit_ids_alpha
        assert self.rec_public.evidence_id in hit_ids_alpha

        assert self.repo.search_by_vector(vec, top_k=10, tenant_id="") == []
        assert self.repo.search_by_vector(vec, top_k=10, tenant_id="   ") == []

    def test_pg_malicious_tenant_identifier_rejection(self):
        # Adversarial tenant IDs: SQL injection attempts, null bytes, directory traversal
        malicious_tenants = [
            "' OR 1=1 --",
            "'; DROP TABLE evidence_records; --",
            "admin'--",
            "../../etc/passwd",
            "tenant\x00malicious",
            "' UNION SELECT * FROM evidence_records --",
        ]
        ids = [self.rec_alpha.evidence_id, self.rec_beta.evidence_id]
        for bad_tenant in malicious_tenants:
            # Querying with malicious tenant ID must NEVER return private tenant records
            res = self.repo.get_records_by_ids(ids, tenant_id=bad_tenant)
            assert self.rec_alpha.evidence_id not in [r.evidence_id for r in res]
            assert self.rec_beta.evidence_id not in [r.evidence_id for r in res]

    def test_pg_delete_cross_tenant_rejected(self):
        t_alpha = f"t_alpha_{self.uid}"
        with pytest.raises(EvidenceRepositoryError):
            self.repo.delete(self.rec_beta.evidence_id, tenant_id=t_alpha)

    def test_pg_concurrent_cross_tenant_isolation(self):
        from concurrent.futures import ThreadPoolExecutor, as_completed
        t_alpha = f"t_alpha_{self.uid}"
        t_beta = f"t_beta_{self.uid}"

        def worker_task(tenant, expected_id, forbidden_id):
            recs = self.repo.list_all(tenant_id=tenant, limit=100)
            ids = {r.evidence_id for r in recs}
            assert forbidden_id not in ids, f"Tenant {tenant} leaked forbidden record {forbidden_id}"
            assert expected_id in ids, f"Tenant {tenant} missing expected record {expected_id}"
            return True

        with ThreadPoolExecutor(max_workers=8) as ex:
            futures = []
            for _ in range(10):
                futures.append(ex.submit(worker_task, t_alpha, self.rec_alpha.evidence_id, self.rec_beta.evidence_id))
                futures.append(ex.submit(worker_task, t_beta, self.rec_beta.evidence_id, self.rec_alpha.evidence_id))
            for f in as_completed(futures):
                assert f.result() is True
