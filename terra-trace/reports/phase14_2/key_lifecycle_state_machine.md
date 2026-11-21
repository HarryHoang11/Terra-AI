# TERRA TRACE — PHASE 14.2 AUDIT REPORT
## DELIVERABLE 6: NIST SP 800-57 KEY LIFECYCLE STATE MACHINE

**Document Identifier:** TT-P14.2-RPT-06-KEY-LIFECYCLE  
**Standard Reference:** NIST SP 800-57 Part 1 Rev 5, Recommendation for Key Management  
**Status:** FORMAL STATE MACHINE IMPLEMENTED & VALIDATED  

---

### 1. FORMAL STATE MACHINE SPECIFICATION

Phase 14.2 establishes a state machine governing Key Encryption Keys (KEKs):

```
                     +---------------------------------------+
                     |                 ACTIVE                |
                     |  - Encrypts new DEKs                  |
                     |  - Decrypts historical DEKs           |
                     +---------------------------------------+
                                         |
                                         | (rotate_key)
                                         v
                     +---------------------------------------+
                     |                ROTATING               |
                     |  - New KEK active                     |
                     |  - Old KEK begins migration prep      |
                     +---------------------------------------+
                                         |
                                         | (rewrap_and_reconcile)
                                         v
                     +---------------------------------------+
                     |               REWRAPPING              |
                     |  - Batch rewrapping of DEKs           |
                     |  - Verified inventory reconciliation  |
                     +---------------------------------------+
                                         |
                                         | (reconciliation certified)
                                         v
+------------------+ +---------------------------------------+ +------------------+
|     REVOKED      | |                RETIRED                | |    COMPROMISED   |
| - Key invalid    | |  - Historical decryption only         | | - Emergency lock |
| - Blocks decrypt | |  - New wrapping forbidden             | | - Immediate block|
+------------------+ +---------------------------------------+ +------------------+
         \                               |                                /
          \                              | (certified 0 dependencies)    /
           +-----------------------------+------------------------------+
                                         |
                                         v
                     +---------------------------------------+
                     |                DELETED                |
                     |  - Key material zeroized on disk      |
                     |  - Terminal state (irreversible)      |
                     +---------------------------------------+
```

---

### 2. VALID STATE TRANSITION MATRIX

```python
VALID_LIFECYCLE_TRANSITIONS: Dict[KeyStatus, Set[KeyStatus]] = {
    KeyStatus.ACTIVE: {
        KeyStatus.ROTATING, KeyStatus.DEPRECATED, KeyStatus.RETIRED,
        KeyStatus.REVOKED, KeyStatus.COMPROMISED
    },
    KeyStatus.ROTATING: {
        KeyStatus.REWRAPPING, KeyStatus.DEPRECATED, KeyStatus.RETIRED,
        KeyStatus.REVOKED, KeyStatus.COMPROMISED
    },
    KeyStatus.REWRAPPING: {
        KeyStatus.DEPRECATED, KeyStatus.RETIRED,
        KeyStatus.REVOKED, KeyStatus.COMPROMISED
    },
    KeyStatus.DEPRECATED: {
        KeyStatus.RETIRED, KeyStatus.REVOKED,
        KeyStatus.COMPROMISED, KeyStatus.DELETED
    },
    KeyStatus.RETIRED: {
        KeyStatus.REVOKED, KeyStatus.COMPROMISED, KeyStatus.DELETED
    },
    KeyStatus.REVOKED: {
        KeyStatus.COMPROMISED, KeyStatus.DELETED
    },
    KeyStatus.COMPROMISED: {
        KeyStatus.DELETED
    },
    KeyStatus.DELETED: set(),  # Terminal state
}
```

---

### 3. DELETION AND RETIREMENT ENFORCEMENT RULES

1. **Active Key Protection:**
   Direct deletion of an `ACTIVE` key is forbidden and raises `InvalidKeyLifecycleTransitionError`. An active key must first be rotated, rewrapped, and retired.
2. **In-Flight Migration Protection:**
   Keys currently in `ROTATING` or `REWRAPPING` states cannot be deleted until the rewrap batch completes.
3. **Certified Zero Dependencies:**
   Deletion of a `RETIRED` or `REVOKED` key requires `verified_zero_dependencies=True`. Attempting to delete a key without proof of zero dependent records raises `KMSError`.
4. **Revoked Keys Fail-Closed:**
   Keys marked `REVOKED` or `COMPROMISED` immediately block `unwrap_dek` operations with `KeyRevokedError`.
5. **Deleted Keys Material Zeroization:**
   Upon deletion, raw key material in the keystore is wiped and status transitions to `DELETED`. Attempting to unwrap with a deleted key raises `KMSError("Key is DELETED. Key material has been destroyed.")`.
