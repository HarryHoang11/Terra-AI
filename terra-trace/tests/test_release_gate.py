"""Automated Release Gate Runner Verification Suite (Phase 3 Enterprise Edition).

Validates that the 7-stage release gate runner script functions cleanly,
correctly evaluates all stages, and yields the expected CONDITIONAL decision
when environment blockers (Live DB / physical images) are present.
"""

from unittest.mock import patch
from scripts.release_gate import (
    StageResult,
    run_stage_prompt_registry,
    run_stage_schema_contracts,
    run_stage_security_ssrf,
    run_stage_audit_ledger,
    run_stage_database_environment,
    run_stage_physical_ocr_dataset,
    main,
)


def test_release_gate_stage_prompt_registry():
    res = run_stage_prompt_registry()
    assert isinstance(res, StageResult)
    assert res.stage_id == 1
    assert res.status == "PASS"
    assert "4 prompts verified" in res.details


def test_release_gate_stage_schema_contracts():
    res = run_stage_schema_contracts()
    assert isinstance(res, StageResult)
    assert res.stage_id == 2
    assert res.status == "PASS"


def test_release_gate_stage_security_ssrf():
    res = run_stage_security_ssrf()
    assert isinstance(res, StageResult)
    assert res.stage_id == 3
    assert res.status == "PASS"


def test_release_gate_stage_audit_ledger():
    res = run_stage_audit_ledger()
    assert isinstance(res, StageResult)
    assert res.stage_id == 4
    assert res.status == "PASS"


def test_release_gate_stage_database_environment_blocked():
    """When TERRA_TEST_DB_URL is not set, Stage 5 reports BLOCKED."""
    with patch("services.retrieval.repository_contract.get_test_database_url", return_value=None):
        res = run_stage_database_environment()
        assert isinstance(res, StageResult)
        assert res.stage_id == 5
        assert res.status == "BLOCKED"


def test_release_gate_stage_database_environment_pass():
    """When TERRA_TEST_DB_URL is configured and PostgreSQL is live, Stage 5 reports PASS."""
    res = run_stage_database_environment()
    assert isinstance(res, StageResult)
    assert res.stage_id == 5
    assert res.status == "PASS"


def test_release_gate_stage_physical_ocr_dataset_blocked():
    # When no images exist in repo, it should report BLOCKED
    res = run_stage_physical_ocr_dataset()
    assert isinstance(res, StageResult)
    assert res.stage_id == 6
    assert res.status == "BLOCKED"


def test_release_gate_main_orchestration():
    # Mock pytest stage to prevent infinite recursive invocation within pytest
    mock_pytest_res = StageResult(7, "Pytest Test Suite", "PASS", "151 passed", 10.0)
    with patch("scripts.release_gate.run_stage_pytest_suite", return_value=mock_pytest_res):
        exit_code = main()
        # Because stage 5 and 6 are BLOCKED but software stages PASS, decision is CONDITIONAL and exit_code is 0
        assert exit_code == 0
