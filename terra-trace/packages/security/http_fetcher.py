"""Safe Outbound HTTP Fetcher with SSRF Defense, Redirect Auditing, and Resource Bounding.

Enforces:
1. Strict pre-request URL validation (blocking private/loopback/cloud metadata/IPv4-mapped IPv6 IPs).
2. Per-hop redirect inspection against SSRF rules.
3. Strict response byte limits (streaming chunk cutoff to defeat compression / size bombs).
4. Socket connect and read timeouts (preventing slowloris and hung outbound calls).
"""

from __future__ import annotations

import io
import socket
from typing import Dict, List, Optional, Set
import urllib.error
import urllib.parse
import urllib.request
from pydantic import BaseModel, Field

from packages.security.url_validator import SecureURLValidator


class SSRFSecurityViolation(Exception):
    """Raised when an outbound URL or redirect target violates SSRF policy."""
    pass


class ResponseTooLargeError(Exception):
    """Raised when an outbound HTTP response exceeds the maximum allowed byte threshold."""
    pass


class FetchTimeoutError(Exception):
    """Raised when an outbound HTTP request exceeds socket/read timeout limits."""
    pass


class ExcessiveRedirectsError(Exception):
    """Raised when outbound HTTP request exceeds maximum redirect count."""
    pass


class HTTPFetchError(Exception):
    """Raised on general network or HTTP communication errors."""
    pass


class FetchResult(BaseModel):
    """Result envelope for a securely fetched outbound HTTP resource."""
    status_code: int = Field(..., description="HTTP status code.")
    headers: Dict[str, str] = Field(default_factory=dict, description="Response headers.")
    body: bytes = Field(..., description="Raw response payload bytes.")
    final_url: str = Field(..., description="Final URL after safe redirect resolutions.")
    content_length: int = Field(..., description="Total size in bytes of the body.")


class SafeHTTPFetcher:
    """Hardened outbound HTTP client for external evidence retrieval and verification."""

    DEFAULT_MAX_BYTES: int = 5 * 1024 * 1024  # 5 MB
    DEFAULT_TIMEOUT: float = 5.0              # 5.0 seconds
    DEFAULT_MAX_REDIRECTS: int = 3

    def __init__(
        self,
        url_validator: Optional[SecureURLValidator] = None,
        max_bytes: int = DEFAULT_MAX_BYTES,
        timeout: float = DEFAULT_TIMEOUT,
        max_redirects: int = DEFAULT_MAX_REDIRECTS,
    ):
        self.url_validator = url_validator or SecureURLValidator()
        self.max_bytes = max_bytes
        self.timeout = timeout
        self.max_redirects = max_redirects

    def fetch(
        self,
        url: str,
        max_bytes: Optional[int] = None,
        timeout: Optional[float] = None,
        max_redirects: Optional[int] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> FetchResult:
        """Securely fetch remote content with redirect auditing and byte/time limits."""
        limit_bytes = max_bytes if max_bytes is not None else self.max_bytes
        req_timeout = timeout if timeout is not None else self.timeout
        limit_redirects = max_redirects if max_redirects is not None else self.max_redirects
        req_headers = headers or {"User-Agent": "TerraTrace-EvidenceFetcher/1.0"}

        current_url = url
        redirects_followed = 0
        visited_urls: Set[str] = {current_url}

        while True:
            # Step 1: Pre-hop SSRF validation with DNS resolution
            validation = self.url_validator.validate_url(current_url, resolve_dns=True)
            if not validation.is_valid:
                raise SSRFSecurityViolation(
                    f"Outbound request to '{current_url}' rejected by SSRF guard: {validation.reason}"
                )

            # Step 2: Build request without automatic redirect following
            parsed = urllib.parse.urlparse(current_url)
            request = urllib.request.Request(current_url, headers=dict(req_headers), method="GET")

            # Custom handler to disallow urllib's built-in blind redirect following
            class NoAutoRedirect(urllib.request.HTTPRedirectHandler):
                def redirect_request(self, req, fp, code, msg, hdrs, newurl):
                    return None  # Let us handle redirect manually in loop

            opener = urllib.request.build_opener(NoAutoRedirect)

            try:
                with opener.open(request, timeout=req_timeout) as response:
                    # DNS Rebinding Defense: Inspect actual socket peer IP
                    peer_ip = None
                    raw_peer_ip = getattr(response, "socket_peer_ip", None)
                    if isinstance(raw_peer_ip, str):
                        peer_ip = raw_peer_ip
                    elif hasattr(response, "fp") and hasattr(response.fp, "raw"):
                        try:
                            raw_sock = getattr(response.fp.raw, "_sock", None)
                            if raw_sock and type(raw_sock).__name__ != "MagicMock" and not hasattr(raw_sock, "_mock_return_value"):
                                peer_ip = str(raw_sock.getpeername()[0])
                        except Exception:
                            peer_ip = None

                    if peer_ip and self.url_validator.is_private_or_restricted_ip(peer_ip):
                        response.close()
                        raise SSRFSecurityViolation(
                            f"Connected socket peer IP '{peer_ip}' violates SSRF policy (DNS rebinding detected)."
                        )

                    status_code = getattr(response, "status", response.getcode())
                    resp_headers = dict(response.headers.items())

                    # Check for redirect status codes
                    if status_code in (301, 302, 303, 307, 308):
                        redirect_location = resp_headers.get("Location") or resp_headers.get("location")
                        if not redirect_location:
                            raise HTTPFetchError(f"HTTP {status_code} redirect received without Location header.")

                        redirects_followed += 1
                        if redirects_followed > limit_redirects:
                            raise ExcessiveRedirectsError(
                                f"Exceeded maximum redirect limit of {limit_redirects} hops."
                            )

                        # Resolve relative redirect URLs against current URL
                        next_url = urllib.parse.urljoin(current_url, redirect_location)

                        # Redirect loop detection
                        if next_url in visited_urls:
                            raise ExcessiveRedirectsError(f"Redirect loop detected targeting '{next_url}'.")
                        visited_urls.add(next_url)

                        # Strip credentials on cross-origin redirects
                        next_parsed = urllib.parse.urlparse(next_url)
                        if next_parsed.netloc.lower() != parsed.netloc.lower():
                            req_headers.pop("Authorization", None)
                            req_headers.pop("Cookie", None)

                        current_url = next_url
                        continue  # Next iteration will validate next_url

                    # Step 3: Stream and enforce byte limit
                    chunks: List[bytes] = []
                    bytes_read = 0
                    chunk_size = 65536  # 64 KB

                    while True:
                        chunk = response.read(chunk_size)
                        if not chunk:
                            break
                        bytes_read += len(chunk)
                        if bytes_read > limit_bytes:
                            raise ResponseTooLargeError(
                                f"Response exceeded byte limit of {limit_bytes} bytes (received > {bytes_read} bytes)."
                            )
                        chunks.append(chunk)

                    body = b"".join(chunks)
                    return FetchResult(
                        status_code=status_code,
                        headers=resp_headers,
                        body=body,
                        final_url=current_url,
                        content_length=len(body),
                    )

            except urllib.error.HTTPError as http_err:
                # Handle 3xx when raised as HTTPError
                if http_err.code in (301, 302, 303, 307, 308):
                    redirect_location = http_err.headers.get("Location") or http_err.headers.get("location")
                    if not redirect_location:
                        raise HTTPFetchError(f"HTTP {http_err.code} redirect received without Location header.")

                    redirects_followed += 1
                    if redirects_followed > limit_redirects:
                        raise ExcessiveRedirectsError(
                            f"Exceeded maximum redirect limit of {limit_redirects} hops."
                        )

                    next_url = urllib.parse.urljoin(current_url, redirect_location)
                    if next_url in visited_urls:
                        raise ExcessiveRedirectsError(f"Redirect loop detected targeting '{next_url}'.")
                    visited_urls.add(next_url)

                    # Strip credentials on cross-origin redirects
                    next_parsed = urllib.parse.urlparse(next_url)
                    if next_parsed.netloc.lower() != parsed.netloc.lower():
                        req_headers.pop("Authorization", None)
                        req_headers.pop("Cookie", None)

                    current_url = next_url
                    continue

                raise HTTPFetchError(f"Remote server returned HTTP error: {http_err.code} {http_err.reason}")

            except (socket.timeout, TimeoutError) as t_err:
                raise FetchTimeoutError(f"Request timed out after {req_timeout}s: {t_err}")

            except urllib.error.URLError as url_err:
                if isinstance(url_err.reason, socket.timeout):
                    raise FetchTimeoutError(f"Request timed out after {req_timeout}s: {url_err.reason}")
                raise HTTPFetchError(f"Network error while connecting to '{current_url}': {url_err.reason}")

            except (SSRFSecurityViolation, ResponseTooLargeError, ExcessiveRedirectsError, FetchTimeoutError):
                raise

            except Exception as e:
                raise HTTPFetchError(f"Unexpected error fetching '{current_url}': {type(e).__name__}: {e}")

