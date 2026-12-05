import subprocess
import sys
import time
import json
import os

python_exe = r"C:\Users\Admin\AppData\Local\Python\pythoncore-3.14-64\python.exe"
cwd = r"D:\Terra_ai\terra-trace"
out_dir = r"D:\Terra_ai\terra-trace\benchmarks\phase17_14"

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
print("\n".join(res_test.stdout.strip().splitlines()[-10:]))
if res_test.stderr:
    print("Pytest stderr:")
    print(res_test.stderr.strip()[:500])

# Parse pytest output
last_line = res_test.stdout.strip().splitlines()[-1] if res_test.stdout.strip() else ""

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
            "phase17_13_passed": 1106,
            "phase17_13_failed": 0,
            "phase17_13_skipped": 0,
            "phase17_13_warnings": 1,
            "phase17_13_time_s": 130.04
        }
    }
}

with open(os.path.join(out_dir, "regression_results.json"), "w", encoding="utf-8") as fh:
    json.dump(regression_data, fh, indent=2)

with open(os.path.join(out_dir, "pytest_full_output.log"), "w", encoding="utf-8") as fh:
    fh.write(res_test.stdout)

print("\nSaved regression evidence to benchmarks/phase17_14/regression_results.json")
