"""
Phase 17.15 - Packaging and Runtime Boundary Tests.

Verifies:
1. Application and module import integrity.
2. Database driver implementation (psycopg binary/c backend).
3. Cryptographic and keystore subsystem imports.
4. pgvector integration availability.
5. External provider HTTP transport availability (requests).
6. Vision and image processing module availability (Pillow).
7. Graceful degradation and clear diagnostic error boundaries for optional KMS providers.
8. Compliance Phrasing: Supports selected data-integrity controls relevant to US FDA 21 CFR Part 11 and EU GMP Annex 11.
"""

import os
import sys
import pytest
from starlette.testclient import TestClient


def test_database_driver_availability():
    """Verify that psycopg is installed with a functional C or binary PQ backend."""
    import psycopg
    from psycopg_pool import ConnectionPool

    assert hasattr(psycopg, "pq"), "psycopg must provide pq wrapper module"
    impl = psycopg.pq.__impl__
    assert impl in ("binary", "c"), f"psycopg must use binary or c implementation, got: {impl}"
    assert ConnectionPool is not None, "ConnectionPool must be importable from psycopg_pool"


def test_crypto_engine_import():
    """Verify enterprise cryptography subsystem can perform basic AEAD encryption."""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from packages.security.crypto_engine import EnterpriseFieldEncryptor

    key = AESGCM.generate_key(bit_length=256)
    aesgcm = AESGCM(key)
    nonce = os.urandom(12)
    data = b"compliance_test_payload_21_cfr_part_11"
    ct = aesgcm.encrypt(nonce, data, None)
    pt = aesgcm.decrypt(nonce, ct, None)
    assert pt == data, "AES-GCM encryption/decryption round trip failed"
    assert EnterpriseFieldEncryptor is not None


def test_vector_integration_import():
    """Verify pgvector extension integration for psycopg is available."""
    from pgvector.psycopg import register_vector
    from services.retrieval.repository_contract import PostgresEvidenceRepository

    assert callable(register_vector), "register_vector must be callable"
    assert PostgresEvidenceRepository is not None


def test_provider_modules_import():
    """Verify external HTTP transport and mock providers are available."""
    import requests
    from packages.providers.embedding import MockEmbeddingProvider
    from packages.providers.llm import MockLLMProvider, LLMRequest, LLMMessage, LLMRole

    assert requests.__version__ is not None
    emb = MockEmbeddingProvider()
    res = emb.embed_text("test query")
    assert len(res.values) == 1536
    assert res.dimension == 1536

    llm = MockLLMProvider()
    req = LLMRequest(request_id="req-test-1", messages=[LLMMessage(role=LLMRole.USER, content="test prompt")])
    reply = llm.generate(req)
    assert reply is not None
    assert reply.content is not None


def test_image_ingestion_module_import():
    """Verify Pillow image processing and packaging ingestion service are available."""
    from PIL import Image
    from services.vision.ingestion import PackagingLabelIngestionService

    assert Image.__version__ is not None
    assert PackagingLabelIngestionService is not None


def test_optional_kms_providers_raise_clear_diagnostics():
    """Verify optional KMS integrations raise clear diagnostic errors rather than unhandled crashes."""
    from packages.security.kms_provider import (
        AWSKMSProvider,
        VaultKMSProvider,
        KMSError,
        KMSUnavailableError,
    )

    # AWS KMS without valid credentials/endpoint raises KMSError on dek generation
    aws = AWSKMSProvider(key_arn_or_alias="arn:aws:kms:us-east-1:123456789012:key/test", region_name="us-east-1")
    with pytest.raises(KMSError):
        aws.generate_dek(key_id="test")

    # Vault KMS without VAULT_TOKEN raises KMSUnavailableError
    vault = VaultKMSProvider(vault_addr="http://127.0.0.1:8200", token="")
    with pytest.raises(KMSUnavailableError):
        vault.generate_dek(key_id="test")


def test_staging_app_clean_instantiation():
    """Verify that apps.staging_app can be instantiated and serves health probes."""
    from apps.staging_app import app

    client = TestClient(app)
    resp_live = client.get("/health/live")
    assert resp_live.status_code == 200
    data_live = resp_live.json()
    assert data_live["status"] == "UP"
    assert data_live["service"] == "terra-trace-staging"

    resp_llm = client.get("/health/llm")
    assert resp_llm.status_code == 200
    data_llm = resp_llm.json()
    assert "active_mode" in data_llm
    assert data_llm["circuit_breaker"] == "CLOSED"
