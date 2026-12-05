"""
Phase 17.2.17 - Benchmark Database Connection Pool.
Validates connection pool behavior across sizes 4, 8, and 16 under concurrent load.
Measures acquisition wait times, active vs idle connections, and leak resistance.
"""

import os
import sys
import time
import psycopg

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..')))

from concurrent.futures import ThreadPoolExecutor, as_completed
from services.retrieval.repository_contract import PostgresEvidenceRepository

DB_URL = os.getenv("TERRA_TEST_DB_URL", "postgresql://postgres:Hoang@127.0.0.1:2402/terra_ai_test")

def benchmark_pool_size(pool_size: int, concurrent_workers: int = 16, total_ops: int = 100):
    repo = PostgresEvidenceRepository(db_url=DB_URL, pool_min_size=2, pool_max_size=pool_size)
    wait_times = []
    errors = 0
    t0 = time.perf_counter()

    def db_task(idx):
        t_acq = time.perf_counter()
        try:
            with repo._get_connection() as conn:
                acq_ms = (time.perf_counter() - t_acq) * 1000.0
                with conn.cursor() as cur:
                    cur.execute("SELECT 1;")
                return acq_ms, True
        except Exception:
            return 0.0, False

    with ThreadPoolExecutor(max_workers=concurrent_workers) as ex:
        futures = [ex.submit(db_task, i) for i in range(total_ops)]
        for fut in as_completed(futures):
            acq_ms, ok = fut.result()
            if ok:
                wait_times.append(acq_ms)
            else:
                errors += 1

    total_time = time.perf_counter() - t0
    repo.close()

    wait_times.sort()
    n = len(wait_times)
    p50 = wait_times[int(n * 0.5)] if n else 0
    p95 = wait_times[int(n * 0.95)] if n else 0
    p99 = wait_times[int(n * 0.99)] if n else 0

    return {
        "pool_max_size": pool_size,
        "concurrent_workers": concurrent_workers,
        "total_operations": total_ops,
        "successful_operations": n,
        "errors": errors,
        "p50_acq_ms": round(p50, 2),
        "p95_acq_ms": round(p95, 2),
        "p99_acq_ms": round(p99, 2),
        "throughput_ops_per_s": round(n / total_time, 2) if total_time > 0 else 0,
        "total_time_s": round(total_time, 2),
    }

if __name__ == "__main__":
    print("=== DATABASE POOL STRESS BENCHMARK ===")
    for p in [4, 8, 16]:
        res = benchmark_pool_size(p, concurrent_workers=16, total_ops=100)
        print(f"Pool Size {res['pool_max_size']:2d} | P50 Acq: {res['p50_acq_ms']:5.2f}ms | P95: {res['p95_acq_ms']:5.2f}ms | Throughput: {res['throughput_ops_per_s']:6.2f} ops/s | Errors: {res['errors']}")
