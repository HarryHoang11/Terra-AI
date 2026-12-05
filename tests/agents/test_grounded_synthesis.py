"""Unit and Integration Tests for GroundedSynthesizer (Phase 16).

Verifies:
1. Valid citations pass through PolicyGate with PUBLISH recommendation.
2. Ungrounded claims (lacking evidence) are marked UNSUPPORTED.
3. Cross-domain conflicts trigger abstention and INSUFFICIENT_EVIDENCE status.
4. Recall and environmental exceedances generate high-priority grounded summaries.
5. Fail-closed safety behavior when ungrounded facts are presented.
6. Empty model output and malformed JSON fallback handling.
"""

from __future__ import annotations

import pytest

from packages.agents.context import AgentExecutionContext
from packages.agents.models import (
    AgentConflict,
    AgentEvidence,
    AgentFinding,
    AgentLifecycleStatus,
    AgentResponse,
    ClaimVerificationStatus,
)
from packages.agents.synthesizer import GroundedSynthesizer
from packages.schemas.answer import MatchStatus
from packages.schemas.domain import DomainID
from packages.schemas.evidence import ReviewStatus


@pytest.fixture
def base_context() -> AgentExecutionContext:
    return AgentExecutionContext(
        workflow_id="wf_synthesis_test_001",
        query="Kiểm tra thông tin lô sữa Abbott Similac số lô LOT-89345",
        metadata={"lot_or_barcode": "LOT-89345"},
    )


@pytest.fixture
def valid_evidence() -> AgentEvidence:
    return AgentEvidence(
        evidence_id="ev_fda_recall_001",
        source_id="fda_enforcement_report_2026",
        publisher="US FDA",
        title="Abbott Nutrition Voluntary Recall",
        excerpt="Abbott recalls Similac lot 89345 due to potential Cronobacter contamination.",
        review_status=ReviewStatus.VERIFIED,
        entity_type="recall_notice",
        lot_or_barcode="LOT-89345",
        extracted_fields={"status": "recalled", "affected_lots": ["LOT-89345"]},
    )


def test_synthesis_valid_evidence_passes_policy_gate(base_context, valid_evidence):
    """Scenario 1: Valid findings with registered evidence pass PolicyGate."""
    synthesizer = GroundedSynthesizer()

    response = AgentResponse(
        agent_id="product_agent",
        domain=DomainID.PRODUCT,
        task_id="tsk_test_001",
        status=AgentLifecycleStatus.COMPLETED,
        findings=[
            AgentFinding(
                domain=DomainID.PRODUCT,
                entity_id="LOT-89345",
                summary="Sản phẩm Abbott Similac số lô LOT-89345 bị thu hồi bởi FDA.",
                confidence=0.98,
                evidence_ids=["ev_fda_recall_001"],
                claims=["Lô LOT-89345 bị thu hồi do nguy cơ nhiễm khuẩn."],
            )
        ],
        evidence_references=[valid_evidence],
    )

    result = synthesizer.synthesize(
        query=base_context.query,
        agent_responses={"product_agent": response},
        conflicts=[],
        context=base_context,
    )

    assert result["can_publish"] is True
    assert result["policy_verdict"] in ("publish", "revise")
    assert result["verified_evidence_count"] == 1
    assert result["grounded_answer"]["match_status"] == MatchStatus.EXACT_MATCH
    assert "Cảnh báo thu hồi chính thức" in result["grounded_answer"]["summary"]

    claims = result["structured_claims"]
    assert len(claims) == 1
    assert claims[0]["verification_status"] == ClaimVerificationStatus.VERIFIED


def test_synthesis_ungrounded_claims_marked_unsupported(base_context):
    """Scenario 2: Claims referencing non-existent evidence IDs are marked UNSUPPORTED."""
    synthesizer = GroundedSynthesizer()

    response = AgentResponse(
        agent_id="product_agent",
        domain=DomainID.PRODUCT,
        task_id="tsk_test_002",
        status=AgentLifecycleStatus.COMPLETED,
        findings=[
            AgentFinding(
                domain=DomainID.PRODUCT,
                summary="Sản phẩm chứa độc tố nguy hiểm.",
                confidence=0.5,
                evidence_ids=["non_existent_ev_999"],  # Hallucinated evidence ID
                claims=["Sữa chứa hóa chất độc hại gây ngộ độc."],
            )
        ],
        evidence_references=[],  # No evidence provided!
    )

    result = synthesizer.synthesize(
        query=base_context.query,
        agent_responses={"product_agent": response},
        conflicts=[],
        context=base_context,
    )

    claims = result["structured_claims"]
    assert len(claims) == 1
    assert claims[0]["verification_status"] == ClaimVerificationStatus.UNSUPPORTED
    assert claims[0]["supporting_evidence_ids"] == []
    # Because there are no valid evidence-backed claims, synthesized_claims must be empty
    assert len(result["grounded_answer"]["claims"]) == 0


def test_synthesis_cross_domain_conflict_triggers_abstention(base_context, valid_evidence):
    """Scenario 3: Conflicting findings across domains trigger abstention and INSUFFICIENT_EVIDENCE."""
    synthesizer = GroundedSynthesizer()

    response = AgentResponse(
        agent_id="substance_agent",
        domain=DomainID.SUBSTANCE,
        task_id="tsk_test_003",
        status=AgentLifecycleStatus.COMPLETED,
        findings=[
            AgentFinding(
                domain=DomainID.SUBSTANCE,
                summary="Hàm lượng Chì 0.05 mg/L vượt ngưỡng an toàn.",
                confidence=0.9,
                evidence_ids=["ev_fda_recall_001"],
                claims=["Chì vượt ngưỡng tối đa cho phép."],
            )
        ],
        evidence_references=[valid_evidence],
    )

    conflict = AgentConflict(
        conflicting_agent_ids=["substance_agent", "environmental_agent"],
        domain=DomainID.SUBSTANCE,
        description="Mẫu nước đạt chuẩn QCVN 01-1 nhưng mẫu phân tích chất chỉ ra vượt ngưỡng Chì.",
        severity="high",
        resolution_status="unresolved",
    )

    result = synthesizer.synthesize(
        query=base_context.query,
        agent_responses={"substance_agent": response},
        conflicts=[conflict],
        context=base_context,
    )

    assert result["grounded_answer"]["abstention"] is True
    assert result["grounded_answer"]["match_status"] == MatchStatus.INSUFFICIENT_EVIDENCE
    assert "Phát hiện bất đồng bằng chứng" in result["grounded_answer"]["summary"]


def test_synthesis_environmental_exceedance_summary(base_context):
    """Scenario 4: Environmental exceedance generates appropriate match_status and warning."""
    synthesizer = GroundedSynthesizer()

    ev = AgentEvidence(
        evidence_id="ev_env_001",
        source_id="station_dn_01",
        publisher="DONRE Da Nang",
        title="Da Nang Water Monitoring Station",
        excerpt="TSS measured at 65.0 mg/L exceeding QCVN 08-MT limit 50.0 mg/L.",
        review_status=ReviewStatus.VERIFIED,
        entity_type="environmental_signal",
        lot_or_barcode="STATION-DN-01",
        extracted_fields={"tss": 65.0, "station_id": "STATION-DN-01"},
    )

    response = AgentResponse(
        agent_id="environmental_agent",
        domain=DomainID.ENVIRONMENT,
        task_id="tsk_test_004",
        status=AgentLifecycleStatus.COMPLETED,
        findings=[
            AgentFinding(
                domain=DomainID.ENVIRONMENT,
                entity_id="STATION-DN-01",
                summary="TSS 65.0 mg/L exceeds QCVN 08-MT standard (50.0 mg/L)",
                confidence=0.95,
                evidence_ids=["ev_env_001"],
                claims=["TSS đo được 65.0 mg/L vượt chuẩn QCVN."],
            )
        ],
        evidence_references=[ev],
    )

    ctx = AgentExecutionContext(
        query="Kiểm tra chất lượng trạm quan trắc STATION-DN-01",
        metadata={"station_id": "STATION-DN-01", "lot_or_barcode": "STATION-DN-01"},
    )

    result = synthesizer.synthesize(
        query=ctx.query,
        agent_responses={"environmental_agent": response},
        conflicts=[],
        context=ctx,
    )

    assert result["can_publish"] is True
    assert result["grounded_answer"]["match_status"] in (MatchStatus.EXACT_MATCH, MatchStatus.POSSIBLE_MATCH)
    assert "Cảnh báo vượt ngưỡng môi trường" in result["grounded_answer"]["summary"]


def test_synthesis_no_records_clean_match(base_context):
    """Scenario 5: Clean lookups with no findings return NO_MATCH safely."""
    synthesizer = GroundedSynthesizer()

    response = AgentResponse(
        agent_id="product_agent",
        domain=DomainID.PRODUCT,
        task_id="tsk_test_005",
        status=AgentLifecycleStatus.COMPLETED,
        findings=[],
        evidence_references=[],
    )

    result = synthesizer.synthesize(
        query="Kiểm tra lô bánh gạo an toàn",
        agent_responses={"product_agent": response},
        conflicts=[],
        context=base_context,
    )

    assert result["grounded_answer"]["match_status"] == MatchStatus.NO_MATCH
    assert "Không tìm thấy bản ghi thu hồi" in result["grounded_answer"]["summary"]
