# TERRA TRACE — PRODUCTION SECURITY & DISASTER RECOVERY RUNBOOK (PHASE 14)

**Document ID:** `RUNBOOK-SEC-P14-001`  
**Classification:** Confidential — Internal DevOps & SRE Engineering  
**Version:** 1.0.0  
**Effective Date:** 2026-11-17  

---

## 1. PRECONDITIONS & REQUIRED PERMISSIONS

Cryptographic operations in Terra AI enforce least-privilege Zero Trust separation of duties:
- **Daily Operations:** Ingestion services run under `ENCRYPTION_WORKER`. Decryption microservices run under `DECRYPTION_WORKER`.
- **Administrative Operations:** Routine and emergency key operations require `KEY_ROTATION_ADMIN`.
- **Database Maintenance:** Database engineers execute under `DATABASE_ADMIN` and possess **zero** decryption privileges.

---

## 2. CLOUD KMS PROVISIONING RUNBOOK

### 2.1 AWS KMS Setup Procedure
1. Create a symmetric encryption Key Encryption Key (KEK) in AWS KMS:
   ```bash
   aws kms create-key \
     --origin AWS_KMS \
     --key-spec SYMMETRIC_DEFAULT \
     --key-usage ENCRYPT_DECRYPT \
     --description "Terra AI Health Intelligence Master KEK"
   ```
2. Enable automatic annual rotation:
   ```bash
   aws kms enable-key-rotation --key-id <KEY_ARN>
   ```
3. Configure environment variables in production container definitions:
   ```ini
   TERRA_ENV=production
   TERRA_KMS_PROVIDER=aws
   TERRA_AWS_KMS_KEY_ARN=arn:aws:kms:us-east-1:123456789012:key/your-key-uuid
   AWS_REGION=us-east-1
   ```

### 2.2 HashiCorp Vault Transit Setup Procedure
1. Enable the Transit Secrets Engine:
   ```bash
   vault secrets enable transit
   ```
2. Create the encryption key:
   ```bash
   vault write -f transit/keys/health-data-master type=aes256-gcm96
   ```
3. Configure production environment:
   ```ini
   TERRA_ENV=production
   TERRA_KMS_PROVIDER=vault
   VAULT_ADDR=https://vault.internal.terra.ai:8200
   VAULT_TOKEN=s.your-vault-approle-token
   ```

---

## 3. KEY ROTATION RUNBOOK

### 3.1 Routine Annual Rotation
1. Authenticate with `KEY_ROTATION_ADMIN` credentials.
2. In AWS KMS or Vault, initiate rotation:
   ```python
   kms_provider.rotate_key("health-data-master")
   ```
3. Trigger background rewrap workers:
   - For each active `EncryptedFieldEnvelopeV2` record, invoke `encryptor.rewrap_envelope(envelope)`.
   - The 32-byte DEK is rewrapped under the new KEK version. Ciphertext payloads are **not** re-encrypted, ensuring zero downtime and zero data exposure.

### 3.2 Emergency Compromise Revocation
1. Immediately invoke `kms_provider.revoke_key(key_id, version, reason="Suspected credential leak")`.
2. All subsequent decryption requests attempting to unwrap DEKs using the compromised key version fail immediately with `KeyRevokedError`.
3. Notify the Incident Response Team per Section 6.

---

## 4. DISASTER RECOVERY & BACKUP RESTORATION RUNBOOK

### 4.1 Keystore Snapshot Restoration
1. Verify snapshot integrity:
   - Ensure both `.enc` keystore payload and `.salt` derivation files are present.
2. Restore snapshot to designated volume:
   ```bash
   cp /secure-backup/kms_keystore.enc.snapshot /var/lib/terra/kms_keystore.enc
   cp /secure-backup/kms_keystore.salt.snapshot /var/lib/terra/kms_keystore.salt
   chmod 600 /var/lib/terra/kms_keystore.*
   ```
3. Execute dry-run validation:
   ```bash
   python -m pytest tests/security/test_phase14_enterprise_security.py -k test_dr_multi_tenant_backup_and_restore
   ```
4. Start service containers and monitor decryption error rates via telemetry metrics.

---

## 5. ROLLBACK CONDITIONS & PROCEDURES

If an ongoing key rotation or schema migration triggers unexpected errors:
- **Condition:** More than 0.1% authentication tag mismatches or `KeyNotFoundError` spikes.
- **Action:**
  1. Abort the batch rewrap pipeline immediately.
  2. Restore the previous keystore snapshot version.
  3. Verify data readability across all surviving tenants before resuming traffic.

---

## 6. ESCALATION MATRIX

| Incident Severity | Triggering Condition | First Responder | Escalation Contact | SLA |
|---|---|---|---|---|
| **SEV-1 (CRITICAL)** | Active KEK compromised or total KMS unavailability | On-Call SRE | Principal Security Architect | < 15 min |
| **SEV-2 (HIGH)** | AAD tag mismatch spike (> 1% decryption failures) | DevSecOps Lead | Lead Cryptography Engineer | < 30 min |
| **SEV-3 (MEDIUM)** | Backup snapshot generation timeout (> 60s) | Database SRE | Database Reliability Lead | < 2 hours |
