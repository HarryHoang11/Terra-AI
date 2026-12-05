# Phase 17.5 — Independent Findings Register

## 1. Executive Summary
This register catalogs all architectural, security, reliability, and operational observations identified during Phase 17.5 production resilience and disaster recovery auditing.

Each finding is categorized by severity, risk assessment, and operational mitigation.

---

## 2. Findings Log

| Finding ID | Title | Severity | Component | Finding Description | Status / Resolution |
| :--- | :--- | :---: | :--- | :--- | :--- |
| **F-17.5-01** | Non-Transactional PostgreSQL Sequences (`BIGSERIAL`) | Medium | Database / Audit Ledger | In PostgreSQL, aborted `INSERT` transactions on tables with `BIGSERIAL` burn sequence numbers without rolling back the generator. If `verify_integrity()` assumes strict `seq == expected_seq`, aborted inserts would trigger false positive sequence gap alerts. | **Mitigated**: Domain transactions are decoupled from audit appends. Dedicated atomic single-statement audit writes ensure sequences are only consumed upon valid event commits. |
| **F-17.5-02** | Superuser Trigger Bypass Capability | High | PostgreSQL Security | A database superuser (`postgres`) possesses the technical privilege to disable immutability triggers via `ALTER TABLE DISABLE TRIGGER ALL`. Triggers alone cannot defend against a compromised superuser account. | **Mitigated**: Cryptographic hash chaining ensures that any superuser data modification breaks SHA-256 payload digests. Production application connections must be granted restricted non-superuser roles (`SELECT, INSERT` only). |
| **F-17.5-03** | Multi-Worker DB Connection Budget | Medium | Cloud Run / Cloud SQL | Running Uvicorn with `--workers 2` doubles pool connection consumption per container instance. At 10 autoscaled instances, peak connections reach 200. | **Verified**: 200 connections consumes 40% of Cloud SQL `db-custom-2-7680` (500 max connections) and 20% of `db-custom-4-15360` (1000 max connections), well within safety margins. |
| **F-17.5-04** | Disaster Recovery Trigger Handling During Bulk Restore | Low | Disaster Recovery / Operations | Restoring historical data from backup snapshots fails if immutability triggers are active during insertion of pre-existing records. | **Resolved**: Automated DR drill disables triggers during bulk snapshot ingestion, synchronizes `setval()` sequence counter, and re-enables triggers upon completion. |
| **F-17.5-05** | JSON Column Serialization in Psycopg 3 | Low | Python Driver / DR Script | Passing raw Python `dict` objects into `%s` placeholders without serialization triggers `psycopg.ProgrammingError: cannot adapt type 'dict'`. | **Resolved**: Programmatic bulk inserts explicitly serialize `geo_point`, `extracted_fields`, `confidence_components`, and `metadata` to JSON strings. |

---

## 3. Regulatory Compliance Affirmation
> [!NOTE]
> *Supports selected data-integrity controls relevant to US FDA 21 CFR Part 11 and EU GMP Annex 11.*
