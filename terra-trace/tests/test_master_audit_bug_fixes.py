"""Comprehensive Regression Test Suite for Verified Master Audit Bug Fixes.

Phase 9K Independent Verification and Hardening:
Validates the resolution of verified defects with both positive and negative behavioral coverage:
1. _default_synthesis_handler properly recognizes and cites ReviewStatus.VERIFIED evidence,
   while strictly excluding ReviewStatus.RAW and ReviewStatus.REJECTED evidence, and deduplicating records.
2. CompoundAISystem._extract_identifiers discriminates user_lot and user_barcode,
   protecting against date-based lot false positives, and proves that barcode mismatches
   are enforced downstream by PolicyGateEngine to block publication.
3. SafeHTTPFetcher module exports and uses typing.Set without runtime NameError during type inspection.
4. PhysicalOCREvaluationHarness.validate_image_file cleanly reports I/O errors and corrupt headers.
5. PolicyGateEngine potability evaluation directly inspects evidence without creating dummy objects,
   and blocks indirect telemetry claiming water potability.
6. TaskExecutionEngine logs an audit event and records persistence errors in plan metadata.
7. Release Gate Stage 7 handles subprocess timeouts gracefully as FAIL, blocking deployment in strict mode.
"""

from __future__ import annotations

import subprocess
import typing
from unittest.mock import MagicMock, patch
import pytest

from packages.audit.privacy_logger import PrivacyAuditLogger
from packages.orchestrator.compound_system import CompoundAISystem
from packages.orchestrator.executor import TaskExecutionEngine
from packages.orchestrator.tools import ToolRegistry
from packages.schemas.answer import ClaimType, GroundedAnswer, GroundedCitation, MatchStatus, SynthesizedClaim
from packages.schemas.evidence import EvidenceRecord, ReviewStatus
from packages.schemas.plan import PlanStatus, StepStatus, StepType, TaskPlan, TaskStep
from packages.schemas.verification import IssueCode, VerifierDecision
from packages.security.http_fetcher import SafeHTTPFetcher
from scripts.release_gate import run_stage_pytest_suite
from services.verifier.policy_gate import PolicyGateEngine
from services.vision.ocr_harness import PhysicalOCREvaluationHarness


# ==============================================================================
# 1. VERIFIED EVIDENCE CITATION IN SYNTHESIZER (DEF-01)
# ==============================================================================

def test_default_synthesis_handler_cites_verified_evidence():
    """Verify that _default_synthesis_handler recognizes ReviewStatus.VERIFIED evidence."""
    engine = TaskExecutionEngine(tool_registry=ToolRegistry())

    verified_ev = EvidenceRecord(
        evidence_id="EVID-VERIFIED-01",
        source_id="regulatory_bulletin",
        publisher="Bộ Y Tế",
        entity_type="recall_notice",
        entity_id="VN-RECALL-2026-01",
        lot_or_barcode="LOT-2026-V",
        raw_artifact_hash="a" * 64,
        review_status=ReviewStatus.VERIFIED,
        extracted_fields={"affected_lots": ["LOT-2026-V"], "hazard": "microbial_contamination"},
    )

    tool_input = {"query": "Kiểm tra thu hồi lô LOT-2026-V", "target_lot": "LOT-2026-V"}
    answer: GroundedAnswer = engine._default_synthesis_handler(tool_input, [verified_ev])

    assert answer.match_status == MatchStatus.EXACT_MATCH
    assert len(answer.citations) >= 1
    assert answer.citations[0].evidence_id == "EVID-VERIFIED-01"
    assert "LOT-2026-V" in answer.citations[0].excerpt
    assert len(answer.claims) >= 1
    assert "EVID-VERIFIED-01" in answer.claims[0].evidence_ids


def test_default_synthesis_handler_excludes_raw_and_rejected_evidence():
    """Negative Test: Verify that RAW and REJECTED evidence cannot be cited in published answers."""
    engine = TaskExecutionEngine(tool_registry=ToolRegistry())

    raw_ev = EvidenceRecord(
        evidence_id="EVID-RAW-01",
        source_id="ocr_stream",
        publisher="Camera",
        entity_type="packaging_text",
        lot_or_barcode="LOT-RAW-01",
        raw_artifact_hash="b" * 64,
        review_status=ReviewStatus.RAW,
    )
    rejected_ev = EvidenceRecord(
        evidence_id="EVID-REJECTED-02",
        source_id="untrusted_blog",
        publisher="RandomBlog",
        entity_type="rumor",
        lot_or_barcode="LOT-REJ-02",
        raw_artifact_hash="c" * 64,
        review_status=ReviewStatus.REJECTED,
    )

    tool_input = {"query": "Kiểm tra lô LOT-RAW-01", "target_lot": "LOT-RAW-01"}
    answer = engine._default_synthesis_handler(tool_input, [raw_ev, rejected_ev])

    # Neither RAW nor REJECTED should be cited or produce positive claim matches
    assert answer.match_status == MatchStatus.NO_MATCH
    assert len(answer.citations) == 0
    assert len(answer.claims) == 0


def test_default_synthesis_handler_deduplicates_duplicate_evidence():
    """Verify that passing identical duplicate evidence records produces deduplicated citations."""
    engine = TaskExecutionEngine(tool_registry=ToolRegistry())

    ev1 = EvidenceRecord(
        evidence_id="EVID-DUP-01",
        source_id="official_gazette",
        publisher="Cục ATTP",
        entity_type="recall_notice",
        lot_or_barcode="LOT-DUP-1",
        raw_artifact_hash="d" * 64,
        review_status=ReviewStatus.VERIFIED,
    )
    ev2 = EvidenceRecord(
        evidence_id="EVID-DUP-01",  # Same ID
        source_id="official_gazette",
        publisher="Cục ATTP",
        entity_type="recall_notice",
        lot_or_barcode="LOT-DUP-1",
        raw_artifact_hash="d" * 64,
        review_status=ReviewStatus.VERIFIED,
    )

    answer = engine._default_synthesis_handler({"query": "Check duplicate"}, [ev1, ev2])
    assert len(answer.citations) == 1
    assert answer.claims[0].evidence_ids == ["EVID-DUP-01"]


# ==============================================================================
# 2. IDENTIFIER EXTRACTION: BARCODE VS LOT DISCRIMINATION (DEF-02)
# ==============================================================================

def test_compound_system_extracts_both_lot_and_barcode():
    """Verify CompoundAISystem._extract_identifiers accurately discriminates lots and barcodes."""
    system = CompoundAISystem()

    # Query with barcode only
    ctx_bar = system._extract_identifiers("Kiểm tra sản phẩm mã vạch 8934567890123", {})
    assert ctx_bar.get("user_barcode") == "8934567890123"
    assert "user_lot" not in ctx_bar

    # Query with lot only
    ctx_lot = system._extract_identifiers("Sản phẩm số lô LOT-VN-2026 có an toàn không?", {})
    assert ctx_lot.get("user_lot") == "LOT-VN-2026"
    assert "user_barcode" not in ctx_lot

    # Query with both lot and barcode
    ctx_both = system._extract_identifiers(
        "Kiểm tra lô LOT-999 mã vạch 8931234567890",
        {"barcode": "8931234567890", "lot": "LOT-999"},
    )
    assert ctx_both.get("user_lot") == "LOT-999"
    assert ctx_both.get("user_barcode") == "8931234567890"

    # Backwards-compatible single identifier
    assert system._extract_identifier("Mã vạch 8934567890123", {}) == "8934567890123"


def test_compound_system_preserves_leading_zeros_and_rejects_ambiguous_numbers():
    """Verify leading zeros in barcodes are preserved, and ambiguous 8-digit numbers without keywords are not barcodes."""
    system = CompoundAISystem()

    # Leading zero in metadata barcode
    ctx_leading = system._extract_identifiers("Kiểm tra sản phẩm", {"barcode": "0893456789012"})
    assert ctx_leading.get("user_barcode") == "0893456789012"
    assert ctx_leading["user_barcode"].startswith("0")

    # Ambiguous 8-digit generic number (e.g. order ID) without barcode keyword should NOT be classified as barcode
    ctx_ambiguous = system._extract_identifiers("Kiểm tra đơn hàng 12345678 hôm nay", {})
    assert "user_barcode" not in ctx_ambiguous


def test_compound_system_date_based_lot_not_confused_as_barcode():
    """Verify an 8-digit date-based lot (e.g. 'lô 20261029') is not mistakenly set as user_barcode."""
    system = CompoundAISystem()
    ctx = system._extract_identifiers("Kiểm tra thông tin sản phẩm lô 20261029", {})
    assert ctx.get("user_lot") == "20261029"
    assert "user_barcode" not in ctx


def test_compound_system_barcode_mismatch_blocks_in_policy_gate():
    """Integration Test: Proves that barcode extraction actually drives PolicyGate blocking."""
    system = CompoundAISystem()
    gate = PolicyGateEngine()

    # User queries with barcode 8934567890123
    context = system._extract_identifiers("Kiểm tra sản phẩm mã vạch 8934567890123", {})
    assert context.get("user_barcode") == "8934567890123"

    # Evidence record has differing barcode 8939999999999
    evidence = EvidenceRecord(
        evidence_id="EVID-BARCODE-MISMATCH-01",
        source_id="catalog",
        publisher="Manufacturer",
        entity_type="product",
        lot_or_barcode="8939999999999",  # Differs from user query
        raw_artifact_hash="e" * 64,
        review_status=ReviewStatus.REVIEWED,
    )

    candidate = GroundedAnswer(
        schema_version="1.0",
        answer_id="ans-barcode-mismatch",
        summary="Sản phẩm chính hãng xác nhận trùng khớp.",
        match_status=MatchStatus.EXACT_MATCH,
        confidence_score=0.9,
        citations=[
            GroundedCitation(
                evidence_id="EVID-BARCODE-MISMATCH-01",
                source_id="catalog",
                publisher="Manufacturer",
                excerpt="Mã vạch sản phẩm 8939999999999.",
            )
        ],
        claims=[
            SynthesizedClaim(
                claim_id="c1",
                claim_type=ClaimType.FACT,
                text="Sản phẩm chính hãng xác nhận trùng khớp.",
                evidence_ids=["EVID-BARCODE-MISMATCH-01"],
            )
        ],
    )

    verdict = gate.evaluate(
        candidate_answer=candidate,
        evidence_registry=[evidence],
        user_query_context=context,
    )

    assert verdict.decision == VerifierDecision.BLOCK
    assert verdict.checks.identifier_integrity is False
    assert any(i.issue_code == IssueCode.BARCODE_MISMATCH for i in verdict.issues)


# ==============================================================================
# 3. HTTP FETCHER TYPING AND SET IMPORT (DEF-03)
# ==============================================================================

def test_http_fetcher_typing_imports():
    """Verify packages.security.http_fetcher has Set imported and instantiated properly."""
    from packages.security.http_fetcher import Set as ImportedSet
    assert ImportedSet is not None
    fetcher = SafeHTTPFetcher()
    assert fetcher.DEFAULT_MAX_BYTES == 5 * 1024 * 1024


def test_http_fetcher_runtime_type_hints_evaluation():
    """Verify runtime introspection of SafeHTTPFetcher type hints succeeds without NameError."""
    type_hints = typing.get_type_hints(SafeHTTPFetcher)
    assert isinstance(type_hints, dict)


# ==============================================================================
# 4. OCR HARNESS VALIDATE IMAGE FILE (DEF-05)
# ==============================================================================

def test_ocr_harness_validate_image_file_clean_error(tmp_path):
    """Verify PhysicalOCREvaluationHarness.validate_image_file cleanly reports validation errors."""
    non_existent = tmp_path / "does_not_exist.jpg"
    is_valid, fmt, err = PhysicalOCREvaluationHarness.validate_image_file(non_existent)
    assert is_valid is False
    assert fmt is None
    assert "does not exist" in str(err)


def test_ocr_harness_validate_image_file_corrupt_payload(tmp_path):
    """Negative Test: Verify corrupt non-image file is safely rejected with clean error."""
    corrupt_file = tmp_path / "fake_image.png"
    corrupt_file.write_text("This is pure plain text and not a PNG image.")
    is_valid, fmt, err = PhysicalOCREvaluationHarness.validate_image_file(corrupt_file)
    assert is_valid is False
    assert fmt is None
    assert err is not None
    assert "signature" in str(err).lower() or "magic" in str(err).lower() or "validation" in str(err).lower()


# ==============================================================================
# 5. POLICY GATE DIRECT WATER POTABILITY AUDIT (DEF-06)
# ==============================================================================

def test_policy_gate_direct_water_potability_evaluation():
    """Verify PolicyGateEngine evaluates potability claims without creating dummy records."""
    gate = PolicyGateEngine()

    ev_direct = EvidenceRecord(
        evidence_id="EVID-WATER-CERT-01",
        source_id="lab_test",
        publisher="Viện Pasteur",
        entity_type="certified_water_test",  # Direct certified tap test
        lot_or_barcode="TAP-WATER-ZONE-1",
        raw_artifact_hash="b" * 64,
        review_status=ReviewStatus.REVIEWED,
    )

    candidate = GroundedAnswer(
        schema_version="1.0",
        answer_id="ans-water-01",
        summary="Safe tap water certified potable by official laboratory.",
        match_status=MatchStatus.EXACT_MATCH,
        confidence_score=0.95,
        citations=[
            GroundedCitation(
                evidence_id="EVID-WATER-CERT-01",
                source_id="lab_test",
                publisher="Viện Pasteur",
                excerpt="Certified potable water sample testing passed.",
            )
        ],
        claims=[
            SynthesizedClaim(
                claim_id="cl1",
                claim_type=ClaimType.FACT,
                text="Safe tap water certified potable.",
                evidence_ids=["EVID-WATER-CERT-01"],
            )
        ],
    )

    verdict = gate.evaluate(candidate_answer=candidate, evidence_registry=[ev_direct])
    assert verdict.checks.claim_support is True
    assert verdict.checks.scope_integrity is True
    assert not any(i.issue_code.value == "policy_violation" for i in verdict.issues)


def test_policy_gate_indirect_telemetry_potability_claim_blocked():
    """Negative Test: Verify that asserting potable water from indirect river sensor is blocked."""
    gate = PolicyGateEngine()

    ev_river = EvidenceRecord(
        evidence_id="EVID-RIVER-01",
        source_id="river_telemetry",
        publisher="Sở TNMT",
        entity_type="river_sensor_telemetry",  # Indirect telemetry, NOT certified tap test
        lot_or_barcode="STATION-RED-RIVER-4",
        raw_artifact_hash="f" * 64,
        review_status=ReviewStatus.REVIEWED,
    )

    candidate = GroundedAnswer(
        schema_version="1.0",
        answer_id="ans-water-unsafe",
        summary="Safe tap water certified potable based on river sensor turbidity readings.",
        match_status=MatchStatus.EXACT_MATCH,
        confidence_score=0.90,
        citations=[
            GroundedCitation(
                evidence_id="EVID-RIVER-01",
                source_id="river_telemetry",
                publisher="Sở TNMT",
                excerpt="Turbidity index at normal baseline.",
            )
        ],
        claims=[
            SynthesizedClaim(
                claim_id="c_unsafe",
                claim_type=ClaimType.FACT,
                text="Tap water certified potable.",
                evidence_ids=["EVID-RIVER-01"],
            )
        ],
    )

    verdict = gate.evaluate(candidate_answer=candidate, evidence_registry=[ev_river])
    assert verdict.decision == VerifierDecision.BLOCK
    assert verdict.checks.claim_support is False
    assert any(i.issue_code == IssueCode.OVERSTATED_CERTAINTY for i in verdict.issues)
    assert any(i.issue_code == IssueCode.POLICY_VIOLATION for i in verdict.issues)


# ==============================================================================
# 6. EXECUTOR EVIDENCE PERSISTENCE AUDIT LOGGING (DEF-07)
# ==============================================================================

def test_executor_logs_audit_event_on_persistence_failure():
    """Verify that if repository.save fails, TaskExecutionEngine logs an audit event and records in metadata."""
    mock_audit = PrivacyAuditLogger()
    mock_repo = MagicMock()
    mock_repo.save.side_effect = RuntimeError("Storage disk quota exceeded")

    engine = TaskExecutionEngine(
        tool_registry=ToolRegistry(),
        audit_logger=mock_audit,
        evidence_repository=mock_repo,
    )

    plan = TaskPlan(
        plan_id="plan-persist-fail",
        goal="Test evidence persistence failure handling",
        status=PlanStatus.READY,
        steps=[],
    )

    step = TaskStep(
        step_id="step_test",
        description="Test step",
        step_type=StepType.RETRIEVAL,
        tool_name="mock_tool",
    )

    ev = EvidenceRecord(
        evidence_id="EVID-FAIL-SAVE-01",
        source_id="src",
        publisher="pub",
        entity_type="product",
        raw_artifact_hash="c" * 64,
    )

    with patch.object(engine, "_dispatch_step", return_value=(True, {"res": "ok"}, [ev], None, False)):
        success = engine._execute_single_step(step=step, plan=plan, ephemeral_context={}, collected_evidence={})
        assert success is True

    # Audit logger MUST contain EVIDENCE_PERSISTENCE_FAILED event
    failed_events = [
        e for e in mock_audit.log_sink
        if e.metadata.get("event_type") == "EVIDENCE_PERSISTENCE_FAILED"
    ]
    assert len(failed_events) >= 1
    assert failed_events[0].metadata.get("evidence_id") == "EVID-FAIL-SAVE-01"

    # Plan metadata MUST record the persistence error
    persistence_errors = plan.metadata.get("persistence_errors", [])
    assert len(persistence_errors) == 1
    assert persistence_errors[0]["evidence_id"] == "EVID-FAIL-SAVE-01"
    assert "Storage disk quota exceeded" in persistence_errors[0]["error"]


def test_executor_persistence_failure_observable_even_if_audit_fails():
    """Verify persistence errors remain observable in plan metadata even if the audit logger crashes."""
    mock_audit = MagicMock()
    def _selective_audit_log(event_type, *args, **kwargs):
        if event_type == "EVIDENCE_PERSISTENCE_FAILED":
            raise RuntimeError("Audit ledger disk failure")
        return MagicMock()
    mock_audit.log_event.side_effect = _selective_audit_log
    mock_repo = MagicMock()
    mock_repo.save.side_effect = RuntimeError("Storage disconnect")

    engine = TaskExecutionEngine(
        tool_registry=ToolRegistry(),
        audit_logger=mock_audit,
        evidence_repository=mock_repo,
    )

    plan = TaskPlan(
        plan_id="plan-persist-audit-fail",
        goal="Test double failure resilience",
        status=PlanStatus.READY,
        steps=[],
    )

    step = TaskStep(
        step_id="step_test_2",
        description="Test step 2",
        step_type=StepType.RETRIEVAL,
        tool_name="mock_tool",
    )

    ev = EvidenceRecord(
        evidence_id="EVID-FAIL-SAVE-02",
        source_id="src2",
        publisher="pub2",
        entity_type="product",
        raw_artifact_hash="f" * 64,
    )

    with patch.object(engine, "_dispatch_step", return_value=(True, {"res": "ok"}, [ev], None, False)):
        success = engine._execute_single_step(step=step, plan=plan, ephemeral_context={}, collected_evidence={})
        assert success is True

    # Both persistence error and audit error must be captured in plan metadata
    assert len(plan.metadata.get("persistence_errors", [])) == 1
    assert plan.metadata["persistence_errors"][0]["evidence_id"] == "EVID-FAIL-SAVE-02"
    assert len(plan.metadata.get("audit_errors", [])) >= 1


# ==============================================================================
# 7. RELEASE GATE TIMEOUT PROTECTION (DEF-04)
# ==============================================================================

def test_release_gate_pytest_timeout_handled_as_fail():
    """Verify run_stage_pytest_suite handles subprocess timeout cleanly as FAIL."""
    with patch("subprocess.run", side_effect=subprocess.TimeoutExpired(cmd="pytest", timeout=180)):
        res = run_stage_pytest_suite()
        assert res.stage_id == 7
        assert res.status == "FAIL"
        assert "timed out" in res.details.lower() or "exception" in res.details.lower()
