"""Phase 17.2.4 Database Pooling Micro-Benchmark.

Runs 100 iterations comparing Direct TCP Connections vs Connection Pooling
across 5 operational dimensions:
1. Connection Acquisition
2. Raw SQL Execution (SELECT 1)
3. Vector Similarity Search (<=> pgvector cosine distance)
4. Result Mapping / Serialization
5. End-to-End Evidence Retrieval (find_by_id / search_by_vector)

Outputs comprehensive statistical summary (P50, P95, P99, Mean, StdDev, error count)
and PostgreSQL active connection counts before and after.
"""

from __future__ import annotations

import json
import os
import statistics
import sys
import time
from typing import Any, Callable, Dict, List

# Ensure terra-trace is on path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

import psycopg
from pgvector.psycopg import register_vector
from psycopg.rows import dict_row

from datetime import datetime, timezone

from packages.schemas.evidence import EvidenceRecord, ReviewStatus
from services.retrieval.repository_contract import (
    PostgresConnectionPoolManager,
    PostgresEvidenceRepository,
    get_test_database_url,
    sanitize_db_url,
)

CONNINFO = get_test_database_url() or "postgresql://postgres:postgres@127.0.0.1:2402/terra_ai_test"
ITERATIONS = 100


def get_pg_backend_connections() -> int:
    """Query pg_stat_activity to count open connections for this database."""
    with psycopg.connect(CONNINFO, autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT count(*) FROM pg_stat_activity WHERE datname = 'terra_ai_test';"
            )
            return cur.fetchone()[0]


def calculate_stats(timings_ms: List[float]) -> Dict[str, float]:
    if not timings_ms:
        return {"mean": 0.0, "std": 0.0, "p50": 0.0, "p95": 0.0, "p99": 0.0, "min": 0.0, "max": 0.0}
    sorted_t = sorted(timings_ms)
    n = len(sorted_t)
    p50 = sorted_t[int(n * 0.50)]
    p95 = sorted_t[min(int(n * 0.95), n - 1)]
    p99 = sorted_t[min(int(n * 0.99), n - 1)]
    mean = statistics.mean(sorted_t)
    std = statistics.stdev(sorted_t) if n > 1 else 0.0
    return {
        "mean": round(mean, 3),
        "std": round(std, 3),
        "p50": round(p50, 3),
        "p95": round(p95, 3),
        "p99": round(p99, 3),
        "min": round(sorted_t[0], 3),
        "max": round(sorted_t[-1], 3),
    }


def run_benchmark():
    print(f"================================================================================")
    print(f"TERRA TRACE — PHASE 17.2.4 DATABASE POOLING MICRO-BENCHMARK ({ITERATIONS} ITERATIONS)")
    print(f"PostgreSQL 18.6 / pgvector 0.8.6 on {sanitize_db_url(CONNINFO)}")
    print(f"================================================================================")

    # Clean pool state first
    PostgresConnectionPoolManager.close_all()

    initial_conns = get_pg_backend_connections()
    print(f"Initial PostgreSQL active backend connections: {initial_conns}")

    # Setup seed record for search tests
    seed_record = EvidenceRecord(
        evidence_id="ev_bench_seed_01",
        source_id="src_moh_bench",
        publisher="MOH Vietnam",
        raw_artifact_hash="b" * 64,
        entity_type="product_catalog",
        lot_or_barcode="LOT-BENCH-999",
        extracted_fields={"category": "pharmaceutical", "status": "approved"},
        review_status=ReviewStatus.RAW,
    )

    # Use direct repo to save seed record
    direct_repo = PostgresEvidenceRepository(db_url=CONNINFO, use_pool=False)
    pooled_repo = PostgresEvidenceRepository(db_url=CONNINFO, use_pool=True, pool_min_size=2, pool_max_size=10)
    
    # Save seed with 1536-dim vector embedding
    direct_repo.save(seed_record, embedding=[0.05] * 1536, allow_overwrite=True)

    # 1. Benchmark Connection Acquisition
    print("\n--- 1. Connection Acquisition Benchmark ---")
    direct_acq_timings = []
    direct_acq_errors = 0
    for _ in range(ITERATIONS):
        try:
            t0 = time.perf_counter()
            conn = psycopg.connect(CONNINFO)
            conn.close()
            t1 = time.perf_counter()
            direct_acq_timings.append((t1 - t0) * 1000)
        except Exception:
            direct_acq_errors += 1

    pooled_acq_timings = []
    pooled_acq_errors = 0
    pool = PostgresConnectionPoolManager.get_pool(CONNINFO, min_size=2, max_size=10)
    for _ in range(ITERATIONS):
        try:
            t0 = time.perf_counter()
            with pool.connection() as conn:
                pass
            t1 = time.perf_counter()
            pooled_acq_timings.append((t1 - t0) * 1000)
        except Exception:
            pooled_acq_errors += 1

    stats_direct_acq = calculate_stats(direct_acq_timings)
    stats_pooled_acq = calculate_stats(pooled_acq_timings)

    # 2. Benchmark Raw SQL Execution (SELECT 1)
    print("--- 2. Raw SQL Execution (SELECT 1) Benchmark ---")
    direct_sql_timings = []
    direct_sql_errors = 0
    for _ in range(ITERATIONS):
        try:
            t0 = time.perf_counter()
            with psycopg.connect(CONNINFO) as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT 1;")
                    _ = cur.fetchone()
            t1 = time.perf_counter()
            direct_sql_timings.append((t1 - t0) * 1000)
        except Exception:
            direct_sql_errors += 1

    pooled_sql_timings = []
    pooled_sql_errors = 0
    for _ in range(ITERATIONS):
        try:
            t0 = time.perf_counter()
            with pooled_repo._get_connection() as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT 1;")
                    _ = cur.fetchone()
            t1 = time.perf_counter()
            pooled_sql_timings.append((t1 - t0) * 1000)
        except Exception:
            pooled_sql_errors += 1

    stats_direct_sql = calculate_stats(direct_sql_timings)
    stats_pooled_sql = calculate_stats(pooled_sql_timings)

    # 3. Benchmark Vector Search (<=> pgvector cosine distance)
    print("--- 3. Vector Search (<=> 1536-dim) Benchmark ---")
    query_vector = [0.05] * 1536
    direct_vec_timings = []
    direct_vec_errors = 0
    for _ in range(ITERATIONS):
        try:
            t0 = time.perf_counter()
            with psycopg.connect(CONNINFO, row_factory=dict_row) as conn:
                register_vector(conn)
                with conn.cursor() as cur:
                    cur.execute(
                        "SELECT evidence_id, 1 - (vector_embedding <=> %s::vector) AS score FROM evidence_records ORDER BY vector_embedding <=> %s::vector LIMIT 5;",
                        (query_vector, query_vector),
                    )
                    _ = cur.fetchall()
            t1 = time.perf_counter()
            direct_vec_timings.append((t1 - t0) * 1000)
        except Exception:
            direct_vec_errors += 1

    pooled_vec_timings = []
    pooled_vec_errors = 0
    for _ in range(ITERATIONS):
        try:
            t0 = time.perf_counter()
            with pooled_repo._get_connection() as conn:
                with conn.cursor(row_factory=dict_row) as cur:
                    cur.execute(
                        "SELECT evidence_id, 1 - (vector_embedding <=> %s::vector) AS score FROM evidence_records ORDER BY vector_embedding <=> %s::vector LIMIT 5;",
                        (query_vector, query_vector),
                    )
                    _ = cur.fetchall()
            t1 = time.perf_counter()
            pooled_vec_timings.append((t1 - t0) * 1000)
        except Exception:
            pooled_vec_errors += 1

    stats_direct_vec = calculate_stats(direct_vec_timings)
    stats_pooled_vec = calculate_stats(pooled_vec_timings)

    # 4. Benchmark Result Mapping / Serialization
    print("--- 4. Result Mapping & Deserialization Benchmark ---")
    now_dt = datetime.now(timezone.utc)
    sample_row = (
        "ev_bench_seed_01",
        "src_moh_bench",
        None,
        "MOH Vietnam",
        "product_catalog",
        None,
        None,
        now_dt,
        None,
        None,
        "LOT-BENCH-999",
        None,
        "b" * 64,
        '{"category": "pharmaceutical", "status": "approved"}',
        "{}",
        "raw",
    )
    mapping_timings = []
    for _ in range(ITERATIONS * 10):
        t0 = time.perf_counter()
        _ = pooled_repo._row_to_record(sample_row)
        t1 = time.perf_counter()
        mapping_timings.append((t1 - t0) * 1000)
    stats_mapping = calculate_stats(mapping_timings)

    # 5. Benchmark End-to-End Repository Retrieval
    print("--- 5. End-to-End Repository Retrieval (find_by_id) Benchmark ---")
    direct_e2e_timings = []
    direct_e2e_errors = 0
    for _ in range(ITERATIONS):
        try:
            t0 = time.perf_counter()
            rec = direct_repo.find_by_id("ev_bench_seed_01")
            assert rec is not None
            t1 = time.perf_counter()
            direct_e2e_timings.append((t1 - t0) * 1000)
        except Exception:
            direct_e2e_errors += 1

    pooled_e2e_timings = []
    pooled_e2e_errors = 0
    for _ in range(ITERATIONS):
        try:
            t0 = time.perf_counter()
            rec = pooled_repo.find_by_id("ev_bench_seed_01")
            assert rec is not None
            t1 = time.perf_counter()
            pooled_e2e_timings.append((t1 - t0) * 1000)
        except Exception:
            pooled_e2e_errors += 1

    stats_direct_e2e = calculate_stats(direct_e2e_timings)
    stats_pooled_e2e = calculate_stats(pooled_e2e_timings)

    # Teardown seed
    direct_repo.delete("ev_bench_seed_01")

    # Final DB connections
    mid_conns = get_pg_backend_connections()
    pooled_repo.close()
    PostgresConnectionPoolManager.close_all()
    final_conns = get_pg_backend_connections()

    results = {
        "iterations": ITERATIONS,
        "connections": {
            "initial": initial_conns,
            "during_pooled": mid_conns,
            "after_close": final_conns,
        },
        "connection_acquisition": {
            "direct": {"stats": stats_direct_acq, "errors": direct_acq_errors},
            "pooled": {"stats": stats_pooled_acq, "errors": pooled_acq_errors},
            "speedup_mean": round(stats_direct_acq["mean"] / max(stats_pooled_acq["mean"], 0.001), 2),
            "speedup_p95": round(stats_direct_acq["p95"] / max(stats_pooled_acq["p95"], 0.001), 2),
        },
        "raw_sql_select1": {
            "direct": {"stats": stats_direct_sql, "errors": direct_sql_errors},
            "pooled": {"stats": stats_pooled_sql, "errors": pooled_sql_errors},
            "speedup_mean": round(stats_direct_sql["mean"] / max(stats_pooled_sql["mean"], 0.001), 2),
            "speedup_p95": round(stats_direct_sql["p95"] / max(stats_pooled_sql["p95"], 0.001), 2),
        },
        "vector_search_1536dim": {
            "direct": {"stats": stats_direct_vec, "errors": direct_vec_errors},
            "pooled": {"stats": stats_pooled_vec, "errors": pooled_vec_errors},
            "speedup_mean": round(stats_direct_vec["mean"] / max(stats_pooled_vec["mean"], 0.001), 2),
            "speedup_p95": round(stats_direct_vec["p95"] / max(stats_pooled_vec["p95"], 0.001), 2),
        },
        "result_mapping": {
            "iterations": ITERATIONS * 10,
            "stats": stats_mapping,
        },
        "end_to_end_find_by_id": {
            "direct": {"stats": stats_direct_e2e, "errors": direct_e2e_errors},
            "pooled": {"stats": stats_pooled_e2e, "errors": pooled_e2e_errors},
            "speedup_mean": round(stats_direct_e2e["mean"] / max(stats_pooled_e2e["mean"], 0.001), 2),
            "speedup_p95": round(stats_direct_e2e["p95"] / max(stats_pooled_e2e["p95"], 0.001), 2),
        },
    }

    print("\n" + "=" * 80)
    print("BENCHMARK SUMMARY RESULTS (ms)")
    print("=" * 80)
    print(f"{'Metric':<32} | {'Direct P50':<10} | {'Direct P95':<10} | {'Pooled P50':<10} | {'Pooled P95':<10} | {'Speedup':<8}")
    print("-" * 80)
    print(f"{'1. Connection Acquisition':<32} | {stats_direct_acq['p50']:<10.2f} | {stats_direct_acq['p95']:<10.2f} | {stats_pooled_acq['p50']:<10.2f} | {stats_pooled_acq['p95']:<10.2f} | {results['connection_acquisition']['speedup_p95']:<8.1f}x")
    print(f"{'2. Raw SQL (SELECT 1)':<32} | {stats_direct_sql['p50']:<10.2f} | {stats_direct_sql['p95']:<10.2f} | {stats_pooled_sql['p50']:<10.2f} | {stats_pooled_sql['p95']:<10.2f} | {results['raw_sql_select1']['speedup_p95']:<8.1f}x")
    print(f"{'3. Vector Search (1536-dim)':<32} | {stats_direct_vec['p50']:<10.2f} | {stats_direct_vec['p95']:<10.2f} | {stats_pooled_vec['p50']:<10.2f} | {stats_pooled_vec['p95']:<10.2f} | {results['vector_search_1536dim']['speedup_p95']:<8.1f}x")
    print(f"{'4. End-to-End find_by_id':<32} | {stats_direct_e2e['p50']:<10.2f} | {stats_direct_e2e['p95']:<10.2f} | {stats_pooled_e2e['p50']:<10.2f} | {stats_pooled_e2e['p95']:<10.2f} | {results['end_to_end_find_by_id']['speedup_p95']:<8.1f}x")
    print("-" * 80)
    print(f"Result mapping deserialization latency: P50={stats_mapping['p50']}ms, P95={stats_mapping['p95']}ms, Mean={stats_mapping['mean']}ms")
    print(f"Backend connections: Initial={initial_conns}, Active Pooled={mid_conns}, Clean Shutdown={final_conns}")
    print("=" * 80)

    # Save benchmark results to json
    os.makedirs("terra-trace/reports/phase17_2_4", exist_ok=True)
    out_file = "terra-trace/reports/phase17_2_4/benchmark_pooling_results.json"
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)
    print(f"Benchmark results successfully saved to: {out_file}")
    return results


if __name__ == "__main__":
    run_benchmark()
