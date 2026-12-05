# Phase 18.0 — Baseline Dependency Inventory

**Evidence:** `reports/phase18/evidence/baseline_supply_chain.json`, `requirements.in`, `requirements.lock`, `cyclonedx-sbom.json`

---

## 1. Lockfile & SBOM Verification

- **`pip check`:** Exit Code `0` (`No broken requirements found.`)
- **`pip-audit -r requirements.lock --format json`:** Exit Code `0` — **26 packages audited**, **0 known vulnerabilities detected** within PyPI/OSV coverage.
- **Discrepancy Reconciled vs Phase 17.15 Summary Text:** Phase 17.15 markdown text reported "25 packages", whereas `requirements.lock` and `cyclonedx-sbom.json` actually contain **26 packages** (Phase 17.15 regex omitted `psycopg[binary,pool]==3.3.9` because of the comma inside `[binary,pool]`). Both counts match `pip-audit`'s 26 dependencies cleanly.
- **SBOM License Gap:** `cyclonedx-sbom.json` has `specVersion: "1.4"`, `components: 26`, `dependencies: 26`, **0 license metadata entries populated** (`licenses_present: 0`). License inspection/enrichment is needed in Phase 18.
- **CI Workflow Mismatch (`.github/workflows/ci.yml`):** Targets Python `3.11`/`3.12` and runs `pip install pydantic pytest pytest-asyncio`, completely omitting `requirements.lock` (`psycopg-binary`, `pgvector`, `cryptography`, `starlette`, `httpx`, `requests`, `Pillow`).
- **Limitation:** `pip-audit` covers declared Python dependencies only; it does not scan Debian OS packages inside `python:3.14-slim` or native libraries.
