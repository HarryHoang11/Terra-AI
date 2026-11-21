"""Unit and Integration Tests for Phase 17.2.7 Advanced Adaptive Reasoning and Hypotheses."""

import pytest
from datetime import datetime, timezone

from packages.orchestrator.adaptive_reasoning import (
    AdaptivePlanStep,
    AdaptiveReasoningEngine,
    AdaptiveReasoningPlan,
)
from packages.schemas.answer import EpistemicStatus, MatchStatus
from packages.schemas.domain import DomainID
from packages.schemas.evidence import EvidenceRecord, ReviewStatus
from packages.schemas.verification import VerifierDecision
from services.retrieval.repository_contract import InMemoryEvidenceRepository
from services.verifier.policy_gate import PolicyGateEngine


def test_dependency_aware_planning():
    """Verify that multi-domain queries generate dependent reasoning steps."""
    repo = InMemoryEvidenceRepository()
    engine = AdaptiveReasoningEngine(repository=repo)
    
    plan = engine._formulate_initial_plan(
        query="Kiểm tra lô sữa LOT-VN-001 và nồng độ hóa chất phụ gia",
        norm_result=engine.query_normalizer.normalize("Kiểm tra lô sữa LOT-VN-001 và nồng độ hóa chất phụ gia"),
        target_domains=[DomainID.PRODUCT, DomainID.SUBSTANCE],
    )
    assert len(plan.steps) == 2
    assert plan.steps[0].domain == DomainID.PRODUCT
    assert plan.steps[0].depends_on == []
    assert plan.steps[1].domain == DomainID.SUBSTANCE
    assert plan.steps[1].depends_on == [plan.steps[0].step_id]


def test_hypothesis_comparison_on_contradiction():
    """Verify that contradictory evidence (manufacturer COA vs official recall) forms hypotheses and resolves properly."""
    repo = InMemoryEvidenceRepository()
    
    # 1. Manufacturer COA asserting pass
    rec_pass = EvidenceRecord(
        evidence_id="ev_pass_001",
        source_id="src_factory_01",
        publisher="Công ty CP Sữa Việt Nam",
        entity_type="product",
        lot_or_barcode="LOT-TEST-99",
        raw_artifact_hash="0" * 64,
        review_status=ReviewStatus.PUBLISHED,
        extracted_fields={"title": "Phiếu kiểm nghiệm xuất xưởng COA LOT-TEST-99", "excerpt": "Kết quả thử nghiệm đạt chuẩn an toàn vệ sinh thực phẩm (Pass)."},
    )
    
    # 2. Regulatory notice ordering recall
    rec_recall = EvidenceRecord(
        evidence_id="ev_recall_001",
        source_id="src_moh_01",
        publisher="Cục An toàn thực phẩm",
        entity_type="product",
        lot_or_barcode="LOT-TEST-99",
        raw_artifact_hash="0" * 64,
        review_status=ReviewStatus.PUBLISHED,
        extracted_fields={"title": "Quyết định thu hồi khẩn cấp lô hàng LOT-TEST-99", "excerpt": "Thông báo thu hồi khẩn cấp (Recall) do nhiễm vi khuẩn vượt ngưỡng."},
    )
    
    repo.save(rec_pass)
    repo.save(rec_recall)
    
    engine = AdaptiveReasoningEngine(repository=repo)
    result = engine.execute("Kiểm tra tình trạng thu hồi lô LOT-TEST-99")
    
    assert result.published is True
    answer = result.candidate_answer
    assert answer.match_status == MatchStatus.EXACT_MATCH
    assert answer.epistemic_status == EpistemicStatus.STRONGLY_SUPPORTED
    assert answer.hypothesis_comparison is not None
    assert len(answer.hypothesis_comparison) == 2
    
    h1 = answer.hypothesis_comparison[0]
    h2 = answer.hypothesis_comparison[1]
    assert h1["verdict"] == "superseded"
    assert h2["verdict"] == "ground_truth"
    assert h2["authority_weight"] > h1["authority_weight"]
    assert "xung đột" in answer.summary.lower()


def test_calibrated_confidence_calculation():
    """Verify mathematical bounds of calibrated confidence score."""
    repo = InMemoryEvidenceRepository()
    rec = EvidenceRecord(
        evidence_id="ev_auth_001",
        source_id="src_moh_01",
        publisher="Cục An toàn thực phẩm",
        entity_type="product",
        lot_or_barcode="LOT-CAL-01",
        raw_artifact_hash="0" * 64,
        review_status=ReviewStatus.PUBLISHED,
        extracted_fields={"title": "Thông báo an toàn chính thức", "excerpt": "Lô hàng LOT-CAL-01 đã được thu hồi."},
    )
    repo.save(rec)
    
    engine = AdaptiveReasoningEngine(repository=repo)
    result = engine.execute("Kiểm tra lô LOT-CAL-01")
    answer = result.candidate_answer
    
    assert answer.calibrated_confidence is not None
    assert 0.1 <= answer.calibrated_confidence <= 1.0
    assert answer.calibrated_confidence == answer.confidence_score
    assert answer.epistemic_status == EpistemicStatus.DIRECTLY_VERIFIED


def test_policy_gate_supremacy_invariant():
    """Verify that Policy Gate rejection halts publication regardless of synthesis or critic consensus."""
    repo = InMemoryEvidenceRepository()
    
    # Unapproved raw evidence record
    raw_rec = EvidenceRecord(
        evidence_id="ev_raw_001",
        source_id="src_unverified_01",
        publisher="Blog Unverified",
        entity_type="product",
        lot_or_barcode="LOT-RAW-01",
        raw_artifact_hash="0" * 64,
        review_status=ReviewStatus.RAW,  # Rejected by policy gate
        extracted_fields={"title": "Tin đồn thu hồi", "excerpt": "Thu hồi lô LOT-RAW-01."},
    )
    repo.save(raw_rec)
    
    engine = AdaptiveReasoningEngine(repository=repo)
    result = engine.execute("Kiểm tra lô LOT-RAW-01")
    
    assert result.published is False
    assert result.verification_result.decision == VerifierDecision.BLOCK
    assert "[POLICY_GATE_REJECTED]" in result.final_output_text
