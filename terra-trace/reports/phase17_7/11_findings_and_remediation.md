# Phase 17.7 — Technical Findings & Remediations

## Finding 1: Discrepancy in `DB_POOL_MAX` in `staging_service.yaml` (Medium Severity)
- **Issue:** `deploy/staging_service.yaml` configured `DB_POOL_MAX: "10"`, while `deploy/terraform/staging/main.tf` configured `DB_POOL_MAX: "5"`.
- **Risk:** If deployed via Knative YAML, peak connections would reach $10 \times 2 \times 2 \times 10 = 400$ connections. With 25 auxiliary connections, total would reach 425 (85% of Cloud SQL limit), leaving only 15% headroom.
- **Remediation:** Modified `deploy/staging_service.yaml` to set `DB_POOL_MAX: "5"`. Both configurations now strictly bound peak app connections to 200 (45% total utilization including auxiliary).

---

## Finding 2: `verify_checkpoint()` Omitted Underlying Ledger Content Hash Check (Low Severity)
- **Issue:** In `packages/audit/external_anchoring.py`, `verify_checkpoint()` originally fetched rows and checked the root digest over the stored `payload_sha256` column. If an attacker updated `sanitized_text` without altering the hash column, `verify_checkpoint()` would not catch the content modification if internal verification was skipped.
- **Remediation:** Added automatic internal integrity validation (`audit_backend.verify_integrity()`) inside `verify_checkpoint()`. Un-recomputed content modifications are now caught immediately before root digest checks.

---

## Finding 3: Missing Developer Workstation Tooling (Informational / Operational)
- **Issue:** Host Windows workstation lacks `terraform`, `gcloud`, and `docker` in `PATH`, and lacks `pip-audit`.
- **Impact:** Live dry-run terraform plans, image container builds, and vulnerability scans cannot be executed on the developer workstation.
- **Remediation:** Documented limitations honestly as `TOOL_UNAVAILABLE`. Automated CI/CD pipeline (Google Cloud Build) must execute these validations during the staging deployment workflow.

**Verdict: ALL FINDINGS REMEDIATED OR DOCUMENTED WITH SAFEGUARDS.**
