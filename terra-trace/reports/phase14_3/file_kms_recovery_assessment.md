# PHASE 14.3 — FILE-BACKED KMS CRASH CONSISTENCY & SALT RECOVERY AUDIT (TASK F)

**Assessment Lead:** Database Reliability Engineer & Systems Security Auditor  
**Target Codebase:** `packages/security/kms_provider.py`  
**Standard:** ACID File Storage Invariants, POSIX Atomic Replacement Semantics  

---

## 1. Executive Summary

`FileBackedKMSProvider` provides local master key encryption key (KEK) management for local development, testing, and disaster recovery testing. 
The Phase 14.3 audit evaluated its filesystem crash consistency, concurrency safety, and master salt recovery mechanisms.

### Key Finding (FINDING-14.3-03 - MEDIUM)
In Phase 14.2, `FileBackedKMSProvider._save()` performed direct file writes:
```python
# Vulnerable direct overwrite:
self.storage_path.write_bytes(nonce + ct)
```
**Hazard Analysis:**
- If the operating system crashed, power was interrupted, or the process was abruptly terminated (e.g., `kill -9` or OOM killer) during `write_bytes()`, the keystore file could be truncated to 0 bytes or left in a corrupted partial state.
- Because all historical KEKs are stored inside this file, a partial write would permanently destroy all master keys, rendering all encrypted application records completely unrecoverable.

---

## 2. Remediation Architecture

The following filesystem reliability enhancements were implemented:

1. **Atomic Temp File Replacement (`os.replace`):**
   `_save()` was refactored to write to a uniquely named temporary file located in the same directory (ensuring same filesystem inode boundary), followed by an atomic rename:
   ```python
   temp_path = self.storage_path.with_suffix(f".tmp_{secrets.token_hex(4)}")
   try:
       temp_path.write_bytes(nonce + ct)
       os.replace(temp_path, self.storage_path)
   finally:
       if temp_path.exists():
           try:
               temp_path.unlink()
           except Exception:
               pass
   ```
   **Guarantee:** The existing valid keystore remains untouched on disk until the new state is completely flushed. In the event of a crash, the previous valid keystore is preserved.

2. **Reentrant Thread Locking (`threading.RLock`):**
   Added `self._lock = threading.RLock()` across all `FileBackedKMSProvider` mutating and reading operations (`generate_dek`, `wrap_dek`, `unwrap_dek`, `rotate_key`, `revoke_key`, `transition_key_status`, `delete_key_version`).

3. **Master Salt Preservation & Validation:**
   The master key derivation salt is stored in `<storage_path>.salt`:
   - If the `.salt` file exists, it is strictly reused across process restarts.
   - If the `.salt` file is missing while the encrypted keystore file exists, `FileBackedKMSProvider` fails closed with `KMSConfigurationError: Salt file missing for existing encrypted keystore`. It refuses to generate a new salt that would corrupt key derivation.

---

## 3. Verification & Evidence

- **Atomic Replacement Test:** `test_atomic_file_write_uses_replace_and_preserves_keystore` in `tests/security/test_phase14_3_adversarial.py` confirmed clean atomic replacement with 0 orphaned `.tmp` files.
- **Concurrent Access Safety:** `test_concurrent_rotations_and_reads_thread_safety` in `tests/security/test_phase14_3_adversarial.py` verified that 8 parallel threads executing concurrent operations did not cause race conditions or file corruptions.
- **Disaster Recovery Salt Validation:** `test_missing_salt_with_existing_keystore_fails_closed` in `tests/security/test_phase14_2_hardening.py` verified fail-closed behavior when salt is detached.

---

## 4. Conclusion

`FileBackedKMSProvider` is now crash-consistent and thread-safe. However, its usage remains strictly restricted to development, testing, and single-node staging environments via the `TERRA_ENV=production` fail-closed guard.
