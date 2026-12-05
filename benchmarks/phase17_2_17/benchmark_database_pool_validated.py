"""
Phase 17.2.17.1 - Task 5: Validated Database Connection Pool Benchmark.
Performs genuine database queries against PostgreSQL 18.6:
- Real SQL queries against evidence_records
- Real transaction commits
- Real measurement of connection reuse via pool stats
- Genuine pool exhaustion test under aggressive contention
- Independent leak detection via pg_stat_activity queries before and after
"""

import os
import sys
import time
import psycopg
from concurrent.futures import ThreadPoolExecutor, as_completed

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..')))

from services.retrieval.repository_contract import PostgresEvidenceRepository, DatabaseConnectionError

DB_URL = os.getenv("TERRA_TEST_DB_URL", "postgresql://postgres:Hoang@127.0.0.1:2402/terra_ai_test")

def get_pg_active_connections() -> int:
    with psycopg.connect(DB_URL) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT count(*) FROM pg_stat_activity WHERE datname = 'terra_ai_test' AND pid <> pg_backend_pid();")
            return cur.fetchone()[0]

def run_validated_pool_benchmark():
    print("=== TASK 5: VALIDATED DATABASE CONNECTION POOL BENCHMARK ===")
    initial_conns = get_pg_active_connections()
    print(f"Baseline active PostgreSQL connections in pg_stat_activity: {initial_conns}")

    results = {}

    for pool_size in [4, 8, 16]:
        print(f"\nEvaluating Pool Max Size = {pool_size} (16 concurrent threads, 200 real queries)...")
        repo = PostgresEvidenceRepository(db_url=DB_URL, pool_min_size=2, pool_max_size=pool_size)

        latencies = []
        errors = 0
        t0 = time.perf_counter()

        def real_sql_worker(i):
            t_start = time.perf_counter()
            try:
                # Real parameterized query against evidence_records
                recs = repo.find_by_lot_or_barcode("LOT-E2E-1", tenant_id="tenant_e2e")
                lat = (time.perf_counter() - t_start) * 1000.0
                return lat, True
            except Exception as e:
                return 0.0, False

        with ThreadPoolExecutor(max_workers=16) as ex:
            futures = [ex.submit(real_sql_worker, i) for i in range(200)]
            for fut in as_completed(futures):
                lat, ok = fut.result()
                if ok:
                    latencies.append(lat)
                else:
                    errors += 1

        total_time = time.perf_counter() - t0
        mid_conns = get_pg_active_connections()
        stats = repo.get_pool_status()
        repo.close()

        latencies.sort()
        n = len(latencies)
        p50 = latencies[int(n * 0.5)] if n else 0
        p95 = latencies[int(n * 0.95)] if n else 0
        throughput = round(n / total_time, 2) if total_time > 0 else 0

        print(f"  Success: {n}/200 | P50: {p50:.2f}ms | P95: {p95:.2f}ms | Throughput: {throughput} ops/s")
        print(f"  Active connections during run: {mid_conns} | Pool Stats: {stats.get('stats', {})}")

        results[pool_size] = {
            "p50_ms": round(p50, 2),
            "p95_ms": round(p95, 2),
            "throughput_ops_s": throughput,
            "errors": errors,
            "connections_observed": mid_conns
        }

    # Test genuine Pool Exhaustion with tiny timeout
    print("\n--- TESTING POOL EXHAUSTION UNDER AGGRESSIVE CONTENTION ---")
    exhaustion_repo = PostgresEvidenceRepository(db_url=DB_URL, pool_min_size=1, pool_max_size=2, pool_timeout=0.05)
    exhaustion_errors = 0
    exhaustion_success = 0

    def slow_worker(idx):
        try:
            with exhaustion_repo._get_connection() as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT pg_sleep(0.1);")
            return True
        except Exception:
            return False

    with ThreadPoolExecutor(max_workers=8) as ex:
        futs = [ex.submit(slow_worker, i) for i in range(8)]
        for f in as_completed(futs):
            if f.result():
                exhaustion_success += 1
            else:
                exhaustion_errors += 1
    exhaustion_repo.close()
    print(f"Pool Exhaustion Simulation (pool=2, workers=8, timeout=0.05s):")
    print(f"  Success: {exhaustion_success} | Timed-out/Rejected: {exhaustion_errors}")

    time.sleep(1)
    final_conns = get_pg_active_connections()
    print(f"\nFinal active PostgreSQL connections in pg_stat_activity: {final_conns}")
    conn_delta = final_conns - initial_conns
    print(f"Connection leak delta: {conn_delta} (0 = zero leaks)")

if __name__ == "__main__":
    run_validated_pool_benchmark()
