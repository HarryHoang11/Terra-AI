"""
Phase 17.5 - Extended Concurrency & Performance Benchmark.
Executes controlled concurrent workloads across 1, 5, 10, 25 workers.
Measures:
- Latency percentiles (P50, P90, P95, P99, Min, Mean, Max)
- Overall throughput (writes / second)
- Connection pool statistics (queue depth, pool size)
- System resource utilization (Process RSS memory, CPU usage)
- Cryptographic hash-chain integrity verification post-run
Exports machine-readable metrics to performance_results.json.
"""

import os
import sys
from pathlib import Path

# Ensure repository root is on sys.path
REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import time
import json
import uuid
import psutil
import psycopg
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Dict, Any, List

from packages.audit.storage_backend import (
    PostgresAuditBackend,
    get_audit_ledger_ddl,
)
from packages.audit.privacy_logger import PrivacyAuditLogger

DB_URL = os.getenv(
    "TERRA_AUDIT_DB_URL",
    os.getenv("TERRA_TEST_DB_URL", "postgresql://postgres:Hoang@127.0.0.1:2402/terra_ai_test")
)

CONCURRENCY_TIERS = [1, 5, 10, 25]
OPS_PER_WORKER = {
    1: 50,
    5: 20,    # 100 total
    10: 20,   # 200 total
    25: 16,   # 400 total
}


def run_benchmark_tier(concurrency: int, total_ops_per_worker: int) -> Dict[str, Any]:
    table_name = f"bench_perf_{concurrency}w_{uuid.uuid4().hex[:6]}"
    ddl = get_audit_ledger_ddl(table_name)

    # Initialize isolated table
    with psycopg.connect(DB_URL) as conn:
        with conn.cursor() as cur:
            cur.execute(ddl)
        conn.commit()

    # Create pooled backend sized for Cloud SQL equivalence (pool_max=15)
    backend = PostgresAuditBackend(
        db_url=DB_URL,
        table_name=table_name,
        use_pool=True,
        pool_min_size=2,
        pool_max_size=15,
        pool_timeout=10.0,
    )
    logger = PrivacyAuditLogger(backend=backend)

    process = psutil.Process()
    cpu_before = process.cpu_percent(interval=None)
    mem_before_mb = process.memory_info().rss / (1024 * 1024)

    latencies: List[float] = []

    def worker_task(worker_id: int):
        thread_latencies = []
        for i in range(total_ops_per_worker):
            rid = f"bench-{concurrency}w-t{worker_id}-i{i}-{uuid.uuid4().hex[:6]}"
            payload = f"Audit payload for tier {concurrency} worker {worker_id} iter {i}"
            t0 = time.perf_counter()
            logger.record_event(
                request_id=rid,
                component="benchmark_runner",
                raw_text=payload,
                metadata={"concurrency": concurrency, "worker": worker_id, "iter": i},
            )
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            thread_latencies.append(elapsed_ms)
        return thread_latencies

    start_wall = time.perf_counter()
    with ThreadPoolExecutor(max_workers=concurrency) as executor:
        futures = [executor.submit(worker_task, w) for w in range(concurrency)]
        for f in as_completed(futures):
            latencies.extend(f.result())
    total_duration_sec = time.perf_counter() - start_wall

    cpu_after = process.cpu_percent(interval=None)
    mem_after_mb = process.memory_info().rss / (1024 * 1024)

    latencies.sort()
    n = len(latencies)
    p50 = latencies[int(n * 0.50)]
    p90 = latencies[int(n * 0.90)]
    p95 = latencies[int(n * 0.95)]
    p99 = latencies[min(int(n * 0.99), n - 1)]
    min_lat = latencies[0]
    max_lat = latencies[-1]
    mean_lat = sum(latencies) / n
    throughput = n / total_duration_sec if total_duration_sec > 0 else 0.0

    # Verify integrity and sequence continuity
    integrity_valid, integrity_msg = backend.verify_integrity()
    pool_stats = backend.get_pool_status()

    # Teardown isolated table
    backend.close()
    with psycopg.connect(DB_URL) as conn:
        with conn.cursor() as cur:
            cur.execute(f"DROP TABLE IF EXISTS {table_name} CASCADE;")
            cur.execute(f"DROP FUNCTION IF EXISTS prevent_{table_name}_modification CASCADE;")
        conn.commit()

    return {
        "concurrency": concurrency,
        "total_requests": n,
        "total_duration_seconds": round(total_duration_sec, 4),
        "throughput_writes_per_sec": round(throughput, 2),
        "latency_ms": {
            "min": round(min_lat, 3),
            "mean": round(mean_lat, 3),
            "max": round(max_lat, 3),
            "p50": round(p50, 3),
            "p90": round(p90, 3),
            "p95": round(p95, 3),
            "p99": round(p99, 3),
        },
        "resources": {
            "rss_memory_mb_before": round(mem_before_mb, 2),
            "rss_memory_mb_after": round(mem_after_mb, 2),
            "rss_delta_mb": round(mem_after_mb - mem_before_mb, 2),
            "cpu_percent": round(cpu_after, 2),
        },
        "hash_chain_valid": integrity_valid,
        "hash_chain_message": integrity_msg,
        "pool_metrics": pool_stats.get("stats", {}),
    }


def main():
    print("================================================================")
    print("TERRA TRACE - PHASE 17.5 EXTENDED CONCURRENCY BENCHMARK")
    print("================================================================")
    print(f"PostgreSQL target: {DB_URL}")
    print(f"Concurrency tiers: {CONCURRENCY_TIERS}")

    results = {
        "benchmark_suite": "Phase 17.5 Extended Concurrency Benchmark",
        "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "tiers": [],
        "summary": {},
    }

    for c in CONCURRENCY_TIERS:
        ops = OPS_PER_WORKER[c]
        print(f"\nRunning tier: Concurrency={c}, Ops/Worker={ops}, Total Ops={c * ops}...")
        tier_data = run_benchmark_tier(concurrency=c, total_ops_per_worker=ops)
        print(f"  -> Throughput: {tier_data['throughput_writes_per_sec']} writes/sec")
        print(f"  -> Latency (ms): Mean={tier_data['latency_ms']['mean']}, P50={tier_data['latency_ms']['p50']}, P95={tier_data['latency_ms']['p95']}, P99={tier_data['latency_ms']['p99']}")
        print(f"  -> Hash chain integrity: {tier_data['hash_chain_valid']} ({tier_data['hash_chain_message']})")
        results["tiers"].append(tier_data)

    # Compute overall summary
    peak_throughput = max(t["throughput_writes_per_sec"] for t in results["tiers"])
    p99_max = max(t["latency_ms"]["p99"] for t in results["tiers"])
    all_chains_valid = all(t["hash_chain_valid"] for t in results["tiers"])

    results["summary"] = {
        "peak_throughput_writes_per_sec": peak_throughput,
        "worst_case_p99_latency_ms": p99_max,
        "all_hash_chains_valid": all_chains_valid,
        "sla_compliance_p95_under_100ms": all(t["latency_ms"]["p95"] < 100.0 for t in results["tiers"]),
    }

    out_file1 = "reports/phase17_5/performance_results.json"
    out_file2 = "D:/Terra_ai/reports/phase17_5/performance_results.json"

    with open(out_file1, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)

    try:
        with open(out_file2, "w", encoding="utf-8") as f:
            json.dump(results, f, indent=2)
    except Exception:
        pass

    print(f"\n[OK] Benchmark completed successfully. Saved to {out_file1} and {out_file2}")


if __name__ == "__main__":
    main()
