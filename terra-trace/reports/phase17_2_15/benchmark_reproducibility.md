# Phase 17.2.15 — Benchmark Reproducibility Guide
## One-Command Reproduction Instructions & Artifact Inventory

**Harness Script:** `C:\Users\Admin\.gemini\antigravity\brain\1a3554fa-b147-4a2c-8b92-bd2375d31195\scratch\export_benchmark_artifacts.py`  
**Execution Environment:** Windows AMD64, Python 3.14.8  
**Audit Date:** 2026-11-21  

---

### 1. Single-Command Reproduction

The complete 100-case AI quality evaluation benchmark can be reproduced deterministically with zero external dependencies:

```powershell
& "C:\Users\Admin\AppData\Local\Python\pythoncore-3.14-64\python.exe" C:\Users\Admin\.gemini\antigravity\brain\1a3554fa-b147-4a2c-8b92-bd2375d31195\scratch\export_benchmark_artifacts.py
```

#### Expected Execution Output:
```
Exported inventory CSV to: d:\Terra_ai\terra-trace\reports\phase17_2_15\benchmark_case_inventory.csv
Exported results JSON to: d:\Terra_ai\terra-trace\reports\phase17_2_15\benchmark_independent_results.json
Total Passed: 100/100 (100.0%)
```

---

### 2. Artifact Deliverables Inventory

1. **`benchmark_case_inventory.csv`:**
   - **Path:** `d:\Terra_ai\terra-trace\reports\phase17_2_15\benchmark_case_inventory.csv`
   - **Size:** 11,688 bytes
   - **Record Count:** 100 rows + header
   - **Columns:** `case_id`, `category`, `query_lot`, `expected_publish`, `expected_verdict`, `epistemic_status`, `match_status`, `claim_count`, `citation_count`, `target_tenant`.

2. **`benchmark_independent_results.json`:**
   - **Path:** `d:\Terra_ai\terra-trace\reports\phase17_2_15\benchmark_independent_results.json`
   - **Size:** 60,268 bytes
   - **Structure:** Complete execution telemetry including per-case pass/fail status, actual vs expected verdict, latency in milliseconds, category aggregations, and Wilson Score Confidence Interval calculations.

---

### 3. Statistical Confidence Summary

- **Total Cases ($n$):** 100
- **Passed Cases:** 100 (100.0%)
- **Total Execution Time:** ~0.025 seconds
- **Average Per-Case Latency:** ~0.25 ms
- **95% Wilson Score Confidence Interval:**
  $$CI_{95} = \left[96.30\%, 100.00\%\right]$$
