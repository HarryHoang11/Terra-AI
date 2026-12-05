import subprocess
import sys
import time
import json
import os

python_exe = r"C:\Users\Admin\AppData\Local\Python\pythoncore-3.14-64\python.exe"
cwd = r"D:\Terra_ai\terra-trace"
out_dir = r"D:\Terra_ai\terra-trace\benchmarks\phase17_15"
os.makedirs(out_dir, exist_ok=True)

print("=== STEP 1: COMPILEALL ===")
t0_compile = time.perf_counter()
res_compile = subprocess.run([python_exe, "-m", "compileall", "."], cwd=cwd, capture_output=True, text=True)
t_compile = time.perf_counter() - t0_compile
print("Compileall exit code:", res_compile.returncode)
print(f"Compileall completed in {t_compile:.2f}s")

print("=== STEP 2: FULL PYTEST REGRESSION ===")
t0_test = time.perf_counter()
res_test = subprocess.run([python_exe, "-m", "pytest", "-q"], cwd=cwd, capture_output=True, text=True)
t_test = time.perf_counter() - t0_test
print("Pytest exit code:", res_test.returncode)
print(f"Pytest completed in {t_test:.2f}s")
print("Pytest stdout tail:")
lines = res_test.stdout.strip().splitlines()
print("\n".join(lines[-10:] if len(lines) >= 10 else lines))
if res_test.stderr:
    print("Pytest stderr:")
    print(res_test.stderr.strip()[:500])

last_line = lines[-1] if lines else ""

regression_data = {
    "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    "compileall": {
        "command": "python -m compileall .",
        "exit_code": res_compile.returncode,
        "duration_seconds": round(t_compile, 2)
    },
    "pytest": {
        "command": "python -m pytest -q",
        "exit_code": res_test.returncode,
        "duration_seconds": round(t_test, 2),
        "raw_summary": last_line,
        "baseline_comparison": {
            "phase17_14_passed": 1106,
            "new_packaging_tests": 7,
            "expected_passed": 1113,
            "phase17_14_failed": 0,
            "phase17_14_warnings": 1
        }
    }
}

with open(os.path.join(out_dir, "regression_results.json"), "w", encoding="utf-8") as fh:
    json.dump(regression_data, fh, indent=2)

with open(os.path.join(out_dir, "pytest_full_output.log"), "w", encoding="utf-8") as fh:
    fh.write(res_test.stdout)

print("\nSaved regression evidence to benchmarks/phase17_15/regression_results.json")
