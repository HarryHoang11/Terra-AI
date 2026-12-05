"""
Phase 17.2.17 - Benchmark ASGI Workers and Concurrency.
Executes multi-worker concurrency tests against the instrumented staging server.
Collects metrics across 1, 2, 4, 8 concurrency levels and exports to reports/phase17_2_17/concurrency_results.csv.
"""

import time
import httpx
import statistics
import csv
import json
import psutil
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..')))

from concurrent.futures import ThreadPoolExecutor, as_completed

BASE_URL = "http://127.0.0.1:8001"
HEADERS = {
    "Authorization": "Bearer staging-token-phase17-2-14",
    "X-Tenant-ID": "tenant_e2e",
    "Content-Type": "application/json"
}
PAYLOAD = {"query": "Kiểm tra an toàn lô hàng LOT-E2E-1", "lot": "LOT-E2E-1"}

def single_request(client):
    t0 = time.perf_counter()
    resp = client.post("/api/v1/verify", json=PAYLOAD, headers=HEADERS)
    lat_ms = (time.perf_counter() - t0) * 1000.0
    reasoning_ms = 0.0
    if resp.status_code == 200:
        try:
            reasoning_ms = resp.json().get("reasoning_ms", 0.0)
        except Exception:
            pass
    return lat_ms, reasoning_ms, resp.status_code

def benchmark_concurrency(worker_count: int, total_requests: int = 300):
    process = psutil.Process()
    cpu_before = psutil.cpu_percent(interval=None)
    latencies = []
    reasoning_latencies = []
    errors = 0

    t_start = time.perf_counter()

    def client_worker(n):
        wlats = []
        wrlats = []
        werrs = 0
        with httpx.Client(base_url=BASE_URL, timeout=30.0) as client:
            for _ in range(n):
                try:
                    lat, rlat, status = single_request(client)
                    if status == 200:
                        wlats.append(lat)
                        wrlats.append(rlat)
                    else:
                        werrs += 1
                except Exception:
                    werrs += 1
        return wlats, wrlats, werrs

    reqs_per_worker = total_requests // worker_count
    remainder = total_requests % worker_count
    counts = [reqs_per_worker + (1 if i < remainder else 0) for i in range(worker_count)]

    with ThreadPoolExecutor(max_workers=worker_count) as ex:
        futures = [ex.submit(client_worker, c) for c in counts]
        for fut in as_completed(futures):
            wlats, wrlats, werrs = fut.result()
            latencies.extend(wlats)
            reasoning_latencies.extend(wrlats)
            errors += werrs

    total_time = time.perf_counter() - t_start
    cpu_after = psutil.cpu_percent(interval=None)
    mem_mb = process.memory_info().rss / (1024 * 1024)

    latencies.sort()
    n = len(latencies)
    p50 = statistics.median(latencies) if n else 0
    p90 = latencies[int(n * 0.90)] if n else 0
    p95 = latencies[int(n * 0.95)] if n else 0
    p99 = latencies[int(n * 0.99)] if n else 0

    return {
        "concurrency_workers": worker_count,
        "total_requests": total_requests,
        "successful_requests": n,
        "failed_requests": errors,
        "error_rate_pct": round((errors / total_requests) * 100.0, 2),
        "p50_latency_ms": round(p50, 2),
        "p90_latency_ms": round(p90, 2),
        "p95_latency_ms": round(p95, 2),
        "p99_latency_ms": round(p99, 2),
        "min_latency_ms": round(min(latencies), 2) if n else 0,
        "max_latency_ms": round(max(latencies), 2) if n else 0,
        "avg_server_reasoning_ms": round(statistics.mean(reasoning_latencies), 2) if reasoning_latencies else 0,
        "throughput_req_per_s": round(n / total_time, 2) if total_time > 0 else 0,
        "total_duration_s": round(total_time, 2),
        "cpu_utilization_pct": round((cpu_before + cpu_after) / 2.0, 1),
        "memory_rss_mb": round(mem_mb, 1),
    }

def main():
    print("=== WORKSTREAM D: ASGI WORKERS CONCURRENCY BENCHMARK ===")
    # Warm-up
    print("Executing 20 warm-up requests...")
    with httpx.Client(base_url=BASE_URL, timeout=30.0) as c:
        for _ in range(20):
            c.post("/api/v1/verify", json=PAYLOAD, headers=HEADERS)

    results = []
    for w in [1, 2, 4, 8]:
        print(f"\nBenchmarking Concurrency = {w} workers (300 requests)...")
        r = benchmark_concurrency(worker_count=w, total_requests=300)
        results.append(r)
        print(f"  Success: {r['successful_requests']}/{r['total_requests']} (Errors: {r['error_rate_pct']}%)")
        print(f"  P50: {r['p50_latency_ms']}ms | P95: {r['p95_latency_ms']}ms | P99: {r['p99_latency_ms']}ms")
        print(f"  Throughput: {r['throughput_req_per_s']} req/s | Max Latency: {r['max_latency_ms']}ms")

    out_csv = os.path.join(os.path.dirname(__file__), "..", "..", "reports", "phase17_2_17", "concurrency_results.csv")
    os.makedirs(os.path.dirname(out_csv), exist_ok=True)
    with open(out_csv, mode="w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(results[0].keys()))
        writer.writeheader()
        writer.writerows(results)
    print(f"\nResults successfully exported to: {out_csv}")

if __name__ == "__main__":
    main()
