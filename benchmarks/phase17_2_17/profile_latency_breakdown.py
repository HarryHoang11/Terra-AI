"""
Phase 17.2.17.1 - Task 4: Performance Claim Verification & Latency Profiling.
Independently profiles the latency of each pipeline component across repeated trials:
- HMAC calculation time
- Database audit write time (PostgresAuditBackend)
- In-memory audit logging time
- Evidence retrieval time
- Vector search time
- Query normalization and policy gating time
- Candidate answer evaluation time
- Total request time WITH synchronous database audit logging
- Total request time WITHOUT audit logging
"""

import os
import sys
import time
import json
import statistics
from datetime import datetime, timezone

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..')))

from packages.audit.privacy_logger import PrivacyAuditLogger
from packages.audit.storage_backend import PostgresAuditBackend, InMemoryAuditBackend
from services.retrieval.repository_contract import PostgresEvidenceRepository
from services.verifier.policy_gate import PolicyGateEngine
from packages.agents.critic import CriticAgent
from packages.agents.query_normalizer import QueryNormalizer
from services.retrieval.adaptive_selector import AdaptiveRetrievalEngine
from packages.orchestrator.adaptive_reasoning import AdaptiveReasoningEngine

DB_URL = os.getenv("TERRA_TEST_DB_URL", "postgresql://postgres:Hoang@127.0.0.1:2402/terra_ai_test")

def run_profiling(trials: int = 30):
    print(f"=== TASK 4: PERFORMANCE CLAIM VERIFICATION ({trials} TRIALS) ===")
    
    # 1. Initialize components
    repo = PostgresEvidenceRepository(db_url=DB_URL, pool_min_size=4, pool_max_size=16)
    policy_gate = PolicyGateEngine()
    critic = CriticAgent()
    normalizer = QueryNormalizer()
    retrieval = AdaptiveRetrievalEngine(repository=repo)
    reasoning_engine = AdaptiveReasoningEngine(
        repository=repo,
        policy_gate=policy_gate,
        critic=critic,
        query_normalizer=normalizer,
        adaptive_retrieval=retrieval
    )

    postgres_backend = PostgresAuditBackend(db_url=DB_URL)
    pg_audit_logger = PrivacyAuditLogger(backend=postgres_backend)
    mem_audit_logger = PrivacyAuditLogger(backend=InMemoryAuditBackend())

    # Measurements lists
    hmac_times = []
    db_audit_write_times = []
    mem_audit_times = []
    retrieval_times = []
    vector_search_times = []
    normalization_times = []
    policy_gate_times = []
    reasoning_times = []
    total_with_db_audit = []
    total_without_audit = []

    query = "Kiểm tra an toàn lô hàng LOT-E2E-1"
    roles = ["tenant_e2e"]
    tenant_id = "tenant_e2e"
    dummy_vec = [0.01] * 1536

    # Warm-up (3 cycles)
    for i in range(3):
        reasoning_engine.execute(query=query, user_roles=roles, tenant_id=tenant_id)
        pg_audit_logger.record_event(request_id=f"warmup-{i}-{time.time()}", component="test", raw_text=query)

    print("Running timed trials...")
    for i in range(trials):
        req_id = f"trial-{i}-{int(time.time()*1000)}"

        # Measure Normalization
        t0 = time.perf_counter()
        normalized = normalizer.normalize(query)
        normalization_times.append((time.perf_counter() - t0) * 1000.0)

        # Measure Retrieval
        t0 = time.perf_counter()
        ev_records = repo.find_by_lot_or_barcode("LOT-E2E-1", tenant_id=tenant_id)
        retrieval_times.append((time.perf_counter() - t0) * 1000.0)

        # Measure Vector Search
        t0 = time.perf_counter()
        vec_hits = repo.search_by_vector(dummy_vec, top_k=5, tenant_id=tenant_id)
        vector_search_times.append((time.perf_counter() - t0) * 1000.0)

        # Measure Full Reasoning without audit
        t0 = time.perf_counter()
        res = reasoning_engine.execute(query=query, user_roles=roles, tenant_id=tenant_id)
        reason_ms = (time.perf_counter() - t0) * 1000.0
        reasoning_times.append(reason_ms)
        total_without_audit.append(reason_ms)

        # Measure Policy Gate directly on candidate answer
        t0 = time.perf_counter()
        policy_res = policy_gate.evaluate(candidate_answer=res.candidate_answer, evidence_registry=res.evidence_gathered)
        policy_gate_times.append((time.perf_counter() - t0) * 1000.0)

        # Measure In-Memory Audit Logging (Sanitization + Hash chaining in RAM)
        t0 = time.perf_counter()
        mem_audit_logger.record_event(request_id=req_id, component="profiling", raw_text=query)
        mem_audit_times.append((time.perf_counter() - t0) * 1000.0)

        # Measure Database Audit Write Time (PostgreSQL append_event)
        t0 = time.perf_counter()
        pg_audit_logger.record_event(request_id=req_id, component="profiling", raw_text=query)
        db_audit_ms = (time.perf_counter() - t0) * 1000.0
        db_audit_write_times.append(db_audit_ms)

        # Total Request time with DB audit
        total_with_db_audit.append(reason_ms + db_audit_ms)

    def stats(arr):
        return {
            "mean": round(statistics.mean(arr), 2),
            "median": round(statistics.median(arr), 2),
            "p95": round(statistics.quantiles(arr, n=20)[18], 2) if len(arr) >= 20 else round(max(arr), 2),
            "min": round(min(arr), 2),
            "max": round(max(arr), 2),
        }

    results = {
        "trials": trials,
        "normalization_ms": stats(normalization_times),
        "evidence_retrieval_ms": stats(retrieval_times),
        "vector_search_ms": stats(vector_search_times),
        "policy_gate_ms": stats(policy_gate_times),
        "reasoning_engine_total_ms": stats(reasoning_times),
        "in_memory_audit_hash_ms": stats(mem_audit_times),
        "database_audit_write_ms": stats(db_audit_write_times),
        "total_request_without_audit_ms": stats(total_without_audit),
        "total_request_with_db_audit_ms": stats(total_with_db_audit),
    }

    print("\n--- PROFILING RESULTS SUMMARY ---")
    print(f"Query Normalization:       Mean = {results['normalization_ms']['mean']} ms | Median = {results['normalization_ms']['median']} ms")
    print(f"Evidence Retrieval (PG):    Mean = {results['evidence_retrieval_ms']['mean']} ms | Median = {results['evidence_retrieval_ms']['median']} ms")
    print(f"Vector Search (pgvector):   Mean = {results['vector_search_ms']['mean']} ms | Median = {results['vector_search_ms']['median']} ms")
    print(f"Policy Gate:               Mean = {results['policy_gate_ms']['mean']} ms | Median = {results['policy_gate_ms']['median']} ms")
    print(f"Total Reasoning (no audit): Mean = {results['reasoning_engine_total_ms']['mean']} ms | Median = {results['reasoning_engine_total_ms']['median']} ms")
    print(f"In-Memory Audit (Hash):    Mean = {results['in_memory_audit_hash_ms']['mean']} ms | Median = {results['in_memory_audit_hash_ms']['median']} ms")
    print(f"DB Audit Write (unpooled): Mean = {results['database_audit_write_ms']['mean']} ms | Median = {results['database_audit_write_ms']['median']} ms")
    print(f"Total Request (with DB audit): Mean = {results['total_request_with_db_audit_ms']['mean']} ms | Median = {results['total_request_with_db_audit_ms']['median']} ms")

    out_file = os.path.join(os.path.dirname(__file__), "..", "..", "reports", "phase17_2_17_1", "profiling_evidence.json")
    os.makedirs(os.path.dirname(out_file), exist_ok=True)
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)
    print(f"\nSaved profiling evidence to {out_file}")

if __name__ == "__main__":
    run_profiling(30)
