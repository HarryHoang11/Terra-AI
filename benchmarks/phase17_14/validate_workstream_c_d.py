import subprocess
import sys
import json
import os
import datetime

python_exe = r"C:\Users\Admin\AppData\Local\Python\pythoncore-3.14-64\python.exe"
req_lock = r"D:\Terra_ai\terra-trace\requirements.lock"
existing_sbom = r"D:\Terra_ai\terra-trace\cyclonedx-sbom.json"
out_dir = r"D:\Terra_ai\terra-trace\benchmarks\phase17_14"

os.makedirs(out_dir, exist_ok=True)
results = {}

print("=== WORKSTREAM C: PIP-AUDIT ===")
# 1. pip-audit version
res_ver = subprocess.run([python_exe, "-m", "pip_audit", "--version"], capture_output=True, text=True)
audit_ver = res_ver.stdout.strip()
print("pip-audit version:", audit_ver)

# 2. pip-audit JSON run
audit_start = datetime.datetime.now(datetime.timezone.utc).isoformat()
res_audit = subprocess.run([
    python_exe, "-m", "pip_audit",
    "-r", req_lock,
    "--format", "json"
], capture_output=True, text=True)

print("pip-audit exit code:", res_audit.returncode)
print("pip-audit stdout length:", len(res_audit.stdout))
if res_audit.stderr:
    print("pip-audit stderr:", res_audit.stderr.strip())

audit_data = {}
try:
    audit_data = json.loads(res_audit.stdout)
except Exception as e:
    print("Error parsing pip-audit json:", e)
    audit_data = {"raw": res_audit.stdout, "error": str(e)}

results["pip_audit"] = {
    "scanner": audit_ver,
    "scan_time_utc": audit_start,
    "exit_code": res_audit.returncode,
    "target": req_lock,
    "data": audit_data
}

# Save pip-audit json output directly
with open(os.path.join(out_dir, "pip_audit_raw.json"), "w", encoding="utf-8") as fh:
    fh.write(res_audit.stdout if res_audit.stdout else json.dumps(audit_data))

print("=== WORKSTREAM D: SBOM VALIDATION & REGENERATION ===")
# Inspect existing SBOM
existing_data = {}
if os.path.exists(existing_sbom):
    with open(existing_sbom, "r", encoding="utf-8") as fh:
        existing_data = json.load(fh)

print("Existing SBOM components count:", len(existing_data.get("components", [])))
print("Existing SBOM specVersion:", existing_data.get("specVersion"))
print("Existing SBOM serialNumber:", existing_data.get("serialNumber"))

# Regenerate SBOM via pip-audit --format cyclonedx-json
res_regen = subprocess.run([
    python_exe, "-m", "pip_audit",
    "-r", req_lock,
    "--format", "cyclonedx-json"
], capture_output=True, text=True)

print("Regenerate exit code:", res_regen.returncode)
regen_data = {}
try:
    regen_data = json.loads(res_regen.stdout)
except Exception as e:
    print("Error parsing regenerated SBOM json:", e)

# Save regenerated SBOM
with open(os.path.join(out_dir, "regenerated_cyclonedx_sbom.json"), "w", encoding="utf-8") as fh:
    fh.write(res_regen.stdout)

# Compare SBOMs
comp_existing = {c["name"]: c.get("version") for c in existing_data.get("components", [])}
comp_regen = {c["name"]: c.get("version") for c in regen_data.get("components", [])}

components_match = (comp_existing == comp_regen)
serial_match = (existing_data.get("serialNumber") == regen_data.get("serialNumber"))

comparison = {
    "existing_components_count": len(comp_existing),
    "regenerated_components_count": len(comp_regen),
    "components_match": components_match,
    "package_diff": {
        "in_existing_not_regen": list(set(comp_existing.keys()) - set(comp_regen.keys())),
        "in_regen_not_existing": list(set(comp_regen.keys()) - set(comp_existing.keys())),
        "version_mismatches": {
            k: {"existing": comp_existing[k], "regen": comp_regen[k]}
            for k in comp_existing if k in comp_regen and comp_existing[k] != comp_regen[k]
        }
    },
    "nondeterministic_fields": {
        "existing_serial": existing_data.get("serialNumber"),
        "regenerated_serial": regen_data.get("serialNumber"),
        "serial_matched": serial_match,
        "note": "serialNumber is a generated UUID per execution, expected to differ between runs."
    },
    "spec_version": {
        "existing": existing_data.get("specVersion"),
        "regenerated": regen_data.get("specVersion")
    },
    "scope_limitation": "SBOM reflects only Python packages in requirements.lock; does NOT include OS packages or base container layers."
}

results["sbom_comparison"] = comparison

with open(os.path.join(out_dir, "workstream_c_d_results.json"), "w", encoding="utf-8") as fh:
    json.dump(results, fh, indent=2)

print("\nSaved evidence to benchmarks/phase17_14/workstream_c_d_results.json")
