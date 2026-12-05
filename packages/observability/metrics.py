"""Thread-safe Operational Metrics Registry for Terra Trace."""

from __future__ import annotations

from collections import defaultdict, deque
import threading
from typing import Any, Deque, Dict, List


class MetricsRegistry:
    """In-process thread-safe metrics store tracking counters and bounded latency histograms."""

    def __init__(self, max_samples_per_metric: int = 1000) -> None:
        self._lock = threading.Lock()
        self._max_samples = max_samples_per_metric
        self._counters: Dict[str, int] = defaultdict(int)
        self._latencies: Dict[str, Deque[float]] = defaultdict(lambda: deque(maxlen=self._max_samples))
        self._gauges: Dict[str, Any] = {}

    def increment(self, name: str, value: int = 1) -> int:
        with self._lock:
            self._counters[name] += value
            return self._counters[name]

    def observe_latency(self, name: str, duration_ms: float) -> None:
        with self._lock:
            self._latencies[name].append(float(duration_ms))

    def set_gauge(self, name: str, value: Any) -> None:
        with self._lock:
            self._gauges[name] = value

    def get_counter(self, name: str) -> int:
        with self._lock:
            return self._counters.get(name, 0)

    def snapshot(self) -> Dict[str, Any]:
        with self._lock:
            latency_summary: Dict[str, Dict[str, float]] = {}
            for k, dq in self._latencies.items():
                if not dq:
                    continue
                vals: List[float] = sorted(dq)
                n = len(vals)
                latency_summary[k] = {
                    "count": float(n),
                    "min_ms": round(vals[0], 3),
                    "p50_ms": round(vals[int(0.50 * (n - 1))], 3),
                    "p95_ms": round(vals[int(0.95 * (n - 1))], 3),
                    "p99_ms": round(vals[int(0.99 * (n - 1))], 3),
                    "max_ms": round(vals[-1], 3),
                    "mean_ms": round(sum(vals) / n, 3),
                }
            return {
                "counters": dict(self._counters),
                "gauges": dict(self._gauges),
                "latencies": latency_summary,
            }

    def reset(self) -> None:
        with self._lock:
            self._counters.clear()
            self._latencies.clear()
            self._gauges.clear()


metrics_registry = MetricsRegistry()
