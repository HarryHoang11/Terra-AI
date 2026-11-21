"""Advanced SSRF & Outbound HTTP Pipeline Verification Suite.

Validates:
1. Rejection of IPv4-mapped IPv6 literals (e.g. [::ffff:127.0.0.1], [::ffff:169.254.169.254]).
2. Outbound redirect interception to restricted/private IP addresses.
3. Excessive redirect chain truncation.
4. Streaming response byte limit enforcement (> 5MB).
5. Socket connect/read timeout enforcement (> 5.0s).
"""

import io
import socket
from unittest.mock import MagicMock, patch
import urllib.error
import pytest

from packages.security.url_validator import SecureURLValidator
from packages.security.http_fetcher import (
    SafeHTTPFetcher,
    SSRFSecurityViolation,
    ResponseTooLargeError,
    FetchTimeoutError,
    ExcessiveRedirectsError,
)


@pytest.fixture
def validator():
    return SecureURLValidator()


@pytest.fixture
def fetcher():
    return SafeHTTPFetcher(max_bytes=1024 * 1024, timeout=2.0, max_redirects=2)


# =====================================================================
# 1. IPv4-Mapped IPv6 and Alternative Representation Tests
# =====================================================================

def test_ipv4_mapped_ipv6_loopback_rejected(validator):
    """Ensure [::ffff:127.0.0.1] loopback literal is blocked."""
    url = "http://[::ffff:127.0.0.1]:8080/admin"
    res = validator.validate_url(url, resolve_dns=False)
    assert not res.is_valid
    assert "private, loopback, or metadata network" in res.reason or "belongs to" in res.reason


def test_ipv4_mapped_ipv6_metadata_rejected(validator):
    """Ensure [::ffff:169.254.169.254] cloud metadata literal is blocked."""
    url = "http://[::ffff:169.254.169.254]/latest/meta-data/"
    res = validator.validate_url(url, resolve_dns=False)
    assert not res.is_valid


def test_ipv4_mapped_ipv6_rfc1918_rejected(validator):
    """Ensure [::ffff:10.0.0.1] private network literal is blocked."""
    url = "http://[::ffff:10.0.0.1]/internal"
    res = validator.validate_url(url, resolve_dns=False)
    assert not res.is_valid


def test_integer_ip_representation_rejected(validator):
    """Ensure integer-encoded IP 2130706433 (127.0.0.1) is blocked."""
    url = "http://2130706433/sensitive"
    res = validator.validate_url(url, resolve_dns=False)
    assert not res.is_valid


# =====================================================================
# 2. Outbound HTTP Fetcher: SSRF & Redirect Interception
# =====================================================================

def test_fetcher_blocks_direct_private_ip_pre_request(fetcher):
    """Fetcher must fail-closed before any socket connection to private IP."""
    with pytest.raises(SSRFSecurityViolation) as exc_info:
        fetcher.fetch("http://192.168.1.1/router-login")
    assert "rejected by SSRF guard" in str(exc_info.value)


def test_fetcher_blocks_redirect_to_restricted_ip(fetcher):
    """Fetcher must intercept redirect chains pointing to internal metadata/loopback."""
    # Mocking initial public request returning 302 redirect to metadata
    mock_redirect_response = MagicMock()
    mock_redirect_response.status = 302
    mock_redirect_response.headers = {"Location": "http://169.254.169.254/latest/meta-data/"}
    mock_redirect_response.read.return_value = b""

    with patch.object(fetcher.url_validator, "validate_url") as mock_val:
        # First call for initial public URL passes, second call for redirect target fails
        mock_val.side_effect = [
            MagicMock(is_valid=True),
            MagicMock(is_valid=False, reason="Direct IP '169.254.169.254' belongs to metadata network."),
        ]

        with patch("urllib.request.build_opener") as mock_build:
            mock_opener = MagicMock()
            mock_opener.open.return_value.__enter__.return_value = mock_redirect_response
            mock_build.return_value = mock_opener

            with pytest.raises(SSRFSecurityViolation) as exc_info:
                fetcher.fetch("https://public-evidence-portal.org/item/1")

            assert "rejected by SSRF guard" in str(exc_info.value)
            assert "169.254.169.254" in str(exc_info.value)


def test_fetcher_blocks_excessive_redirects(fetcher):
    """Fetcher must truncate redirect loops exceeding limit."""
    mock_redirect_response = MagicMock()
    mock_redirect_response.status = 301
    mock_redirect_response.headers = {"Location": "https://public-evidence-portal.org/step"}
    mock_redirect_response.read.return_value = b""

    with patch.object(fetcher.url_validator, "validate_url", return_value=MagicMock(is_valid=True)):
        with patch("urllib.request.build_opener") as mock_build:
            mock_opener = MagicMock()
            mock_opener.open.return_value.__enter__.return_value = mock_redirect_response
            mock_build.return_value = mock_opener

            with pytest.raises(ExcessiveRedirectsError):
                fetcher.fetch("https://public-evidence-portal.org/step", max_redirects=2)


# =====================================================================
# 3. Resource Limiting: Byte Threshold & Socket Timeout
# =====================================================================

def test_fetcher_enforces_byte_limit(fetcher):
    """Fetcher must terminate and close connection when response exceeds max_bytes."""
    # Chunk size is 64KB (65536 bytes). Mock stream sending 100KB chunks when limit is 128KB.
    mock_response = MagicMock()
    mock_response.status = 200
    mock_response.headers = {"Content-Type": "application/json"}
    # Yield 3 chunks of 64KB = 192KB > limit of 100KB
    mock_response.read.side_effect = [b"A" * 65536, b"B" * 65536, b""]

    with patch.object(fetcher.url_validator, "validate_url", return_value=MagicMock(is_valid=True)):
        with patch("urllib.request.build_opener") as mock_build:
            mock_opener = MagicMock()
            mock_opener.open.return_value.__enter__.return_value = mock_response
            mock_build.return_value = mock_opener

            with pytest.raises(ResponseTooLargeError) as exc_info:
                fetcher.fetch("https://public-evidence-portal.org/huge-dump", max_bytes=100000)

            assert "exceeded byte limit" in str(exc_info.value)


def test_fetcher_enforces_timeout(fetcher):
    """Fetcher must raise FetchTimeoutError when socket times out."""
    with patch.object(fetcher.url_validator, "validate_url", return_value=MagicMock(is_valid=True)):
        with patch("urllib.request.build_opener") as mock_build:
            mock_opener = MagicMock()
            mock_opener.open.side_effect = socket.timeout("timed out")
            mock_build.return_value = mock_opener

            with pytest.raises(FetchTimeoutError) as exc_info:
                fetcher.fetch("https://public-evidence-portal.org/slow", timeout=1.0)

            assert "timed out" in str(exc_info.value)


def test_fetcher_successful_fetch(fetcher):
    """Fetcher must return FetchResult on safe, compliant response."""
    mock_response = MagicMock()
    mock_response.status = 200
    mock_response.headers = {"Content-Type": "application/json"}
    mock_response.read.side_effect = [b'{"recall": "valid"}', b""]

    with patch.object(fetcher.url_validator, "validate_url", return_value=MagicMock(is_valid=True)):
        with patch("urllib.request.build_opener") as mock_build:
            mock_opener = MagicMock()
            mock_opener.open.return_value.__enter__.return_value = mock_response
            mock_build.return_value = mock_opener

            res = fetcher.fetch("https://public-evidence-portal.org/api/status")
            assert res.status_code == 200
            assert res.body == b'{"recall": "valid"}'
            assert res.content_length == len(b'{"recall": "valid"}')


# =====================================================================
# 4. Phase 3 Advanced SSRF Hardening Vectors
# =====================================================================

def test_embedded_userinfo_rejected(validator):
    """Ensure URLs with user:pass@host are rejected."""
    url = "https://admin:secret123@legit-evidence.org/data"
    res = validator.validate_url(url, resolve_dns=False)
    assert not res.is_valid
    assert "userinfo" in res.reason.lower()


def test_trailing_dot_hostname_rejected(validator):
    """Ensure trailing dot localhost. or private host is blocked."""
    res1 = validator.validate_url("http://localhost./status", resolve_dns=False)
    assert not res1.is_valid
    assert "prohibited" in res1.reason.lower()


def test_dangerous_internal_ports_rejected(validator):
    """Ensure dangerous internal services (Redis 6379, Postgres 5432, SSH 22) are rejected."""
    for port in [22, 5432, 6379, 27017]:
        url = f"http://93.184.216.34:{port}/data"
        res = validator.validate_url(url, resolve_dns=False)
        assert not res.is_valid
        assert "restricted port" in res.reason.lower()


def test_fetcher_detects_redirect_loop(fetcher):
    """Ensure circular redirect chains (A -> B -> A) are aborted with ExcessiveRedirectsError."""
    # Hop 1 redirects to Hop 2, Hop 2 redirects back to Hop 1
    resp1 = MagicMock()
    resp1.status = 302
    resp1.headers = {"Location": "https://public-evidence-portal.org/hop2"}
    resp1.read.return_value = b""

    resp2 = MagicMock()
    resp2.status = 302
    resp2.headers = {"Location": "https://public-evidence-portal.org/hop1"}
    resp2.read.return_value = b""

    with patch.object(fetcher.url_validator, "validate_url", return_value=MagicMock(is_valid=True)):
        with patch("urllib.request.build_opener") as mock_build:
            mock_opener = MagicMock()
            mock_opener.open.return_value.__enter__.side_effect = [resp1, resp2, resp1]
            mock_build.return_value = mock_opener

            with pytest.raises(ExcessiveRedirectsError) as exc_info:
                fetcher.fetch("https://public-evidence-portal.org/hop1", max_redirects=5)

            assert "Redirect loop detected" in str(exc_info.value)


def test_fetcher_strips_auth_header_on_cross_origin_redirect(fetcher):
    """Ensure sensitive Authorization/Cookie headers are stripped on cross-origin redirects."""
    # Origin 1 redirects to Origin 2
    resp1 = MagicMock()
    resp1.status = 302
    resp1.headers = {"Location": "https://other-domain.org/landing"}
    resp1.read.return_value = b""

    resp2 = MagicMock()
    resp2.status = 200
    resp2.headers = {"Content-Type": "application/json"}
    resp2.read.side_effect = [b'{"ok": true}', b""]

    captured_requests = []

    def fake_open(req, timeout):
        captured_requests.append(req)
        mock_ctx = MagicMock()
        mock_ctx.__enter__.return_value = resp1 if len(captured_requests) == 1 else resp2
        return mock_ctx

    with patch.object(fetcher.url_validator, "validate_url", return_value=MagicMock(is_valid=True)):
        with patch("urllib.request.build_opener") as mock_build:
            mock_opener = MagicMock()
            mock_opener.open.side_effect = fake_open
            mock_build.return_value = mock_opener

            headers = {"Authorization": "Bearer secret-token-123", "User-Agent": "Terra"}
            fetcher.fetch("https://origin1.org/start", headers=headers)

            assert len(captured_requests) == 2
            # Second request to other-domain.org must NOT have Authorization header
            assert "Authorization" not in captured_requests[1].headers


def test_fetcher_blocks_dns_rebinding_socket_peer(fetcher):
    """Ensure socket connecting to restricted IP post-DNS-resolution is blocked fail-closed."""
    mock_resp = MagicMock()
    mock_resp.status = 200
    mock_resp.headers = {"Content-Type": "text/html"}
    mock_resp.socket_peer_ip = "127.0.0.1"

    with patch.object(fetcher.url_validator, "validate_url", return_value=MagicMock(is_valid=True)):
        with patch("urllib.request.build_opener") as mock_build:
            mock_opener = MagicMock()
            mock_opener.open.return_value.__enter__.return_value = mock_resp
            mock_build.return_value = mock_opener

            with pytest.raises(SSRFSecurityViolation) as exc_info:
                fetcher.fetch("https://attacker-rebinding.org/data")

            assert "DNS rebinding detected" in str(exc_info.value)
            assert "127.0.0.1" in str(exc_info.value)


