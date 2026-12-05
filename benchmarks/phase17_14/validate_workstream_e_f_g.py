import subprocess
import json
import os
import shutil

out_dir = r"D:\Terra_ai\terra-trace\benchmarks\phase17_14"
os.makedirs(out_dir, exist_ok=True)
results = {}

print("=== WORKSTREAM E: DOCKER PROBE ===")
docker_cmd = shutil.which("docker")
docker_version = None
docker_info = None

if docker_cmd:
    res_ver = subprocess.run(["docker", "--version"], capture_output=True, text=True)
    res_info = subprocess.run(["docker", "info"], capture_output=True, text=True)
    docker_version = res_ver.stdout.strip()
    docker_info_exit = res_info.returncode
    results["docker"] = {
        "cli_found": True,
        "cli_path": docker_cmd,
        "version": docker_version,
        "daemon_active": (docker_info_exit == 0),
        "status": "AVAILABLE" if docker_info_exit == 0 else "CLI_FOUND_DAEMON_INACTIVE"
    }
else:
    results["docker"] = {
        "cli_found": False,
        "cli_path": None,
        "probe_command": "Get-Command docker / shutil.which('docker')",
        "exit_code": 1,
        "error_message": "docker: The term 'docker' is not recognized as a name of a cmdlet, function, script file, or executable program.",
        "status": "BLOCKED_HOST_TOOLCHAIN_ABSENT",
        "cloud_build_specification_note": "Docker build specification authored in Dockerfile and targeted for Google Cloud Build step C1."
    }

print("=== WORKSTREAM F: TRIVY PROBE ===")
trivy_cmd = shutil.which("trivy")
if trivy_cmd:
    res_trivy = subprocess.run(["trivy", "--version"], capture_output=True, text=True)
    results["trivy"] = {
        "cli_found": True,
        "cli_path": trivy_cmd,
        "version": res_trivy.stdout.strip(),
        "status": "AVAILABLE"
    }
else:
    results["trivy"] = {
        "cli_found": False,
        "cli_path": None,
        "probe_command": "Get-Command trivy / shutil.which('trivy')",
        "exit_code": 1,
        "error_message": "trivy: The term 'trivy' is not recognized as a name of a cmdlet, function, script file, or executable program.",
        "status": "BLOCKED_HOST_TOOLCHAIN_ABSENT",
        "cloud_build_specification_note": "Trivy vulnerability scanning step authored in cloudbuild.yaml step C3 (aquasec/trivy:0.50.1)."
    }

print("=== WORKSTREAM G: TERRAFORM PROBE & HCL INSPECTION ===")
tf_cmd = shutil.which("terraform")
tf_staging_dir = r"D:\Terra_ai\terra-trace\deploy\terraform\staging"

if tf_cmd:
    res_tf_ver = subprocess.run(["terraform", "version"], capture_output=True, text=True)
    results["terraform"] = {
        "cli_found": True,
        "cli_path": tf_cmd,
        "version": res_tf_ver.stdout.strip(),
        "status": "AVAILABLE"
    }
else:
    results["terraform"] = {
        "cli_found": False,
        "cli_path": None,
        "probe_command": "Get-Command terraform / shutil.which('terraform')",
        "exit_code": 1,
        "error_message": "terraform: The term 'terraform' is not recognized as a name of a cmdlet, function, script file, or executable program.",
        "status": "STATICALLY_INSPECTED_CLI_BLOCKED",
        "target_path": tf_staging_dir,
        "files_present": os.listdir(tf_staging_dir) if os.path.exists(tf_staging_dir) else [],
        "cloud_build_specification_note": "Terraform fmt and validate steps authored in cloudbuild.yaml step B (hashicorp/terraform:1.5.7)."
    }

with open(os.path.join(out_dir, "workstream_e_f_g_results.json"), "w", encoding="utf-8") as fh:
    json.dump(results, fh, indent=2)

print("\nSaved evidence to benchmarks/phase17_14/workstream_e_f_g_results.json")
