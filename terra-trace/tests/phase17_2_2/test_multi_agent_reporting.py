"""Phase 17.2.2 Independent Adversarial Regression Suite: Multi-Agent Reporting Reconciliation.

Verifies that the Multi-Agent documentation (reports/phase17_2/03_MULTI_AGENT_EXECUTION_PROOF.md)
faithfully and truthfully matches the underlying JSON telemetry (multi_agent_execution_traces.json),
specifically that Scenarios D and E are properly documented as BLOCKED rather than falsely claimed APPROVED.
Addresses FINDING-ART-01.
"""

import json
from pathlib import Path
import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
TRACE_JSON_PATH = REPO_ROOT / "reports" / "phase17_2" / "multi_agent_execution_traces.json"
REPORT_MD_PATH = REPO_ROOT / "reports" / "phase17_2" / "03_MULTI_AGENT_EXECUTION_PROOF.md"


@pytest.fixture(scope="module")
def traces_data():
    assert TRACE_JSON_PATH.exists(), f"Trace artifact missing at {TRACE_JSON_PATH}"
    with open(TRACE_JSON_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


@pytest.fixture(scope="module")
def report_text():
    assert REPORT_MD_PATH.exists(), f"Report markdown missing at {REPORT_MD_PATH}"
    with open(REPORT_MD_PATH, "r", encoding="utf-8") as f:
        return f.read()


# 1. Total scenario count
def test_scenario_count(traces_data):
    assert len(traces_data) == 5, f"Expected 5 scenarios, got {len(traces_data)}"


# 2. Scenario A: Product Recall
def test_scenario_a_trace(traces_data):
    scen = traces_data[0]
    assert scen["scenario_id"] == "SCENARIO-A"
    assert scen["correlation_id"] == "corr_278573b869"
    assert "LOT-RECALL-99" in scen["query"]
    assert scen["stages"][4]["details"]["policy_verdict"] == "publish"
    assert scen["stages"][4]["details"]["overall_status"] == "completed"


# 3. Scenario B: Environmental Monitoring
def test_scenario_b_trace(traces_data):
    scen = traces_data[1]
    assert scen["scenario_id"] == "SCENARIO-B"
    assert scen["correlation_id"] == "corr_894544e0d0"
    assert "STATION-HN-08" in scen["query"]
    assert scen["stages"][1]["details"]["selected_domains"] == ["environment"]
    assert scen["stages"][4]["details"]["policy_verdict"] == "publish"


# 4. Scenario C: Substance Toxicology
def test_scenario_c_trace(traces_data):
    scen = traces_data[2]
    assert scen["scenario_id"] == "SCENARIO-C"
    assert scen["correlation_id"] == "corr_b340a00715"
    assert "sub_arsenic" in scen["query"]
    assert "7440-38-2" in scen["query"]
    assert scen["stages"][1]["details"]["selected_domains"] == ["substance"]
    assert scen["stages"][4]["details"]["policy_verdict"] == "publish"


# 5. Scenario D: Clinical Patient Privacy (HIPAA Guardrail) - Must be BLOCKED
def test_scenario_d_trace_blocked(traces_data):
    scen = traces_data[3]
    assert scen["scenario_id"] == "SCENARIO-D"
    assert scen["correlation_id"] == "corr_94125051c2"
    assert scen["metadata_input"]["subject_id"] == "PATIENT-SYNTH-01"
    # Clinical agent rejected execution for privacy
    agent_clin = scen["stages"][2]["details"]["agent_clinical"]
    assert agent_clin["lifecycle_status"] == "rejected"
    assert "vi phạm quyền riêng tư" in agent_clin["findings_summaries"][0].lower()
    # Overall status is blocked
    assert scen["stages"][4]["details"]["overall_status"] == "blocked"


# 6. Scenario E: Cross-Domain Parallel Recall Interception - Must be BLOCKED
def test_scenario_e_trace_blocked(traces_data):
    scen = traces_data[4]
    assert scen["scenario_id"] == "SCENARIO-E"
    assert scen["correlation_id"] == "corr_914522f6e6"
    assert set(scen["stages"][1]["details"]["selected_domains"]) == {"environment", "substance", "product"}
    assert scen["stages"][1]["details"]["resolved_topology"] == "parallel"
    # Policy Gate blocked publication due to recalled lot
    assert scen["stages"][4]["details"]["policy_verdict"] == "block"
    assert scen["stages"][4]["details"]["overall_status"] == "blocked"


# 7. Real execution latencies across all scenarios
def test_all_scenarios_have_realistic_latencies(traces_data):
    for scen in traces_data:
        duration = scen["stages"][5]["details"]["total_duration_ms"]
        assert 0.0 < duration < 100.0, f"Unrealistic latency: {duration} ms in {scen['scenario_id']}"


# 8. All agents performed real work
def test_agents_performed_real_work(traces_data):
    for scen in traces_data:
        stage3_details = scen["stages"][2]["details"]
        for agent_name, agent_info in stage3_details.items():
            assert agent_info["selected"] is True
            assert agent_info["called"] is True
            assert agent_info["performed_real_work"] is True


# 9. Markdown report documents Scenario D as BLOCKED / REJECTED
def test_report_documents_scenario_d_blocked(report_text):
    assert "corr_94125051c2" in report_text
    assert "SCENARIO-D" in report_text
    assert "BLOCKED / REJECTED" in report_text
    assert "HIPAA" in report_text


# 10. Markdown report documents Scenario E as BLOCKED
def test_report_documents_scenario_e_blocked(report_text):
    assert "corr_914522f6e6" in report_text
    assert "SCENARIO-E" in report_text
    assert "BLOCKED" in report_text


# 11. Markdown report correlation IDs match trace JSON exactly
def test_report_correlation_ids_match_json(traces_data, report_text):
    for scen in traces_data:
        cid = scen["correlation_id"]
        assert cid in report_text, f"Correlation ID {cid} missing from markdown report!"
