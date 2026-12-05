import subprocess
import sys
import json
import os
import shutil

python_exe = r"C:\Users\Admin\AppData\Local\Python\pythoncore-3.14-64\python.exe"
req_lock = r"D:\Terra_ai\terra-trace\requirements.lock"
scratch_venv = r"D:\Terra_ai\terra-trace\scratch\venv_phase17_14"

results = {}

print("=== 1. HOST PIP CHECK ===")
res1 = subprocess.run([python_exe, "-m", "pip", "check"], capture_output=True, text=True)
print("Exit code:", res1.returncode)
print("Stdout:", res1.stdout.strip())
print("Stderr:", res1.stderr.strip())
results["host_pip_check"] = {
    "exit_code": res1.returncode,
    "stdout": res1.stdout.strip(),
    "stderr": res1.stderr.strip()
}

print("=== 2. DRY-RUN WITH REQUIRE-HASHES ===")
res2 = subprocess.run([python_exe, "-m", "pip", "install", "--dry-run", "--require-hashes", "-r", req_lock], capture_output=True, text=True)
print("Exit code:", res2.returncode)
results["host_dry_run"] = {
    "exit_code": res2.returncode,
    "stdout_summary": res2.stdout.strip()[:300],
    "stderr_summary": res2.stderr.strip()[:300]
}

print("=== 3. CREATING FRESH VENV ===")
if os.path.exists(scratch_venv):
    shutil.rmtree(scratch_venv, ignore_errors=True)

res3 = subprocess.run([python_exe, "-m", "venv", scratch_venv], capture_output=True, text=True)
print("Venv create exit code:", res3.returncode)
results["venv_creation"] = {
    "exit_code": res3.returncode,
    "venv_path": scratch_venv
}

venv_python = os.path.join(scratch_venv, "Scripts", "python.exe")
if not os.path.exists(venv_python):
    venv_python = os.path.join(scratch_venv, "bin", "python")

print("=== 4. INSTALL IN FRESH VENV --REQUIRE-HASHES ===")
res4 = subprocess.run([venv_python, "-m", "pip", "install", "--no-cache-dir", "--require-hashes", "-r", req_lock], capture_output=True, text=True)
print("Install exit code:", res4.returncode)
results["clean_venv_install"] = {
    "exit_code": res4.returncode,
    "stderr": res4.stderr.strip() if res4.stderr else ""
}

print("=== 5. FRESH VENV PIP CHECK ===")
res5 = subprocess.run([venv_python, "-m", "pip", "check"], capture_output=True, text=True)
print("Pip check exit code:", res5.returncode)
print("Pip check stdout:", res5.stdout.strip())
results["clean_venv_pip_check"] = {
    "exit_code": res5.returncode,
    "stdout": res5.stdout.strip()
}

print("=== 6. FRESH VENV PACKAGE LIST ===")
res6 = subprocess.run([venv_python, "-m", "pip", "list", "--format=json"], capture_output=True, text=True)
installed = json.loads(res6.stdout)
print(f"Installed count: {len(installed)}")
results["clean_venv_packages"] = installed
for pkg in installed:
    print(f"  {pkg['name']}: {pkg['version']}")

print("=== 7. FRESH VENV ATTEMPT IMPORT OF apps.staging_app ===")
test_code = """
import sys
sys.path.insert(0, r"D:\\Terra_ai\\terra-trace")
sys.path.insert(0, r"D:\\Terra_ai\\terra-trace\\packages")
try:
    from apps.staging_app import app
    print("SUCCESS: apps.staging_app imported successfully")
except Exception as exc:
    import traceback
    print("FAILED_IMPORT:", type(exc).__name__, str(exc))
    traceback.print_exc()
"""
res7 = subprocess.run([venv_python, "-c", test_code], capture_output=True, text=True)
print("Import test exit code:", res7.returncode)
print("Import test stdout:\n", res7.stdout.strip())
print("Import test stderr:\n", res7.stderr.strip())
results["staging_app_import_test"] = {
    "exit_code": res7.returncode,
    "stdout": res7.stdout.strip(),
    "stderr": res7.stderr.strip()
}

# Save results for evidence
os.makedirs(r"D:\Terra_ai\terra-trace\benchmarks\phase17_14", exist_ok=True)
with open(r"D:\Terra_ai\terra-trace\benchmarks\phase17_14\workstream_b_results.json", "w", encoding="utf-8") as fh:
    json.dump(results, fh, indent=2)

print("\nSaved evidence to benchmarks/phase17_14/workstream_b_results.json")
