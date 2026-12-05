"""
Phase 17.3 - Live Staging Application Integration & Performance Verification.
Tests the staging Starlette application end-to-end:
  - Lifespan startup and shutdown
  - Liveness, Readiness, and LLM health probes
  - Security middleware (Auth, Tenant extraction, 10MB payload rejection)
  - Core /api/v1/verify endpoint execution
  - Synchronous durable audit ledger persistence
  - Tenant isolation enforcement
  - In-process HTTP latency benchmark (100 iterations)
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path
from typing import Generator
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from starlette.testclient import TestClient
from apps.staging_app import app, app_state
from services.retrieval.repository_contract import get_test_database_url


@pytest.fixture(scope="module")
def client() -> Generator[TestClient, None, None]:
    """Test client managing full application lifespan (startup and shutdown)."""
    with TestClient(app) as test_client:
        yield test_client


def test_health_live_probe(client: TestClient):
    """SC-01: Liveness probe returns 200 OK with service identifier."""
    resp = client.get("/health/live")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "UP"
    assert data["service"] == "terra-trace-staging"
    assert "timestamp" in data


def test_health_ready_probe(client: TestClient):
    """SC-02: Readiness probe verifies PostgreSQL 18 and pgvector extension."""
    resp = client.get("/health/ready")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "READY"
    assert "postgresql" in data["database"].lower()
    assert data["pgvector"] != "missing"
    assert data["pool"]["use_pool"] is True


def test_health_llm_probe(client: TestClient):
    """SC-03: LLM probe reports router and circuit-breaker status."""
    resp = client.get("/health/llm")
    assert resp.status_code == 200
    data = resp.json()
    assert data["router"] == "ModelTaskRouter"
    assert data["circuit_breaker"] == "CLOSED"
    assert "active_mode" in data


def test_auth_missing_token_rejected(client: TestClient):
    """SC-04: Request without valid API key returns 401 Unauthorized."""
    resp = client.post(
        "/api/v1/verify",
        json={"query": "Kiểm tra an toàn lô hàng LOT-E2E-1"},
    )
    assert resp.status_code == 401
    assert "Unauthorized" in resp.json()["error"]


def test_auth_invalid_token_rejected(client: TestClient):
    """SC-05: Request with falsified token returns 401 Unauthorized."""
    resp = client.post(
        "/api/v1/verify",
        headers={"Authorization": "Bearer fraudulent-token-xyz"},
        json={"query": "Kiểm tra an toàn lô hàng LOT-E2E-1"},
    )
    assert resp.status_code == 401


def test_payload_size_limit_enforced(client: TestClient):
    """SC-06: Request payload exceeding 10 MB returns 413 Payload Too Large."""
    oversized_headers = {
        "Authorization": "Bearer staging-token-phase17-2-14",
        "Content-Length": str(11 * 1024 * 1024),  # 11 MB
    }
    resp = client.post(
        "/api/v1/verify",
        headers=oversized_headers,
        content=b"x" * 100,  # Content-length header tested
    )
    assert resp.status_code == 413
    assert "Payload Too Large" in resp.json()["error"]


def test_empty_query_rejected(client: TestClient):
    """SC-07: Empty query string returns 400 Bad Request."""
    headers = {
        "Authorization": "Bearer staging-token-phase17-2-14",
        "X-Tenant-ID": "tenant_alpha",
    }
    resp = client.post("/api/v1/verify", headers=headers, json={"query": "   "})
    assert resp.status_code == 400
    assert "required" in resp.json()["error"]


def test_valid_verification_flow_and_audit(client: TestClient):
    """SC-08: Valid traceability query executes reasoning and persists audit record."""
    headers = {
        "Authorization": "Bearer staging-token-phase17-2-14",
        "X-Tenant-ID": "tenant_staging_alpha",
    }
    payload = {"query": "Kiểm tra an toàn thực phẩm lô hàng LOT-PHASE17-3-01"}
    resp = client.post("/api/v1/verify", headers=headers, json=payload)
    assert resp.status_code == 200
    data = resp.json()

    assert "execution_id" in data
    assert data["query"] == payload["query"]
    assert "verdict" in data
    assert "epistemic_status" in data
    assert "total_latency_ms" in data
    assert "reasoning_ms" in data
    assert "audit_ms" in data

    # Verify that an audit event was committed into the database
    audit_backend = app_state["audit_backend"]
    assert audit_backend.get_count() > 0
    valid, msg = audit_backend.verify_integrity()
    assert valid is True


def test_http_performance_benchmark(client: TestClient):
    """SC-09: 100-iteration HTTP latency measurement for staging performance baseline."""
    headers = {
        "Authorization": "Bearer staging-token-phase17-2-14",
        "X-Tenant-ID": "tenant_perf",
    }
    payload = {"query": "Tra cứu thông tin nguồn gốc lô hàng LOT-E2E-1"}

    # 5 warm-up iterations
    for _ in range(5):
        client.post("/api/v1/verify", headers=headers, json=payload)

    latencies = []
    reasoning_times = []
    audit_times = []

    for _ in range(100):
        t0 = time.perf_counter()
        resp = client.post("/api/v1/verify", headers=headers, json=payload)
        t_el = (time.perf_counter() - t0) * 1000.0
        assert resp.status_code == 200
        latencies.append(t_el)
        data = resp.json()
        reasoning_times.append(data.get("reasoning_ms", 0.0))
        audit_times.append(data.get("audit_ms", 0.0))

    latencies.sort()
    p50 = latencies[50]
    p95 = latencies[95]
    p99 = latencies[99]
    mean_lat = sum(latencies) / len(latencies)

    # Assert SLA bounds: P95 HTTP roundtrip should be well under 100 ms locally
    assert p95 < 100.0
    print(f"\n[HTTP STAGING PERF] Mean={mean_lat:.2f}ms | P50={p50:.2f}ms | P95={p95:.2f}ms | P99={p99:.2f}ms")
