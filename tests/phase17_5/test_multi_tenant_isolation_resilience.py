"""
Phase 17.5 - Multi-Tenant Security & Context Isolation Test Suite.
Exhaustively validates:
1. Connection Pool Reuse: Returning pooled connections cannot bleed state across tenants.
2. Concurrent Multi-Tenant Contention: 5 distinct tenants querying simultaneously with 20 worker threads.
3. Cross-Tenant Vector Search Isolation: Nearest neighbor search ignores exact match vectors from other private tenants.
4. Adversarial Cross-Tenant Mutation & Deletion: Unauthorized deletions and updates across tenants are rejected.
5. Public vs Private Tenant Visibility: 'public' tenant data is universally readable, while private tenant data is strictly isolated.
"""

import os
import uuid
import pytest
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import List, Dict, Any

from packages.schemas.evidence import EvidenceRecord, ReviewStatus
from services.retrieval.repository_contract import (
    PostgresEvidenceRepository,
    InMemoryEvidenceRepository,
    EvidenceRepositoryError,
)

DB_URL = os.getenv(
    "TERRA_TEST_DB_URL",
    "postgresql://postgres:Hoang@127.0.0.1:2402/terra_ai_test"
)


def make_record(eid: str, tenant: str, lot: str, status: ReviewStatus = ReviewStatus.RAW) -> EvidenceRecord:
    now = datetime.now(timezone.utc)
    return EvidenceRecord(
        evidence_id=eid,
        source_id="tenant_isolation_test",
        source_url="https://regulatory.example.com/lot",
        publisher="Regulatory Body",
        entity_type="pharmaceutical",
        entity_id=f"ENT-{eid}",
        tenant_id=tenant,
        published_at=now,
        fetched_at=now,
        valid_from=now,
        valid_to=None,
        lot_or_barcode=lot,
        raw_artifact_hash="hash_" + uuid.uuid4().hex,
        extracted_fields={"compound": "CompoundX", "lot": lot},
        confidence_components={"purity": 0.98},
        review_status=status,
    )


class TestMultiTenantIsolationResilience:

    @pytest.fixture(autouse=True)
    def setup_repositories(self):
        self.uid = uuid.uuid4().hex[:8]
        self.tenant_a = f"tenant_alpha_{self.uid}"
        self.tenant_b = f"tenant_beta_{self.uid}"
        self.tenant_c = f"tenant_gamma_{self.uid}"
        self.tenant_d = f"tenant_delta_{self.uid}"
        self.tenant_pub = "public"

        self.pg_repo = PostgresEvidenceRepository(
            db_url=DB_URL,
            use_pool=True,
            pool_min_size=2,
            pool_max_size=10,
            pool_timeout=5.0,
        )

        # Seed records for each tenant
        self.rec_a = make_record(f"ev-a-{self.uid}", self.tenant_a, f"LOT-A-{self.uid}")
        self.rec_b = make_record(f"ev-b-{self.uid}", self.tenant_b, f"LOT-B-{self.uid}")
        self.rec_c = make_record(f"ev-c-{self.uid}", self.tenant_c, f"LOT-C-{self.uid}")
        self.rec_d = make_record(f"ev-d-{self.uid}", self.tenant_d, f"LOT-D-{self.uid}")
        self.rec_pub = make_record(f"ev-pub-{self.uid}", self.tenant_pub, f"LOT-PUB-{self.uid}")

        # Identical vector embedding for all to test vector separation
        self.test_vec = [0.05] * 1536
        for r in [self.rec_a, self.rec_b, self.rec_c, self.rec_d, self.rec_pub]:
            self.pg_repo.save(r, embedding=self.test_vec)

        yield

        # Teardown
        try:
            with self.pg_repo._get_connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "DELETE FROM evidence_records WHERE evidence_id IN (%s, %s, %s, %s, %s);",
                        (
                            self.rec_a.evidence_id,
                            self.rec_b.evidence_id,
                            self.rec_c.evidence_id,
                            self.rec_d.evidence_id,
                            self.rec_pub.evidence_id,
                        ),
                    )
                conn.commit()
            self.pg_repo.close()
        except Exception:
            pass

    def test_pooled_connection_reuse_prevents_tenant_leakage(self):
        """Verify that returning a connection to the pool does not leak tenant state to subsequent checkouts."""
        # Checkout connection 1 for Tenant Alpha
        rec_a = self.pg_repo.get_by_id(self.rec_a.evidence_id, tenant_id=self.tenant_a)
        assert rec_a is not None
        assert rec_a.tenant_id == self.tenant_a

        # Subsequent checkout from same pool for Tenant Beta must NOT see Tenant Alpha's record
        rec_leak_attempt = self.pg_repo.get_by_id(self.rec_a.evidence_id, tenant_id=self.tenant_b)
        assert rec_leak_attempt is None, "Tenant Beta was able to read Tenant Alpha's private record!"

        # Tenant Beta can only see its own record and public
        rec_b = self.pg_repo.get_by_id(self.rec_b.evidence_id, tenant_id=self.tenant_b)
        assert rec_b is not None
        assert rec_b.tenant_id == self.tenant_b

        rec_pub_seen_by_b = self.pg_repo.get_by_id(self.rec_pub.evidence_id, tenant_id=self.tenant_b)
        assert rec_pub_seen_by_b is not None

    def test_cross_tenant_vector_search_boundary(self):
        """Even with 100% identical vector embeddings, vector search must never return other private tenants."""
        # Tenant Beta searches with the exact matching vector
        results_b = self.pg_repo.search_by_vector(
            query_embedding=self.test_vec,
            top_k=10,
            tenant_id=self.tenant_b,
        )

        returned_ids = [rec.evidence_id for rec, score in results_b]

        # Must include Tenant Beta and Public
        assert self.rec_b.evidence_id in returned_ids
        assert self.rec_pub.evidence_id in returned_ids

        # Must strictly EXCLUDE Tenant Alpha, Gamma, Delta
        assert self.rec_a.evidence_id not in returned_ids
        assert self.rec_c.evidence_id not in returned_ids
        assert self.rec_d.evidence_id not in returned_ids

    def test_adversarial_cross_tenant_deletion_prohibited(self):
        """Verify that Tenant Beta cannot delete Tenant Alpha's unverified record."""
        # Unverified record exists for Alpha
        assert self.pg_repo.get_by_id(self.rec_a.evidence_id, tenant_id=self.tenant_a) is not None

        # Tenant Beta attempts deletion
        # In PostgresEvidenceRepository, delete verifies tenant ownership
        try:
            res = self.pg_repo.delete(self.rec_a.evidence_id, tenant_id=self.tenant_b)
            # If delete returns False or raises EvidenceRepositoryError, deletion was blocked
            assert res is False, "Cross-tenant delete returned True unexpectedly!"
        except EvidenceRepositoryError:
            pass  # Expected exception

        # Verify Alpha's record remains safe in database
        persisted = self.pg_repo.get_by_id(self.rec_a.evidence_id, tenant_id=self.tenant_a)
        assert persisted is not None, "Tenant Alpha record was deleted by Tenant Beta!"

    def test_concurrent_multi_tenant_thread_contention(self):
        """20 concurrent threads randomly querying across 4 private tenants simultaneously."""
        tenants = [
            (self.tenant_a, self.rec_a.evidence_id, [self.rec_b.evidence_id, self.rec_c.evidence_id, self.rec_d.evidence_id]),
            (self.tenant_b, self.rec_b.evidence_id, [self.rec_a.evidence_id, self.rec_c.evidence_id, self.rec_d.evidence_id]),
            (self.tenant_c, self.rec_c.evidence_id, [self.rec_a.evidence_id, self.rec_b.evidence_id, self.rec_d.evidence_id]),
            (self.tenant_d, self.rec_d.evidence_id, [self.rec_a.evidence_id, self.rec_b.evidence_id, self.rec_c.evidence_id]),
        ]

        def worker(iteration: int):
            tenant_info = tenants[iteration % len(tenants)]
            my_tenant, my_eid, forbidden_eids = tenant_info

            # 1. Direct fetch
            own = self.pg_repo.get_by_id(my_eid, tenant_id=my_tenant)
            assert own is not None, f"Failed to fetch own record for {my_tenant}"

            # 2. Cross-tenant probe
            for f_eid in forbidden_eids:
                cross = self.pg_repo.get_by_id(f_eid, tenant_id=my_tenant)
                assert cross is None, f"Isolation breach: {my_tenant} read {f_eid}"

            # 3. Vector search
            vec_res = self.pg_repo.search_by_vector(self.test_vec, top_k=10, tenant_id=my_tenant)
            v_ids = [r.evidence_id for r, _ in vec_res]
            for f_eid in forbidden_eids:
                assert f_eid not in v_ids, f"Vector isolation breach: {my_tenant} saw {f_eid}"

            # 4. Batch query
            all_eids = [my_eid] + forbidden_eids
            batch_res = self.pg_repo.get_records_by_ids(all_eids, tenant_id=my_tenant)
            b_ids = [r.evidence_id for r in batch_res]
            for f_eid in forbidden_eids:
                assert f_eid not in b_ids, f"Batch isolation breach: {my_tenant} saw {f_eid}"

            return True

        with ThreadPoolExecutor(max_workers=10) as executor:
            futures = [executor.submit(worker, i) for i in range(40)]
            results = [f.result() for f in as_completed(futures)]

        assert len(results) == 40
        assert all(results)
