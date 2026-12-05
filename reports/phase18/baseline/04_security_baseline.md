# Phase 18.0 — Security Baseline Assessment

**Evidence:** Static AST analysis + manual code review of `apps/staging_app.py`, `packages/security/`, `packages/audit/`, `baseline_supply_chain.json`

---

## 1. Existing Security Strengths Verified

- **Cryptographic Engine (`crypto_engine.py`):** Uses AES-256-GCM AEAD (`cryptography.hazmat`), canonical JSON SHA-256 AAD binding to defeat delimiter injection, DEK rewrapping, and `bytearray` memory zeroization.
- **IAM (`iam.py`):** 6 orthogonal roles, HMAC-SHA256 signed `SecurityContext` tokens verified via `hmac.compare_digest`, expiry/issuer/audience/JTI replay checks.
- **SSRF Defense (`url_validator.py`, `http_fetcher.py`):** Blocks RFC1918, loopback, link-local, metadata `169.254.169.254`, IPv4-mapped IPv6, integer/hex IPs, embedded userinfo, restricted ports, DNS resolution checks, per-hop redirect validation, socket peer IP inspection, and 5 MB byte cutoff.
- **Audit Immutability (`storage_backend.py`, `external_anchoring.py`):** Hash-chained entries + PostgreSQL `BEFORE UPDATE OR DELETE` immutability triggers + HMAC checkpoint anchoring.

## 2. Critical & High Baseline Security Gaps Identified

1. **[HIGH] Hardcoded API Key Fallback in Production Entrypoint (`apps/staging_app.py:118-124`):**
   If `STAGING_API_KEYS` env var is unset, `SecurityMiddleware` silently falls back to 3 hardcoded test tokens (`staging-token-phase17-2-14`, etc.) regardless of environment (`production`/`staging`).
2. **[HIGH] Cross-Tenant Spoofing via `X-Tenant-ID` (`apps/staging_app.py:158`):**
   Any authenticated caller can supply an arbitrary `X-Tenant-ID` header without binding API tokens to authorized tenant scopes or validating character constraints.
3. **[HIGH] Non-Constant-Time Token Comparison (`apps/staging_app.py:152`):**
   Uses `api_key not in self.valid_keys` instead of constant-time `hmac.compare_digest`.
4. **[MEDIUM] Public Health Endpoint Error Leakage (`apps/staging_app.py:200`):**
   `/health/ready` returns raw `str(exc)` publicly on failure.
5. **[MEDIUM] Unenforced Streaming Body Limit (`apps/staging_app.py:128-141`):**
   Size limit checks only `Content-Length` header; `Transfer-Encoding: chunked` or omitted header bypasses the 10 MB middleware check until `await request.json()`.
6. **[MEDIUM] Unvalidated SQL Identifiers (`packages/audit/storage_backend.py:295-340, 469, 520, 543`):**
   `table_name` interpolated via f-strings in DDL/SQL without strict identifier validation (`psycopg.sql.Identifier` + regex guard).
7. **[LOW] Static Security Scanners Blocked Locally:** `bandit` and `semgrep` are absent on host.
