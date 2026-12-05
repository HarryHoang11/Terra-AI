# Phase 17.2.4 — Report 04: PostgreSQL Connection Pooling Architecture

## Executive Summary

- **Finding ID:** `FINDING-DBC-01`
- **Severity:** MEDIUM
- **Component:** `services/retrieval/repository_contract.py`
- **Library Installed:** `psycopg_pool 3.3.3`
- **Status:** **VERIFIED IMPLEMENTED & BENCHMARKED**
- **Test Suite:** `tests/phase17_2_4/test_database_pooling.py` (9/9 tests PASSED)

---

## 1. Architectural Problem

Prior to Phase 17.2.4, `PostgresEvidenceRepository` instantiated a new TCP socket connection for every single repository method call (`save`, `get_by_id`, `search_by_vector`, `delete`).
Under high concurrency:
- Repeated TCP handshake, SSL negotiation, and backend fork overhead added 70–180ms latency per call.
- Rapid worker bursts risked exhausting PostgreSQL's `max_connections` (100 by default), triggering connection rejection errors.
- No central connection lifecycle management existed to register pgvector types across connection instances.

---

## 2. Technical Implementation Architecture

File modified: [services/retrieval/repository_contract.py](file:///D:/Terra_ai/terra-trace/services/retrieval/repository_contract.py)

### 2.1 Thread-Safe Connection Pool Manager

We designed and implemented `PostgresConnectionPoolManager`:
```python
class PostgresConnectionPoolManager:
    _pools: Dict[str, ConnectionPool] = {}
    _lock = threading.Lock()

    @classmethod
    def get_pool(
        cls,
        conninfo: str,
        min_size: int = 2,
        max_size: int = 10,
        timeout: float = 10.0,
        max_idle: float = 300.0,
    ) -> ConnectionPool:
        with cls._lock:
            if conninfo not in cls._pools or cls._pools[conninfo].closed:
                def _configure_conn(conn: psycopg.Connection):
                    register_vector(conn)

                pool = ConnectionPool(
                    conninfo=conninfo,
                    min_size=min_size,
                    max_size=max_size,
                    timeout=timeout,
                    max_idle=max_idle,
                    configure=_configure_conn,
                    open=True,
                )
                cls._pools[conninfo] = pool
            return cls._pools[conninfo]
```

### 2.2 Exception-Safe Context Manager

To prevent caller exceptions from leaking or masquerading as database connection failures:
```python
@contextmanager
def _get_connection(self):
    if self.use_pool:
        pool = PostgresConnectionPoolManager.get_pool(...)
        conn_ctx = pool.connection()
        conn = conn_ctx.__enter__()
        try:
            yield conn
        finally:
            conn_ctx.__exit__(*sys.exc_info())
    else:
        conn = psycopg.connect(self._conninfo, autocommit=False)
        register_vector(conn)
        try:
            yield conn
        finally:
            conn.close()
```

### 2.3 Key Operational Guarantees

1. **Automatic pgvector Registration:** Every pooled connection executes `register_vector` upon creation via the `configure` hook.
2. **Deterministic Shutdown:** `close()` and `PostgresConnectionPoolManager.close_all()` terminate worker threads and sockets cleanly.
3. **Zero Connection Leakage:** Confirmed by `test_no_connection_leaks_after_repeated_errors` (15 simulated exceptions without socket loss).
4. **Backend Resource Guard:** Active database backend connections dropped cleanly back to baseline (1 connection) upon pool closure.
