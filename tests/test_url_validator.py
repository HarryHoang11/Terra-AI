"""Tests for Secure URL and SSRF Validator."""

import pytest
from packages.security.url_validator import SecureURLValidator


def test_public_https_url_passes():
    """Verify standard legitimate public URLs pass validation."""
    validator = SecureURLValidator()
    result = validator.validate_url("https://www.cpsc.gov/recalls", resolve_dns=False)
    assert result.is_valid is True
    assert "https://www.cpsc.gov/recalls" in result.normalized_url


def test_disallowed_schemes_rejected():
    """Verify non-HTTP/HTTPS schemes (file, ftp, gopher, javascript) are rejected."""
    validator = SecureURLValidator()
    disallowed = [
        "file:///etc/passwd",
        "file:///C:/Windows/win.ini",
        "ftp://internal.repo/data.json",
        "gopher://ancient.service",
        "javascript:alert(1)",
        "data:text/html,<html>test</html>",
    ]
    for url in disallowed:
        res = validator.validate_url(url, resolve_dns=False)
        assert res.is_valid is False
        assert "not allowed" in res.reason


def test_loopback_and_localhost_rejected():
    """Verify loopback addresses are strictly blocked."""
    validator = SecureURLValidator()
    loopbacks = [
        "http://localhost:8000/api",
        "http://127.0.0.1:8080",
        "http://127.0.0.2:9000",
        "http://[::1]:3000",
    ]
    for url in loopbacks:
        res = validator.validate_url(url, resolve_dns=False)
        assert res.is_valid is False
        assert "localhost" in res.reason or "private, loopback, or metadata" in res.reason


def test_cloud_metadata_service_rejected():
    """Verify AWS/GCP/Azure link-local metadata address (169.254.169.254) is blocked."""
    validator = SecureURLValidator()
    metadata_urls = [
        "http://169.254.169.254/latest/meta-data/",
        "http://169.254.169.254/computeMetadata/v1/",
        "http://169.254.1.1",
    ]
    for url in metadata_urls:
        res = validator.validate_url(url, resolve_dns=False)
        assert res.is_valid is False
        assert "private, loopback, or metadata" in res.reason


def test_private_subnets_rejected():
    """Verify RFC 1918 private subnets are blocked."""
    validator = SecureURLValidator()
    private_urls = [
        "http://10.0.0.1/admin",
        "http://10.255.255.255/",
        "http://192.168.1.1/router",
        "http://192.168.0.254",
        "http://172.16.0.1:5000",
        "http://172.31.255.255",
    ]
    for url in private_urls:
        res = validator.validate_url(url, resolve_dns=False)
        assert res.is_valid is False
        assert "private, loopback, or metadata" in res.reason


def test_url_length_limit():
    """Verify URLs longer than 2048 characters are rejected."""
    validator = SecureURLValidator()
    huge_url = "https://example.com/query?param=" + ("a" * 2100)
    res = validator.validate_url(huge_url, resolve_dns=False)
    assert res.is_valid is False
    assert "exceeds maximum length" in res.reason


def test_dns_resolution_catches_private_ip(monkeypatch):
    """Verify DNS resolution catching a hostname pointing to a private IP."""
    validator = SecureURLValidator()

    # Mock socket.getaddrinfo to simulate a domain resolving to 10.0.0.5 (DNS rebinding / private spoof)
    def mock_getaddrinfo(host, port, proto=0):
        return [(2, 1, 6, "", ("10.0.0.5", 80))]

    monkeypatch.setattr("socket.getaddrinfo", mock_getaddrinfo)
    res = validator.validate_url("https://malicious-internal-spoof.com/data", resolve_dns=True)
    assert res.is_valid is False
    assert "resolved to private/restricted IP" in res.reason

