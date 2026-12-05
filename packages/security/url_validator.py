"""SSRF and URL Validation Engine for Terra AI (terra-trace).

Enforces strict scheme whitelisting, blocks loopback, private, link-local,
and cloud metadata IP ranges (169.254.169.254) via DNS resolution verification.
Prevents Server-Side Request Forgery (SSRF) during external evidence ingestion.
"""

from __future__ import annotations

import ipaddress
import socket
from typing import List, Optional, Set
from urllib.parse import urlparse
from pydantic import BaseModel, ConfigDict, Field

# Approved URI protocols for external evidence ingestion
ALLOWED_SCHEMES: Set[str] = {"http", "https"}

# Disallowed IP networks (RFC 1918, RFC 3927, RFC 5735, RFC 4193, loopback, link-local, metadata)
BLOCKED_IP_NETWORKS: List[ipaddress.IPv4Network | ipaddress.IPv6Network] = [
    ipaddress.ip_network("0.0.0.0/8"),
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("169.254.0.0/16"),  # AWS/GCP/Azure metadata & link-local
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("192.0.2.0/24"),    # TEST-NET-1
    ipaddress.ip_network("198.51.100.0/24"), # TEST-NET-2
    ipaddress.ip_network("203.0.113.0/24"),  # TEST-NET-3
    ipaddress.ip_network("224.0.0.0/4"),     # Multicast
    ipaddress.ip_network("240.0.0.0/4"),     # Reserved
    ipaddress.ip_network("::1/128"),         # IPv6 loopback
    ipaddress.ip_network("fc00::/7"),        # IPv6 unique local
    ipaddress.ip_network("fe80::/10"),       # IPv6 link-local
]


class URLValidationResult(BaseModel):
    """Result contract for URL and SSRF validation."""
    model_config = ConfigDict(extra="forbid")

    is_valid: bool = Field(..., description="Whether the URL is approved for external fetching.")
    normalized_url: Optional[str] = Field(default=None, description="Sanitized and normalized URL.")
    reason: str = Field(..., description="Diagnostic explanation if rejected or approved.")
    resolved_ips: List[str] = Field(default_factory=list, description="IPs resolved during DNS verification.")


class SecureURLValidator:
    """Validates external URLs to prevent SSRF and metadata exfiltration."""

    def __init__(self, allowed_schemes: Optional[Set[str]] = None):
        self.allowed_schemes = allowed_schemes or ALLOWED_SCHEMES

    @classmethod
    def is_private_or_restricted_ip(cls, ip_str: str) -> bool:
        """Check if an IP address belongs to any restricted or private network."""
        # Strip optional enclosing brackets (e.g. [::1] or [::ffff:127.0.0.1])
        cleaned_ip = ip_str.strip().strip("[]")
        try:
            ip = ipaddress.ip_address(cleaned_ip)
        except ValueError:
            # Check integer or hex representations of IP
            try:
                ip_int = int(cleaned_ip, 0)
                ip = ipaddress.ip_address(ip_int)
            except Exception:
                return True  # Malformed IP is treated as unsafe

        # Check IPv4-mapped IPv6 (e.g. ::ffff:127.0.0.1, ::ffff:169.254.169.254)
        if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
            mapped_v4 = ip.ipv4_mapped
            if cls.is_private_or_restricted_ip(str(mapped_v4)):
                return True

        # Check standard properties
        if (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_multicast
            or ip.is_reserved
            or ip.is_unspecified
        ):
            return True

        # Check explicit subnet ranges (including cloud metadata 169.254.169.254)
        for net in BLOCKED_IP_NETWORKS:
            try:
                if ip in net:
                    return True
            except TypeError:
                continue

        return False

    def validate_url(self, url_str: str, resolve_dns: bool = True) -> URLValidationResult:
        """Validate URL against scheme, length, syntax, and IP address restrictions."""
        if not url_str or not isinstance(url_str, str):
            return URLValidationResult(is_valid=False, reason="URL must be a non-empty string.")

        url_clean = url_str.strip()
        if len(url_clean) > 2048:
            return URLValidationResult(is_valid=False, reason="URL exceeds maximum length of 2048 characters.")

        try:
            parsed = urlparse(url_clean)
        except Exception as e:
            return URLValidationResult(is_valid=False, reason=f"URL parsing failed: {e}")

        # 1. Scheme Check
        if not parsed.scheme or parsed.scheme.lower() not in self.allowed_schemes:
            return URLValidationResult(
                is_valid=False,
                reason=f"Scheme '{parsed.scheme}' not allowed. Must be one of {sorted(self.allowed_schemes)}.",
            )

        # 1b. Userinfo Check (Credentials in URL forbidden)
        if parsed.username or parsed.password:
            return URLValidationResult(
                is_valid=False,
                reason="Embedded userinfo (username/password) in URL is prohibited.",
            )

        # 1c. Port Check (Restrict dangerous internal ports)
        DANGEROUS_PORTS = {21, 22, 23, 25, 53, 110, 143, 3306, 5432, 6379, 9200, 11211, 27017}
        try:
            port = parsed.port
            if port is not None:
                if port < 1 or port > 65535:
                    return URLValidationResult(is_valid=False, reason=f"Invalid port '{port}' in URL.")
                if port in DANGEROUS_PORTS:
                    return URLValidationResult(is_valid=False, reason=f"Access to restricted port '{port}' is prohibited.")
        except ValueError as e:
            return URLValidationResult(is_valid=False, reason=f"Invalid port specification in URL: {e}")

        # 2. Hostname Check
        hostname = parsed.hostname
        if not hostname:
            return URLValidationResult(is_valid=False, reason="Missing hostname in URL.")

        hostname_clean = hostname.lower().rstrip(".").strip("[]")
        if (
            hostname_clean in {"localhost", "localhost.localdomain"}
            or hostname_clean.endswith(".local")
            or hostname_clean.endswith(".internal")
        ):
            return URLValidationResult(is_valid=False, reason=f"Access to host '{hostname}' is prohibited.")

        # 3. Direct IP Address Literal Check
        direct_ip = None
        try:
            direct_ip = ipaddress.ip_address(hostname_clean)
        except ValueError:
            try:
                # Check integer or hex encoded IPs (e.g. 2130706433 -> 127.0.0.1)
                direct_ip = ipaddress.ip_address(int(hostname_clean, 0))
            except Exception:
                direct_ip = None

        if direct_ip is not None and self.is_private_or_restricted_ip(str(direct_ip)):
            return URLValidationResult(
                is_valid=False,
                resolved_ips=[str(direct_ip)],
                reason=f"Direct IP '{direct_ip}' belongs to a private, loopback, or metadata network.",
            )

        # 4. DNS Resolution & Rebinding Check
        resolved_ips: List[str] = []
        if resolve_dns:
            try:
                # Resolve IPv4 and IPv6 addresses for the normalized hostname
                addr_info = socket.getaddrinfo(hostname_clean, None, proto=socket.IPPROTO_TCP)
                for entry in addr_info:
                    ip = entry[4][0]
                    resolved_ips.append(ip)
                    if self.is_private_or_restricted_ip(ip):
                        return URLValidationResult(
                            is_valid=False,
                            resolved_ips=resolved_ips,
                            reason=f"Hostname '{hostname}' resolved to private/restricted IP '{ip}'.",
                        )
            except socket.gaierror as e:
                return URLValidationResult(
                    is_valid=False,
                    reason=f"DNS resolution failed for hostname '{hostname}': {e}",
                )

        normalized = f"{parsed.scheme.lower()}://{parsed.netloc}{parsed.path}"
        if parsed.query:
            normalized += f"?{parsed.query}"

        return URLValidationResult(
            is_valid=True,
            normalized_url=normalized,
            resolved_ips=resolved_ips,
            reason="URL passed scheme, hostname, and SSRF restrictions.",
        )

