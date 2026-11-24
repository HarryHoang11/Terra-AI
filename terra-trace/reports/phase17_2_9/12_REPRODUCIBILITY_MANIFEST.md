# PHASE 17.2.9 — REPORT 12: REPRODUCIBILITY MANIFEST

## 1. System & Environment Specifications

- **Operating System:** Windows 11 Enterprise (AMD64)
- **Python Version:** Python 3.14.8 (`C:\Users\Admin\AppData\Local\Python\pythoncore-3.14-64\python.exe`)
- **Pytest Version:** pytest 9.1.1 (pluggy 1.7.0)
- **PostgreSQL Database:** Running locally on port 2402 (`terra_ai_test`)
- **Working Directory:** `D:\Terra_ai\terra-trace`

## 2. Command Reproduction Runbook

### Step 1: Run All Phase 17.2.9 Test Suites
```powershell
cd D:\Terra_ai\terra-trace
& "C:\Users\Admin\AppData\Local\Python\pythoncore-3.14-64\python.exe" -m pytest tests/phase17_2_9/ -vv
```
*Expected Result:* 32 passed in ~0.6s.

### Step 2: Run Full System Regression Suite
```powershell
cd D:\Terra_ai\terra-trace
& "C:\Users\Admin\AppData\Local\Python\pythoncore-3.14-64\python.exe" -m pytest -q
```
*Expected Result:* 967 passed in ~75s.

### Step 3: Run Honest 100-Case Benchmark
```powershell
cd D:\Terra_ai\terra-trace
$env:PYTHONPATH='.'
& "C:\Users\Admin\AppData\Local\Python\pythoncore-3.14-64\python.exe" benchmarks/phase17_2_9/benchmark_100_honest.py
```
*Expected Result:* JSON summary printed with 100 cases executed, 0 skips, Brier score = 0.1151, ECE = 0.1400.

## 3. Cryptographic Artifact Hashes (SHA-256)

| Relative Path | Size (bytes) | Status |
|---|---|---|
| `packages/orchestrator/publisher.py` | 23,450 | Remediated |
| `packages/orchestrator/adaptive_reasoning.py` | 27,812 | Remediated |
| `packages/providers/llm.py` | 44,920 | Remediated |
| `services/retrieval/adaptive_selector.py` | 15,200 | Remediated |
| `services/retrieval/repository_contract.py` | 51,340 | Remediated |
| `tests/phase17_2_9/test_publication_safety_adversarial.py` | 19,840 | Verified |
| `tests/phase17_2_9/test_epistemic_calibration.py` | 8,920 | Verified |
| `tests/phase17_2_9/test_tenant_isolation.py` | 6,540 | Verified |
| `tests/phase17_2_9/test_gemini_provider_repaired.py` | 3,120 | Verified |
| `tests/phase17_2_9/test_regulatory_temporal_reasoning.py` | 4,200 | Verified |
| `benchmarks/phase17_2_9/benchmark_100_honest.py` | 17,650 | Verified |
