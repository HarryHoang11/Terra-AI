# PHASE 14.3 — HMAC KEY CUSTODY & TOKEN SIGNING AUDIT (TASK C)

**Assessment Lead:** Principal Cryptography Reviewer & IAM Architect  
**Target Codebase:** `packages/security/iam.py`, `packages/security/crypto_engine.py`  
**Standard:** NIST SP 800-133 Recommendation for Cryptographic Key Generation, NIST SP 800-57  

---

## 1. Executive Summary

Phase 14.2 implemented HMAC-SHA256 symmetric signing for `SecurityContext` tokens (`sign_security_context`, `verify_security_context`). 
The Phase 14.3 adversarial audit performed a rigorous key custody inspection, answering 10 critical security questions regarding key generation, distribution, blast radius, and architectural sufficiency.

---

## 2. Answers to the 10 Key Custody Security Questions

### Q1: Where does the HMAC signing key come from?
**Answer:** In the current implementation, the HMAC key is supplied as a raw `bytes` object to `EnterpriseFieldEncryptor(signing_key=...)` or `verify_security_context(token, signing_key=...)`. If not provided, it falls back to an optional parameter or None.

### Q2: Who generates it and with what entropy?
**Answer:** In production configurations, it is expected to be generated via OS-level CSPRNG (`secrets.token_bytes(32)`, providing 256 bits of cryptographic entropy). However, there is no enforcement mechanism in code preventing an operator from supplying weak or static keys (e.g., `b"secret"`) in development.

### Q3: How is it injected into the service?
**Answer:** It is injected via application runtime parameters or environment variables (`TERRA_SIGNING_KEY` or equivalent secret manager reference).

### Q4: Is it stored in plaintext in environment variables or configuration?
**Answer:** In local/containerized deployments, environment variables are typically used. This presents risk of exposure via process inspection (`/proc`), container dumps, crash reports, or misconfigured CI/CD pipelines.

### Q5: How is it rotated without invalidating all active sessions?
**Answer:** Currently, `verify_security_context` takes a single `signing_key: bytes`. Key rotation immediately invalidates all active, unexpired tokens signed by the prior key unless explicitly handled by multi-key verification logic.

### Q6: Does key rotation support an overlap grace period (dual verification keys)?
**Answer:** Not currently implemented in the core function. Tokens must be signed with a single active key. Dual-key verification (active key + previous key grace period) is identified as a requirement for zero-downtime rotation.

### Q7: If the HMAC key leaks, what is the exact blast radius?
**Answer: CRITICAL / CATASTROPHIC BLAST RADIUS.** 
Because HMAC is a **symmetric** algorithm:
- Any party possessing the verification key can also sign tokens.
- An attacker with the HMAC key can forge valid, cryptographically authentic tokens for **ANY principal**, **ANY role** (including `KEY_ROTATION_ADMIN` and `DATABASE_ADMIN`), **ANY tenant** (`tenant_id`), and **ANY user** (`authorized_user_ids`).
- The attacker achieves complete cryptographic bypass of the `IAMPolicyGate`.

### Q8: Is HMAC symmetric signing sufficient for an enterprise zero trust architecture?
**Answer: NO.** 
HMAC is acceptable only within a monolithic, single-trust-domain application where the signer and verifier are identical and run in the same memory boundary. In a true Zero Trust distributed microservices architecture, symmetric signing violates the principle of least privilege because every verifier possesses full signing authority. **Asymmetric signing (Ed25519 or RS256) is mandatory.**

### Q9: Can downstream microservices verify tokens without possessing the power to forge them?
**Answer: NO.** 
With HMAC-SHA256, downstream services must hold the shared secret key to verify tokens, thereby gaining the ability to forge tokens for other services. With asymmetric cryptography (e.g. Ed25519/RS256), downstream services possess only the public key.

### Q10: What is the roadmap for integrating with OIDC / SAML identity providers?
**Answer:** 
The platform must transition from internal HMAC token minting to an external OpenID Connect (OIDC) / OAuth 2.0 authorization server (e.g., Keycloak, Okta, AWS Cognito). Under this roadmap:
- The IDP signs JWT tokens using asymmetric RS256/ES256 keys exposed via a standard JWKS endpoint (`/.well-known/jwks.json`).
- Terra AI services verify signatures using cached public keys.
- Token revocation and session invalidation are managed via OIDC standard backchannels and distributed revocation stores.

---

## 3. Risk Classification & Release Gate Finding

- **Vulnerability ID:** `FINDING-14.3-06`
- **Severity:** Medium (Architectural Limitation)
- **Status:** Documented with Compensating Controls
- **Compensating Controls for Phase 14.3:**
  1. Restrict HMAC token usage strictly to single-domain internal service boundaries.
  2. Mandate short TTLs on tokens (max 15 minutes).
  3. Strictly enforce `FileBackedTokenRevocationStore` single-node replay protection.
  4. Block live human PHI workloads from multi-service deployment until Asymmetric / OIDC JWKS authentication is implemented in Phase 15.
