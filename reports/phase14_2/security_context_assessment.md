# TERRA TRACE — PHASE 14.2 AUDIT REPORT
## DELIVERABLE 4: SECURITY CONTEXT CONTRACT & LIFECYCLE ASSESSMENT

**Document Identifier:** TT-P14.2-RPT-04-SECURITY-CONTEXT  
**Target Module:** `packages/security/iam.py`  
**Evaluation Status:** CRYPTOGRAPHICALLY SECURED & BOUND  

---

### 1. CONTRACT SPECIFICATION & REPLAY RESILIENCE

The `SecurityContext` model is enhanced in Phase 14.2 with strict cryptographic binding, TTL expiration, issuer/audience validation, and nonce-based replay protection:

```python
class SecurityContext(BaseModel):
    model_config = ConfigDict(extra="forbid")

    principal_id: str = Field(..., min_length=1)
    role: SecurityRole = Field(...)
    tenant_id: str = Field(..., min_length=1)
    authorized_user_ids: List[str] = Field(default_factory=list)
    issued_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    expires_at: Optional[datetime] = Field(default=None)
    issuer: Optional[str] = Field(default="terra-auth")
    audience: Optional[str] = Field(default="terra-trace")
    token_id: Optional[str] = Field(default_factory=lambda: secrets.token_hex(16))
    token_version: int = Field(default=1, ge=1)
```

---

### 2. SECURITY LIFECYCLE CONTROLS

1. **HMAC-SHA256 Token Signing:**
   - Tokens are serialized using canonical JSON (`sort_keys=True`, separators `(",", ":")`) and signed using HMAC-SHA256:
     $$\text{Token} = \text{base64url}(\text{Payload}) \parallel "." \parallel \text{base64url}(\text{HMAC-SHA256}(K_{\text{sign}}, \text{Payload}))$$
   - Verification uses constant-time `hmac.compare_digest` to prevent timing side channels.

2. **TTL Expiration (Token Expiration):**
   - Both token verification (`verify_security_context`) and in-memory object resolution (`EnterpriseFieldEncryptor._resolve_context`) check `ctx.is_expired()`.
   - Expired contexts raise `TokenExpiredError` immediately.

3. **Issuer and Audience Binding:**
   - Tokens carry `issuer` (e.g., `terra-auth`) and `audience` (e.g., `terra-trace`).
   - Mismatches raise `TokenIssuerMismatchError` or `TokenAudienceMismatchError`, preventing token reuse across services or untrusted Identity Providers.

4. **Replay Protection Cache (Nonce / JTI):**
   - Each token generates a unique 128-bit cryptographic nonce (`token_id`).
   - `InMemoryTokenRevocationStore` records consumed tokens; duplicate tokens raise `TokenReplayDetectedError`.

---

### 3. VERIFICATION EVIDENCE

| Test Scenario | Condition | Result |
|:---|:---|:---:|
| `test_expired_token_rejected_by_verify` | Token `expires_at` in past | **PASSED** (`TokenExpiredError`) |
| `test_expired_security_context_rejected_by_encryptor` | In-memory `expires_at` in past | **PASSED** (`TokenExpiredError`) |
| `test_valid_unexpired_token_succeeds` | Valid token with future TTL | **PASSED** (Decrypted cleanly) |
| `test_token_issuer_mismatch_rejected` | Issuer `rogue-idp` != `terra-auth` | **PASSED** (`TokenIssuerMismatchError`) |
| `test_token_audience_mismatch_rejected` | Audience `billing-service` != `terra-trace` | **PASSED** (`TokenAudienceMismatchError`) |
| `test_token_replay_protection_with_revocation_store` | Replayed `token_id` | **PASSED** (`TokenReplayDetectedError`) |
| `test_signed_token_authentication_prevents_forgery` | Tampered token signature | **PASSED** (`TokenSignatureError`) |
