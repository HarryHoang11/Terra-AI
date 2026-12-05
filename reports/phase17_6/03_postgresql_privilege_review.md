# Phase 17.6 — PostgreSQL Privilege Hardening & Least-Privilege Role Separation Report

## 1. Executive Summary
This document provides an independent security review of PostgreSQL table ownership, function security contexts, and database role privileges within Terra Trace.

Our findings establish:
1. Zero `SECURITY DEFINER` functions exist in `public`; all triggers execute in the calling user's context (`SECURITY INVOKER`), preventing privilege escalation.
2. A hardened, least-privilege role architecture separates the runtime application role (`terra_app_user`), the migration role (`terra_migration_user`), and the backup role (`terra_backup_user`).
3. Empirical test verification proves that even if application credentials were stolen or arbitrary SQL injection were achieved, the application role lacks the database permissions to mutate, delete, truncate, drop, or disable triggers on the audit ledger.

---

## 2. Least-Privilege Role Architecture

```mermaid
flowchart TD
    subgraph Staging & Production Roles
        AppRole["terra_app_user (Runtime SA)"]
        MigrateRole["terra_migration_user (CI/CD Pipeline)"]
        BackupRole["terra_backup_user (DR Automations)"]
    end

    subgraph Object Permissions
        AuditTable[(audit_log_entries)]
        EvidenceTable[(evidence_records)]
        SequenceObj[(sequence_number_seq)]
    end

    AppRole -->|SELECT, INSERT| AuditTable
    AppRole -->|USAGE, SELECT| SequenceObj
    AppRole -->|SELECT, INSERT, UPDATE, DELETE| EvidenceTable
    AppRole -.->|UPDATE, DELETE, TRUNCATE BLOCKED| AuditTable
    AppRole -.->|DISABLE TRIGGER BLOCKED| AuditTable

    MigrateRole -->|OWNER / DDL Rights| AuditTable
    MigrateRole -->|OWNER / DDL Rights| EvidenceTable

    BackupRole -->|SELECT ONLY (pg_read_all_data)| AuditTable
    BackupRole -->|SELECT ONLY (pg_read_all_data)| EvidenceTable
```

---

## 3. Database Privilege Audit Findings

### A. Table Ownership & Trigger Inspection
- Table `audit_log_entries` and `evidence_records` are owned by the deployment migration role.
- Triggers `trg_prevent_audit_log_modification` and `trg_protect_verified_evidence` are attached as `BEFORE UPDATE OR DELETE FOR EACH ROW`.

### B. SECURITY DEFINER Inspection
- Query against `pg_proc` confirms **0 functions** use `prosecdef = True`.
- No function runs with superuser elevation during trigger invocation.

### C. Search Path Hardening
- Application connection parameters enforce explicit schema qualification (`public`) to mitigate Trojan search path vulnerabilities.

---

## 4. Empirical Test Verification Matrix
Tested via `tests/phase17_6/test_privilege_hardening.py` using disposable restricted roles:

| Test Case | Attempted Operation | Expected Result | Observed Result | Status |
| :--- | :--- | :--- | :--- | :---: |
| **`test_restricted_role_can_insert_and_select`** | INSERT & SELECT on `audit_log_entries` | Permitted by GRANT | Rows appended and read cleanly | **PASSED** |
| **`test_restricted_role_cannot_update`** | UPDATE row in `audit_log_entries` | Denied by PostgreSQL engine | `psycopg.errors.InsufficientPrivilege: permission denied for table` | **PASSED** |
| **`test_restricted_role_cannot_delete`** | DELETE row in `audit_log_entries` | Denied by PostgreSQL engine | `psycopg.errors.InsufficientPrivilege: permission denied for table` | **PASSED** |
| **`test_restricted_role_cannot_disable_triggers`** | `ALTER TABLE DISABLE TRIGGER ALL` | Denied (Not table owner) | `psycopg.errors.InsufficientPrivilege: must be owner of table` | **PASSED** |
| **`test_restricted_role_cannot_drop_or_truncate`** | `TRUNCATE` and `DROP TABLE` | Denied (Not owner) | `psycopg.errors.InsufficientPrivilege: permission denied / must be owner` | **PASSED** |

---

## 5. Regulatory Compliance Affirmation
> [!NOTE]
> *Supports selected data-integrity controls relevant to US FDA 21 CFR Part 11 and EU GMP Annex 11.*
