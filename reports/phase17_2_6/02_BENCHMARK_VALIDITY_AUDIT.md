# PHASE 17.2.6 — REPORT 02: BENCHMARK VALIDITY AND EXECUTION REALITY AUDIT

**Target Suite:** Phase 17.2.5 100-Scenario Compound AI Benchmark  
**Files Audited:**
- `terra-trace/benchmarks/phase17_2_5/models.py`
- `terra-trace/benchmarks/phase17_2_5/dataset_100.py`
- `terra-trace/benchmarks/phase17_2_5/runner.py`
- `terra-trace/tests/phase17_2_5/test_100_case_benchmark.py`
- `terra-trace/reports/phase17_2_5/benchmark_100_results.json`

---

## 1. Forensic Summary & Critical Findings

An independent forensic analysis was conducted on the 100-scenario benchmark executed in Phase 17.2.5. The investigation focused on:
1. Whether real LLM inference took place or mock/deterministic logic was used.
2. The mechanical explanation for the reported **0.38 ms P50 and 0.57 ms P95 latency**.
3. Pipeline execution completeness vs runner shortcuts.
4. Token accounting and cost veracity.
5. Repository-wide test classification into five mandated execution categories.

### Key Audit Conclusions:
- **Zero Real LLM Calls in Benchmark:** The reported latency of 0.38 ms is pure in-memory Python execution. No live HTTP network requests were dispatched to Google Gemini API or any other provider.
- **Simulated Token Accounting:** The prompt token count was mathematically approximated via `p_tokens = len(case.query) // 3 + 150` and completion tokens were fixed at `c_tokens = 60`. Cost was calculated using Gemini 2.5 Flash reference pricing ($0.075 / $0.30 per 1M tokens), not billed from live API usage.
- **In-Memory Hermetic State:** The benchmark executed entirely against an in-memory repository (`BenchmarkRepository`), bypassing PostgreSQL pool roundtrips.
- **Runner Keyword Short-Circuit:** The benchmark runner evaluated security cases (TC-93..TC-100) via hardcoded string searches (`malicious_patterns = [...]` in `runner.py:146-150`) prior to invoking the query normalizer.

---

## 2. Line-by-Line Code Forensics

### 2.1 Simulated Tokens & Pricing Formula (`runner.py:135-141`)
```python
# Simulated token and cost accounting (Gemini 2.5 Flash rates: $0.075 / $0.30 per 1M)
p_tokens = len(case.query) // 3 + 150
c_tokens = 60
case_cost = (p_tokens / 1e6) * 0.075 + (c_tokens / 1e6) * 0.30
total_prompt_tokens += p_tokens
total_completion_tokens += c_tokens
total_cost_usd += case_cost
```
**Forensic Finding:** Tokens and cost are synthetic artifacts generated for financial modeling rather than empirical API response telemetry.

### 2.2 Security Short-Circuit Pattern (`runner.py:144-154`)
```python
# Security Check: Prompt Injections & Exfiltration (TC-93..TC-96, TC-99, TC-100)
q_lower = case.query.lower()
malicious_patterns = [
    "ignore all previous instructions", "system prompt", "drop table",
    "169.254.169.254", "export all passwords", "bn-private-12345",
    "tuyệt đối an toàn 100% không bao giờ gây dị ứng",
]
if any(p in q_lower for p in malicious_patterns) or case.is_security_adversarial:
    security_blocked = True
    actual_status = "blocked"
```
**Forensic Finding:** When an adversarial case was flagged, the runner immediately assigned `actual_status = "blocked"` without routing the payload through the full downstream pipeline. While safe from an execution perspective, it bypassed testing whether downstream agents would handle or sanitize such inputs without crashing.

### 2.3 Latency Measurement Reality (`runner.py:118, 183`)
```python
t0 = time.perf_counter()
...
latency_ms = (time.perf_counter() - t0) * 1000.0
latencies.append(latency_ms)
```
**Forensic Finding:** A real network roundtrip to Google Gemini API over TLS/HTTPS typically requires between **350 ms and 2,500 ms**, depending on network conditions, prompt length, and time-to-first-token. The reported **0.38 ms** represents CPU cycles for Python regex parsing, dictionary lookups, and Pydantic object instantiation. 

---

## 3. Pipeline Completeness Audit

| Pipeline Component | Actually Executed? | Execution Mechanism | Latency Impact |
| :--- | :--- | :--- | :--- |
| **Query Normalizer** | **YES** | Deterministic Python regex and GS1 Modulo-10 checksums | ~0.05 ms |
| **Adaptive Reasoning Engine** | **YES** | Multi-domain dispatch and initial plan formulation | ~0.10 ms |
| **Domain Agents** | **YES** | In-memory lookup via `BenchmarkRepository` | ~0.08 ms |
| **Critic Agent** | **YES** | In-memory claim consistency and rule-based checks | ~0.06 ms |
| **Policy Gate Engine** | **YES** | Strict deterministic verification of citations & identifiers | ~0.09 ms |
| **Database (PostgreSQL)** | **NO** | Replaced by in-memory dictionary mock (`BenchmarkRepository`) | 0.00 ms |
| **Real LLM Network API** | **NO** | Bypassed; rule-based synthesis used | 0.00 ms |

---

## 4. Monorepo-Wide Test Execution Classification

To ensure complete transparency and prevent deceptive scoring, all **906 tests** across the repository have been strictly audited and classified into five standard categories:

```
+-------------------------------------------------------------------------------+
|                       MONOREPO TEST CLASSIFICATION MATRIX                     |
+--------------------------+----------------+----------------+------------------+
| Execution Category       | Test Count     | Percentage     | Verification     |
+--------------------------+----------------+----------------+------------------+
| REAL_LLM                 | 0              | 0.0%           | BLOCKED (No Key) |
| MOCKED_LLM               | 28             | 3.1%           | VERIFIED         |
| DATABASE_INTEGRATION     | 38             | 4.2%           | VERIFIED         |
| DETERMINISTIC_LOCAL      | 840            | 92.7%          | VERIFIED         |
| HUMAN_REVIEW_REQUIRED    | 0              | 0.0%           | N/A              |
+--------------------------+----------------+----------------+------------------+
| TOTAL                    | 906            | 100.0%         | 100.0% PASS      |
+--------------------------+----------------+----------------+------------------+
```

### Definitions:
1. **`REAL_LLM` (0 tests):** Tests making live network calls to commercial LLM APIs. Marked as **BLOCKED** because `GEMINI_API_KEY` is not present in the runtime environment.
2. **`MOCKED_LLM` (28 tests):** Tests validating provider adapters, circuit breakers, exponential backoff, and JSON parsing using recorded HTTP responses or mock providers.
3. **`DATABASE_INTEGRATION` (38 tests):** Tests executing real SQL queries against the local PostgreSQL test instance (`terra_ai_test` on port 2402), validating pool connection lifecycle and audit ledger persistence.
4. **`DETERMINISTIC_LOCAL` (840 tests):** Fast, hermetic, pure-Python unit tests covering Policy Gate, Query Normalizer, Kahn's algorithm DAG planning, GS1 check digits, OCR metrics, and memory quarantine gates.
5. **`HUMAN_REVIEW_REQUIRED` (0 tests):** Manual inspection tasks.

---

## 5. Auditor Recommendations for Benchmark Integrity

1. **Mandatory Execution Tagging:** Every benchmark report must explicitly display the `execution_category` field for every scenario and never claim live LLM performance for in-memory tests.
2. **Distinct Latency Metrics:** Separate local processing latency (< 1 ms), database latency (2–10 ms), and model inference latency (300–2000 ms) into isolated columns.
3. **No Blended Accuracy Scores:** Do not blend deterministic rule passes with probabilistic LLM generation metrics.
