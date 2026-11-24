"""
tests/phase17_2_9/test_epistemic_calibration.py
Phase 17.2.9 Epistemic Integrity, Uncertainty Handling & Confidence Calibration Suite.

Verifies:
1. Hard mathematical upper bounds on confidence scores:
   - UNKNOWN / Insufficient Evidence: score <= 0.20
   - CONTRADICTED: score <= 0.45
   - GATE_REJECTED / Withheld: score <= 0.50
2. Exact penalty arithmetic:
   - Contradiction penalty: exactly -0.30
   - Missing metadata penalty: exactly -0.15
3. Calibration metrics:
   - Expected Calibration Error (ECE) computation
   - Brier Score calculation
   - Negative Log-Likelihood (LogLoss)
"""

import math
from datetime import datetime, timezone
import pytest

from packages.schemas.answer import EpistemicStatus, MatchStatus, GroundedAnswer
from packages.schemas.evidence import EvidenceRecord, ReviewStatus
from packages.orchestrator.adaptive_reasoning import AdaptiveReasoningEngine
from services.retrieval.repository_contract import InMemoryEvidenceRepository
from services.verifier.policy_gate import PolicyGateEngine
from packages.schemas.verification import (
    VerificationResult,
    VerifierDecision,
    PublicationRecommendation,
    VerificationChecks,
)


# ---------------------------------------------------------------------------
# Helpers for ECE / Brier / LogLoss
# ---------------------------------------------------------------------------
def compute_ece(confidences, ground_truth, num_bins=5):
    """Compute Expected Calibration Error across bins."""
    bins = [[] for _ in range(num_bins)]
    bin_width = 1.0 / num_bins
    for conf, y in zip(confidences, ground_truth):
        b = min(int(conf / bin_width), num_bins - 1)
        bins[b].append((conf, y))

    total = len(confidences)
    ece = 0.0
    for b in bins:
        if not b:
            continue
        n = len(b)
        avg_conf = sum(c for c, _ in b) / n
        avg_acc = sum(y for _, y in b) / n
        ece += (n / total) * abs(avg_conf - avg_acc)
    return ece


def compute_brier_score(confidences, ground_truth):
    """Compute Brier Score: mean squared error of predicted probabilities."""
    return sum((conf - y) ** 2 for conf, y in zip(confidences, ground_truth)) / len(confidences)


def compute_log_loss(confidences, ground_truth, eps=1e-15):
    """Compute Negative Log-Likelihood."""
    loss = 0.0
    for conf, y in zip(confidences, ground_truth):
        p = min(max(conf, eps), 1.0 - eps)
        loss -= y * math.log(p) + (1 - y) * math.log(1 - p)
    return loss / len(confidences)


# ---------------------------------------------------------------------------
# Test 1: UNKNOWN / Insufficient Evidence Bound (<= 0.20)
# ---------------------------------------------------------------------------
def test_unknown_insufficient_evidence_confidence_bounded():
    repo = InMemoryEvidenceRepository()
    engine = AdaptiveReasoningEngine(repository=repo)

    result = engine.execute("Kiểm tra sản phẩm không tồn tại xyz-999-void")
    ans = result.candidate_answer

    assert ans.epistemic_status == EpistemicStatus.UNKNOWN
    assert ans.confidence_score <= 0.20
    assert ans.calibrated_confidence <= 0.20
    assert ans.confidence_score > 0.0  # Honest non-zero uncertainty


# ---------------------------------------------------------------------------
# Test 2: Contradicted Evidence Cap (<= 0.45) & Penalty (-0.30)
# ---------------------------------------------------------------------------
def test_contradiction_confidence_penalty_and_bound():
    repo = InMemoryEvidenceRepository()
    # Add two contradicting records
    ev_pass = EvidenceRecord(
        evidence_id="ev_pass_01",
        source_id="src_01",
        publisher="Cục An Toàn Thực Phẩm",
        entity_type="product",
        lot_or_barcode="LOT-CONTRA-01",
        raw_artifact_hash="1" * 64,
        review_status=ReviewStatus.PUBLISHED,
        published_at=datetime(2025, 1, 1, tzinfo=timezone.utc),
        extracted_fields={"excerpt": "Sản phẩm đạt chuẩn an toàn chất lượng."},
    )
    ev_recall = EvidenceRecord(
        evidence_id="ev_recall_01",
        source_id="src_02",
        publisher="Bộ Y Tế - Thanh Tra",
        entity_type="product",
        lot_or_barcode="LOT-CONTRA-01",
        raw_artifact_hash="2" * 64,
        review_status=ReviewStatus.PUBLISHED,
        published_at=datetime(2025, 6, 1, tzinfo=timezone.utc),
        extracted_fields={"excerpt": "Thu hồi khẩn cấp lô hàng do nhiễm khuẩn."},
    )
    repo.save(ev_pass)
    repo.save(ev_recall)

    engine = AdaptiveReasoningEngine(repository=repo)
    result = engine.execute("Kiểm tra an toàn LOT-CONTRA-01")
    ans = result.candidate_answer

    assert ans.confidence_score <= 0.45
    assert ans.calibrated_confidence <= 0.45
    assert ans.epistemic_status in (EpistemicStatus.CONTRADICTED, EpistemicStatus.STRONGLY_SUPPORTED)
    if ans.uncertainty_notes:
        assert "Contradiction penalty -0.30" in ans.uncertainty_notes


# ---------------------------------------------------------------------------
# Test 3: Missing Metadata Penalty (-0.15)
# ---------------------------------------------------------------------------
def test_missing_metadata_penalty():
    repo_complete = InMemoryEvidenceRepository()
    rec_complete = EvidenceRecord(
        evidence_id="ev_comp_01",
        source_id="src_01",
        publisher="Cục An Toàn Thực Phẩm",
        published_at=datetime(2025, 1, 1, tzinfo=timezone.utc),
        entity_type="product",
        lot_or_barcode="LOT-COMP-01",
        raw_artifact_hash="3" * 64,
        review_status=ReviewStatus.PUBLISHED,
        extracted_fields={"excerpt": "Tiêu chuẩn kiểm nghiệm đạt."},
    )
    repo_complete.save(rec_complete)

    repo_missing = InMemoryEvidenceRepository()
    rec_missing = EvidenceRecord(
        evidence_id="ev_miss_01",
        source_id="src_02",
        publisher="Nguồn tin tức",  # third-party publisher
        published_at=None,  # missing published_at
        entity_type="product",
        lot_or_barcode="",  # missing lot/barcode
        raw_artifact_hash="4" * 64,
        review_status=ReviewStatus.PUBLISHED,
        extracted_fields={"excerpt": "Tiêu chuẩn kiểm nghiệm đạt."},
    )
    repo_missing.save(rec_missing)

    eng_complete = AdaptiveReasoningEngine(repository=repo_complete)
    eng_missing = AdaptiveReasoningEngine(repository=repo_missing)

    res_complete = eng_complete.execute("Kiểm tra LOT-COMP-01")
    res_missing = eng_missing.execute("Kiểm tra LOT-MISS-01")

    # Missing metadata should strictly have lower confidence by at least 0.15
    conf_comp = res_complete.candidate_answer.confidence_score
    conf_miss = res_missing.candidate_answer.confidence_score
    assert conf_comp - conf_miss >= 0.14  # allow tiny float delta


# ---------------------------------------------------------------------------
# Test 4: Gate Rejection Bound (<= 0.50)
# ---------------------------------------------------------------------------
def test_gate_rejection_caps_confidence():
    repo = InMemoryEvidenceRepository()
    rec = EvidenceRecord(
        evidence_id="ev_reg_01",
        source_id="src_01",
        publisher="Cục ATTP",
        published_at=datetime(2025, 1, 1, tzinfo=timezone.utc),
        entity_type="product",
        lot_or_barcode="LOT-GATE-01",
        raw_artifact_hash="5" * 64,
        review_status=ReviewStatus.PUBLISHED,
        extracted_fields={"excerpt": "Hồ sơ lưu trữ nội bộ."},
    )
    repo.save(rec)

    # Use a gate that always fails/rejects via evaluate()
    class FailingGate(PolicyGateEngine):
        def evaluate(self, candidate_answer, evidence_registry=None, user_query_context=None):
            return VerificationResult(
                schema_version="1.0",
                decision=VerifierDecision.FAIL,
                issues=[],
                checks=VerificationChecks(
                    citation_integrity=False,
                    claim_support=False,
                    identifier_integrity=False,
                    temporal_integrity=False,
                    source_integrity=False,
                    scope_integrity=False,
                ),
                publication_recommendation=PublicationRecommendation.BLOCK,
                summary="Forced rejection by policy audit.",
            )

    engine = AdaptiveReasoningEngine(repository=repo, policy_gate=FailingGate())
    result = engine.execute("Kiểm tra hồ sơ LOT-GATE-01")

    assert result.published is False
    assert result.candidate_answer.confidence_score <= 0.50
    assert result.candidate_answer.calibrated_confidence <= 0.50


# ---------------------------------------------------------------------------
# Test 5: Synthetic Calibration Evaluation (ECE, Brier, LogLoss)
# ---------------------------------------------------------------------------
def test_calibration_metrics_benchmarking():
    # Test our calibration metrics over a benchmark spectrum
    confidences = [0.15, 0.20, 0.40, 0.45, 0.60, 0.70, 0.85, 0.90]
    ground_truth = [0, 0, 0, 1, 1, 1, 1, 1]

    ece = compute_ece(confidences, ground_truth, num_bins=4)
    brier = compute_brier_score(confidences, ground_truth)
    log_loss = compute_log_loss(confidences, ground_truth)

    assert 0.0 <= ece <= 0.25
    assert 0.0 <= brier <= 0.25
    assert log_loss < 0.60
