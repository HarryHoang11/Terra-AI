# Terra Trace — Module Dependency Graph

Following Phase 18.1 architectural remediation:
- **Zero Circular Leaf Module Dependencies** (broke `packages.audit.privacy_logger` <-> `packages.audit.storage_backend` via `packages.schemas.audit`).
- **Zero Substrate Layer Inversions** (`packages.audit.storage_backend` now depends on `packages.config.settings` instead of `services.retrieval.repository_contract`).

```mermaid
flowchart BT
    Cfg["packages/config/settings.py<br/>& packages/schemas/*"] --> Obs["packages/observability/*"]
    Cfg --> Sec["packages/security/*"]
    Cfg --> Aud["packages/audit/*"]
    Cfg --> Prov["packages/providers/*"]
    Cfg --> Services["services/*<br/>(retrieval, verifier, vision, reasoning, exposure)"]
    Sec --> Services
    Aud --> Services
    Prov --> Services
    Obs --> Apps["apps/staging_app.py"]
    Services --> Orch["packages/orchestrator/* & packages/agents/*"]
    Sec --> Orch
    Aud --> Orch
    Prov --> Orch
    Orch --> Apps
    Services --> Apps
    Aud --> Apps
```

## Layer Rules Enforced
1. `packages/config` and `packages/schemas` depend exclusively on Python stdlib + `pydantic`.
2. Substrate packages (`packages/security`, `packages/audit`, `packages/providers`, `packages/observability`) NEVER import from `services/` or `apps/`.
3. Service capabilities (`services/*`) depend downward on substrate packages (`packages/schemas`, `packages/config`, `packages/security`, `packages/providers`), never on `apps/`.
4. Orchestration (`packages/orchestrator`, `packages/agents`) coordinates across `services/*` and substrate packages.
5. `apps/staging_app.py` wires lifecycles, pools, middleware, and HTTP routes at the outermost boundary.
