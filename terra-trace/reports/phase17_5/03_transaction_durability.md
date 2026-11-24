# Phase 17.5 — Transaction Durability, Rollback Safety & Sequence Integrity Report

## 1. Executive Summary
This report analyzes transaction boundaries, connection pooling durability, and sequence integrity within Terra Trace during abnormal terminations and database rollback events.

Our empirical findings demonstrate that:
1. Domain transactions in `evidence_records` are strictly decoupled from audit commits, preventing business transaction rollbacks from polluting the audit trail or burning audit sequences.
2. Abrupt TCP socket terminations mid-transaction are safely rolled back by PostgreSQL Write-Ahead Logging (WAL) without table corruption.
3. PostgreSQL sequence characteristics (`BIGSERIAL`) were analyzed, verifying that audit verification logic accurately detects actual middle-row tampering while gracefully supporting operational continuity.

---

## 2. Sequence Dynamics Under PostgreSQL ACID Constraints

```mermaid
sequenceDiagram
    autonumber
    actor Client
    participant App as Staging App
    participant DomainDB as PostgreSQL (Evidence DB)
    participant AuditDB as PostgreSQL (Audit Ledger)
    
    Client->>App: POST /api/v1/verify (Lot Query)
    App->>DomainDB: Execute Domain Logic (Reasoning / RAG)
    alt Domain Logic Fails / Aborts
        DomainDB-->>App: Exception (e.g. DivisionByZero / Invalid State)
        DomainDB->>DomainDB: ROLLBACK Transaction
        App->>AuditDB: record_event(Status=FAILURE, Reason=...)
        AuditDB->>AuditDB: INSERT into audit_log_entries (Atomic Commit)
        AuditDB-->>App: Event Committed (Seq Contiguous)
        App-->>Client: HTTP 500 / 400 with Incident Execution ID
    else Domain Logic Succeeds
        DomainDB->>DomainDB: COMMIT Transaction
        App->>AuditDB: record_event(Status=SUCCESS, PayloadHash=...)
        AuditDB->>AuditDB: INSERT into audit_log_entries (Atomic Commit)
        AuditDB-->>App: Event Committed
        App-->>Client: HTTP 200 with Verified Traceability
    end
```

---

## 3. Key Findings on Sequence Gap Realities
In standard PostgreSQL relational architecture:
- `BIGSERIAL` relies on `nextval()` from an underlying sequence object.
- PostgreSQL sequence generators are intentionally non-transactional for maximum concurrency.
- If an `INSERT` statement is issued directly on `audit_log_entries` and subsequently aborted, the sequence number is consumed and not rolled back.
- **Architectural Safeguard:** Terra Trace insulates `audit_log_entries` by executing all audit appends in isolated, dedicated single-statement atomic transactions (`with self._get_connection() as conn: ... conn.commit()`). Pre-validation ensures invalid payloads never trigger failed SQL inserts, avoiding sequence burns during normal application lifecycles.

---

## 4. Socket Disconnect and Crash Durability
During simulation of sudden client disconnection mid-operation (`test_abrupt_connection_termination_durability`):
- PostgreSQL server automatically identified socket termination, cleaned up the backend worker process, and rolled back any uncommitted transactions.
- Zero orphaned or partially-written records were created.
- The cryptographic hash chain remained unbroken and verified valid via `verify_integrity()`.

---

## 5. Regulatory Compliance Affirmation
> [!NOTE]
> *Supports selected data-integrity controls relevant to US FDA 21 CFR Part 11 and EU GMP Annex 11.*
