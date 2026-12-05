# Phase 19.9 — Dependency & Reproducibility Review

**Evidence:** [requirements.in](file:///D:/Terra_ai/terra-trace/requirements.in), [requirements.lock](file:///D:/Terra_ai/terra-trace/requirements.lock), [cyclonedx-sbom.json](file:///D:/Terra_ai/terra-trace/cyclonedx-sbom.json), [pyproject.toml](file:///D:/Terra_ai/terra-trace/pyproject.toml), [04_dependency_and_clean_clone_audit.json](file:///D:/Terra_ai/terra-trace/reports/phase19/evidence/phase19_9/04_dependency_and_clean_clone_audit.json), [04b_cross_refs_and_sizes.json](file:///D:/Terra_ai/terra-trace/reports/phase19/evidence/phase19_9/04b_cross_refs_and_sizes.json), [04e_ci_imports_and_lock_checks.json](file:///D:/Terra_ai/terra-trace/reports/phase19/evidence/phase19_9/04e_ci_imports_and_lock_checks.json)

---

## 1. Top-Level Dependency Spec Consistency (`pyproject.toml` vs `requirements.in`)

Both [pyproject.toml](file:///D:/Terra_ai/terra-trace/pyproject.toml) (`[project.dependencies]`) and [requirements.in](file:///D:/Terra_ai/terra-trace/requirements.in) declare the exact same **`10` core runtime packages**:
`pydantic>=2.0.0`, `starlette>=0.37.0`, `uvicorn>=0.30.0`, `httpx>=0.27.0`, `anyio>=4.0.0`, `psycopg[pool,binary]>=3.2.0`, `pgvector>=0.2.0`, `cryptography>=42.0.0`, `requests>=2.31.0`, `Pillow>=10.0.0`.

- **Optional Runtime KMS Providers (`boto3`, `botocore`, `hvac`):** Verified via AST/source search (`04b_cross_refs_and_sizes.json`) that all imports of `boto3`, `botocore`, and `hvac` live inside lazy method bodies in `packages/security/kms_provider.py` (`AWSKMSProvider` lines 546–547, `VaultKMSProvider` line 728) and raise explicit `KMSError` / `KMSUnavailableError` when omitted (declared separately under `[project.optional-dependencies].kms`). Core runtime import and app boot do **not** require `boto3`/`hvac`.

---

## 2. Hash-Pinned Lock & CycloneDX SBOM Parity (`requirements.lock` vs `cyclonedx-sbom.json`)

| Metric | Observed Value | Verification Status |
|---|---|---|
| Resolved packages in `requirements.lock` | `26` packages | **VERIFIED** (`04_dependency_and_clean_clone_audit.json`) |
| Embedded SHA-256 hashes in `requirements.lock` | `660` `--hash=sha256:...` entries | **VERIFIED** |
| CycloneDX components in `cyclonedx-sbom.json` | `26` components | **VERIFIED** |
| Lock vs SBOM diffs (`in_lock_only`, `in_sbom_only`, `version_mismatches`) | `[]`, `[]`, `{}` (**`0` mismatches**) | **VERIFIED** |
| Local `python -m pip check` & `pip_audit` | `0` broken requirements (`Exit 0`), `0` CVEs (`phase19_pip_audit.json`) | **EXECUTED LOCALLY** |

### Multi-Platform Hash Coverage (`04e_ci_imports_and_lock_checks.json`)
Binary/platform-specific packages include full PyPI wheel/sdist SHA-256 hash sets suitable for both Linux (`python:3.14-slim` Docker / Ubuntu CI) and Windows (`windows-unit-smoke`):
- `psycopg-binary==3.3.9`: `66` hashes
- `pydantic-core==2.50.5`: `140` hashes
- `cryptography==50.0.2`: `59` hashes
- `pillow==13.0.0`: `83` hashes
- `cffi==2.1.1`: `100` hashes
- Pure-Python packages (`annotated-types`, `anyio`, `certifi`, `click`, `h11`, `httpcore`, `httpx`, `idna`, `pgvector`, `psycopg[binary,pool]`, `psycopg-pool`, `pycparser`, `pydantic`, `requests`, `starlette`, `typing-extensions`, `typing-inspection`, `tzdata`, `urllib3`, `uvicorn`): `2` hashes each (wheel + sdist), except `charset-normalizer` (`172`).

**Non-Blocking Provenance Observation (`requirements.lock` Header Comments):**  
Lines 1–6 and `# via -r ...` lines in `requirements.lock` reference `D:\Terra_ai\terra-trace\scratch\test_requirements.in` (`0` impact on `pip install --require-hashes -r requirements.lock`, which ignores `#` comments, though regenerating cleanly via `pip-compile --generate-hashes requirements.in -o requirements.lock` in a future commit will remove the local scratch comment path).

---

## 3. Internal Module, DB Migration & Fixture Dependencies

| Dependency Area | Observed Facts | Clean-Clone Safe? |
|---|---|---|
| **Untracked internal imports referenced by tracked code/tests** | Exact `7` internal modules (`04_dependency_and_clean_clone_audit.json`): `packages.config.settings`, `packages.db`, `packages.db.migrator`, `packages.observability`, `packages.observability.logging`, `packages.observability.metrics`, `packages.schemas.audit`. | **YES — IF AND ONLY IF** all Bucket **A** files (`packages/config/`, `packages/db/`, `packages/observability/`, `packages/schemas/audit.py`) are committed together with the modified files. |
| **Bare top-level imports (`from schemas...` vs `from packages.schemas...`)** | `bare_internal_imports_without_packages_prefix: []` (`0` occurrences across `apps/`, `packages/`, `services/`). | **YES** (clean `PYTHONPATH=.` works across CI scripts without requiring `PYTHONPATH=packages`). |
| **Database migrations (`db/migrations/`)** | `3` ordered SQL scripts (`001`, `002`, `003`) required by `.github/workflows/ci.yml` (`SchemaMigrator`) and `test_database_excellence_phase18.py`. Note: [Dockerfile](file:///D:/Terra_ai/terra-trace/Dockerfile) does not `COPY db/ ./db/`, so DB migrations run externally via CI/job before container traffic, not inside container entrypoint. | **YES** (with Bucket **B** committed + external migration execution model). |
| **Test fixtures & filesystem refs** | `22` refs in tracked tests resolve to tracked `tests/fixtures/evidence_cases.jsonl`, tracked `tests/fixtures/images` (empty -> expected `NO_IMAGES` Stage 6 state), or `benchmarks/phase17_2_5|6|7` (tracked at `HEAD`). Zero code/test refs to untracked `benchmarks/phase17_8..15`, `reports/phase17_8..19`, or `scratch/`. | **YES** |
