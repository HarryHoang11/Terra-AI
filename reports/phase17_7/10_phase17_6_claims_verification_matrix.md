# Phase 17.7 — Phase 17.6 Claims Verification Matrix

| # | Phase 17.6 Claim | Phase 17.7 Classification | Evidence & Independent Findings |
| :- | :--- | :--- | :--- |
| **1** | Protected baseline `363e99b2` is linear ancestor | **VERIFIED** | `git merge-base` confirms `363e99b2` is ancestor of HEAD `d44472f1`. |
| **2** | External Cryptographic Anchoring detects superuser rewrite | **VERIFIED** | 12/12 adversarial scenarios passed. HMAC-SHA256 signatures and Merkle root catch DB rewrites. |
| **3** | PostgreSQL role separation prevents app table updates/drops | **VERIFIED** | 8/8 privilege tests passed. Application role denied UPDATE, DELETE, TRUNCATE, DROP, and DISABLE TRIGGER. |
| **4** | Extended DR achieves RTO < 5s and RPO = 0 | **VERIFIED (LOCAL)** | Reconstitution drill measured local RTO = 1.7537s and RPO = 0 lost records on PostgreSQL 18.6. |
| **5** | Zero SECURITY DEFINER functions in public schema | **VERIFIED** | Catalog query confirmed 0 SECURITY DEFINER functions across all 183 public procedures. |
| **6** | Peak connection budget capped at 200 connections | **PARTIALLY VERIFIED / REMEDIATED** | `main.tf` was 5 (200 conns), but `staging_service.yaml` had 10 (400 conns). Remediated to 5. |
| **7** | Terraform staging IaC is ready for deployment | **NOT VERIFIED / TOOL_UNAVAILABLE** | Static review OK, but Terraform CLI is not installed on host. Plan cannot be verified locally. |
| **8** | Container runs as non-root user (UID 10001) | **PARTIALLY VERIFIED** | Static Dockerfile specifies non-root user. Docker CLI and vulnerability scanners unavailable locally. |
| **9** | Gemini live provider connectivity is functional | **BLOCKED** | DNS/TLS handshake verified. Live API calls blocked due to local omission of `GEMINI_API_KEY`. |
| **10** | Regression test suite clean pass | **VERIFIED** | 1,106 / 1,106 tests passed in 164.13s (+20 tests vs Phase 17.6). |

**Summary: 6 claims VERIFIED, 2 claims PARTIALLY VERIFIED / REMEDIATED, 1 claim BLOCKED on secrets, 1 claim TOOL_UNAVAILABLE.**
