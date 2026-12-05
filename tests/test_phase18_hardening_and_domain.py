"""Phase 18 Architecture, Security Hardening, Observability, and Domain Numerical Tests."""

from __future__ import annotations

import ast
import json
import logging
import math
import os
from pathlib import Path
from typing import Dict, Set
import uuid

import pytest
from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Route
from starlette.testclient import TestClient

from apps.staging_app import SecurityMiddleware, app, metrics_registry
from packages.audit.storage_backend import PostgresAuditBackend
from packages.config.settings import sanitize_error_message, validate_sql_identifier
from packages.observability.logging import StructuredJSONFormatter, clear_correlation_id, set_correlation_id
from packages.schemas.exposure import (
    ExposureAssessmentStatus,
    ExposureMeasurement,
    ExposureRoute,
    ExposureScenario,
    ParameterOrigin,
)
from packages.security.kms_provider import FileBackedKMSProvider, KMSError
from services.exposure.engine import ExposureAssessmentEngine
from services.exposure.unit_converter import normalize_concentration, normalize_dose


def test_architecture_zero_substrate_inversions():
    """Verify substrate packages (config, schemas, security, audit, observability, db) never import from services/ or apps/."""
    root = Path(__file__).resolve().parent.parent
    substrate_dirs = ("config", "schemas", "security", "audit", "observability", "db")
    violations = []

    for sub in substrate_dirs:
        sub_path = root / "packages" / sub
        if not sub_path.exists():
            continue
        for py_file in sub_path.rglob("*.py"):
            tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        if alias.name.startswith(("services.", "apps.")) or alias.name in ("services", "apps"):
                            violations.append((str(py_file.relative_to(root)), alias.name))
                elif isinstance(node, ast.ImportFrom) and node.module:
                    if node.module.startswith(("services.", "apps.")) or node.module in ("services", "apps"):
                        violations.append((str(py_file.relative_to(root)), node.module))

    assert violations == [], f"Layer inversion detected in substrate packages: {violations}"


def test_sql_identifier_validation_blocks_injection():
    """Verify SQL identifier allowlisting rejects injection payloads in table names."""
    assert validate_sql_identifier("audit_log_entries") == "audit_log_entries"
    for bad in ("audit; DROP TABLE users;--", "123_starts_digit", "tbl-dash", "a" * 70, ""):
        with pytest.raises(ValueError):
            validate_sql_identifier(bad)
    with pytest.raises(ValueError):
        PostgresAuditBackend(db_url="postgresql://u:p@127.0.0.1:2402/db", table_name="audit; DROP TABLE x;", auto_init=False)


def test_production_kms_factory_fails_closed_for_file_provider(monkeypatch, tmp_path):
    """Verify production KMS factory rejects local/file providers and unconfigured AWS KMS."""
    from packages.security.kms_provider import KMSConfigurationError, create_kms_provider

    with pytest.raises(KMSConfigurationError, match="Production environment cannot use"):
        create_kms_provider(env="production", provider_type="file")

    monkeypatch.delenv("TERRA_AWS_KMS_KEY_ARN", raising=False)
    with pytest.raises(KMSConfigurationError, match="TERRA_AWS_KMS_KEY_ARN"):
        create_kms_provider(env="production", provider_type="aws")

    monkeypatch.setenv("TERRA_KMS_PASSPHRASE", "explicit-test-passphrase-18")
    kms_custom = FileBackedKMSProvider(storage_path=tmp_path / "env_ks.enc")
    monkeypatch.delenv("TERRA_KMS_PASSPHRASE", raising=False)
    kms_default = FileBackedKMSProvider(storage_path=tmp_path / "default_ks.enc")
    assert kms_custom._storage_key != kms_default._storage_key


def test_security_middleware_production_fail_closed(monkeypatch):
    """Verify SecurityMiddleware refuses fallback dev tokens when ENVIRONMENT=production and STAGING_API_KEYS unset."""
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.delenv("STAGING_API_KEYS", raising=False)
    monkeypatch.delenv("TERRA_ALLOW_DEV_TOKENS", raising=False)

    async def ping(request):
        return JSONResponse({"ok": True})

    mini_app = Starlette(routes=[Route("/api/ping", ping, methods=["POST"])])
    mini_app.add_middleware(SecurityMiddleware)
    client = TestClient(mini_app)

    # Hardcoded dev token MUST be rejected in production mode
    resp = client.post(
        "/api/ping",
        headers={"Authorization": "Bearer staging-token-phase17-2-14"},
        json={"q": "test"},
    )
    assert resp.status_code == 401


def test_security_middleware_tenant_binding_and_header_validation(monkeypatch):
    """Verify X-Tenant-ID format validation, cross-tenant key binding (403), and streaming body cap."""
    monkeypatch.setenv("ENVIRONMENT", "staging")
    monkeypatch.setenv("STAGING_API_KEYS", "key-alpha,key-beta")
    monkeypatch.setenv("TENANT_KEY_BINDINGS", json.dumps({"key-alpha": "tenant_alpha"}))

    async def echo(request):
        return JSONResponse({"tenant": request.state.tenant_id})

    mini_app = Starlette(routes=[Route("/api/echo", echo, methods=["POST"])])
    mini_app.add_middleware(SecurityMiddleware, max_request_bytes=128)
    client = TestClient(mini_app)

    # 1. Authorized matching tenant
    r_ok = client.post(
        "/api/echo",
        headers={"X-API-Key": "key-alpha", "X-Tenant-ID": "tenant_alpha", "X-Correlation-ID": "trace-p18-ok"},
        json={"a": 1},
    )
    assert r_ok.status_code == 200
    assert r_ok.headers["X-Correlation-ID"] == "trace-p18-ok"

    # 2. Cross-tenant spoofing rejected with 403
    r_spoof = client.post(
        "/api/echo",
        headers={"X-API-Key": "key-alpha", "X-Tenant-ID": "tenant_beta"},
        json={"a": 1},
    )
    assert r_spoof.status_code == 403

    # 3. Malformed tenant header rejected with 400
    r_bad_tenant = client.post(
        "/api/echo",
        headers={"X-API-Key": "key-beta", "X-Tenant-ID": "tenant; DROP TABLE"},
        json={"a": 1},
    )
    assert r_bad_tenant.status_code == 400

    # 4. Streaming body check enforces max_request_bytes even without Content-Length bypass
    def _chunked():
        yield b"x" * 200

    r_big = client.post(
        "/api/echo",
        headers={"X-API-Key": "key-beta", "X-Tenant-ID": "tenant_beta"},
        content=_chunked(),
    )
    assert r_big.status_code == 413


def test_staging_app_non_dict_json_and_metrics_auth():
    """Verify non-dict JSON returns 400 cleanly and /metrics requires authentication."""
    with TestClient(app) as client:
        assert client.get("/metrics").status_code == 401
        r_metrics = client.get("/metrics", headers={"Authorization": "Bearer staging-token-phase17-2-14"})
        assert r_metrics.status_code == 200
        mdata = r_metrics.json()
        assert "metrics" in mdata and "counters" in mdata["metrics"]

        r_list = client.post(
            "/api/v1/verify",
            headers={"Authorization": "Bearer staging-token-phase17-2-14"},
            json=["not", "a", "dict"],
        )
        assert r_list.status_code == 400
        assert "object" in r_list.json()["error"].lower() or "object" in r_list.json().get("error", "").lower()


def test_structured_logging_scrubs_secrets_and_propagates_correlation():
    """Verify JSON logs never emit secrets/tokens and include correlation_id."""
    formatter = StructuredJSONFormatter(service="terra-test", environment="test")
    tok = set_correlation_id("corr-secret-chk-99")
    try:
        record = logging.LogRecord(
            name="terra.test",
            level=logging.ERROR,
            pathname=__file__,
            lineno=1,
            msg="Failure connecting postgresql://postgres:SuperSecretPass99@db:5432/app key=AIzaSyDummyKeyValue12345678901234567890123",
            args=(),
            exc_info=None,
        )
        formatted = formatter.format(record)
        assert "SuperSecretPass99" not in formatted
        assert "AIzaSyDummyKeyValue" not in formatted
        parsed = json.loads(formatted)
        assert parsed["correlation_id"] == "corr-secret-chk-99"
        assert parsed["severity"] == "ERROR"
    finally:
        clear_correlation_id(tok)


def test_exposure_numerical_guards_against_nan_negative_and_zero_division():
    """Verify unit converter and ExposureAssessmentEngine guard against NaN/Inf/negative/ZeroDivisionError."""
    assert normalize_concentration(float("nan"), "mg/kg") == (None, None)
    assert normalize_concentration(float("inf"), "mg/kg") == (None, None)
    assert normalize_concentration(-5.0, "mg/kg") == (None, None)
    assert normalize_dose(-1.0, "mg/kg_bw/day") == (None, None)

    with pytest.raises(ValueError, match="Contact rate"):
        ExposureScenario(
            scenario_id="sc_bad_rate",
            subject_or_population="adult",
            substance_id="sub_1",
            exposure_pathway=ExposureRoute.INGESTION,
            contact_rate=-0.5,
        )

    # Zero duration years without explicit averaging_time_days must return INSUFFICIENT_DATA instead of ZeroDivisionError
    engine = ExposureAssessmentEngine()
    zero_dur_scenario = ExposureScenario(
        scenario_id="sc_zero_dur",
        subject_or_population="adult",
        substance_id="sub_e211",
        exposure_pathway=ExposureRoute.INGESTION,
        exposure_measurements=[
            ExposureMeasurement(
                measurement_id="m_zero",
                substance_id="sub_e211",
                concentration=10.0,
                unit="mg/kg",
                exposure_route=ExposureRoute.INGESTION,
                origin=ParameterOrigin.MEASURED,
                evidence_ids=["ev_1"],
            )
        ],
        body_weight_kg=60.0,
        contact_rate=0.5,
        exposure_duration_years=0.0,
    )
    res = engine.assess(zero_dur_scenario)
    assert res.assessment_status == ExposureAssessmentStatus.INSUFFICIENT_DATA
    assert "INVALID_DENOMINATOR" in res.uncertainty_factors
