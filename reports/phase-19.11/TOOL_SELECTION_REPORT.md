# TERRA AI — PHASE 19.11 INTELLIGENT TOOL SELECTION REPORT

**Components Covered:**  
- [tools.py](file:///D:/Terra_ai/terra-trace/packages/orchestrator/tools.py) (`BaseTool`, `ToolRegistry`, 8 domain/safety tools)  
- [tool_selector.py](file:///D:/Terra_ai/terra-trace/packages/orchestrator/tool_selector.py) (`IntelligentToolSelector`, `DEFAULT_ROLE_PERMISSIONS`, `resolve_caller_permissions`)  
- [planner.py](file:///D:/Terra_ai/terra-trace/packages/orchestrator/planner.py) (`ALLOWLISTED_TOOLS` harmonized with `web_fetcher`)

---

## 1. Centralized Tool Registry Metadata Model

`BaseTool` and all 8 built-in tools (`rag_retrieval`, `ocr_inspection`, `web_fetcher`, `policy_check`, `cross_domain_reasoning`, `hybrid_retrieval`, `exposure_assessment`, `risk_assessment`) expose typed `ToolMetadata` descriptors cleanly via `ToolRegistry.get_metadata()` and `list_tool_metadata()`:

- `tool_name`, `description`
- `input_schema` (Pydantic JSON Schema) & optional `output_schema` (`output_model`)
- `required_permissions` (e.g., `("read", "network:egress")` on `web_fetcher`)
- `risk_classification` (`low`, `elevated`, `high`, `critical`)
- `timeout_seconds` & `is_idempotent`
- `available` / `availability_reason` (`check_availability()`)
- `expected_output_type`, `cost_tier`, and `capabilities`

---

## 2. Multi-Factor Selection & Permission Enforcement

`IntelligentToolSelector.select_for_subtask()` scores eligible registered tools across:
1. **Availability:** Offline/unconfigured tools (`repository=None`, `ocr_engine=None`, `fetcher=None`) are rejected before scheduling.
2. **Risk Ceiling:** Candidates exceeding `max_risk_tier` are rejected.
3. **RBAC Role Permissions:** Checks `required_permissions` against resolved caller roles (`guest` cannot run egress `web_fetcher` or `evidence:correlate`; `auditor`/`admin` retain `network:egress`).
4. **Non-Bypassable Policy Gate:** Calls `PolicyGateEngine.check_action_policy()` on candidate `tool_input` and domain context before selection and again at `authorize_and_execute()`. Any unregistered tool, SSRF target (`169.254.169.254`, private LAN, localhost), dangerous shell string, or model elevation flag (`override_policy`, `admin_override`, `llm_authorized`, `skip_verification`) fails closed.
5. **Input Completeness, Cost, Risk & History:** Validates schema required fields, rewards capability and input affinity, penalizes higher `cost_tier`/`risk_classification`, and deprioritizes tools that previously failed in the workflow while nominating `fallback_tool`.

---

## 3. Post-Execution Validation & Multi-Tenant Context Propagation

- **Output Validation:** `ToolRegistry.execute()` and `IntelligentToolSelector.authorize_and_execute()` validate returned tool payloads via `BaseTool.validate_output(res.data)` whenever `output_model` is declared, converting malformed tool payloads into structured non-transient failures.
- **Tenant Propagation Fix Discovery:** Phase 19.11 testing revealed that `RAGRetrievalTool.run()` previously did not forward `context["tenant_id"]` into `EvidenceRepository` lookup methods (`find_by_lot_or_barcode`, `get_records_by_ids`, `find_by_entity_id`, `search_by_vector`). `RAGRetrievalTool.run()` now safely inspects target method signatures and propagates `tenant_id` cleanly, ensuring tenant-isolated retrieval in both `InMemoryEvidenceRepository` and `PostgresEvidenceRepository`.
