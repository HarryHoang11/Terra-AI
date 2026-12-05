#!/usr/bin/env python3
"""Terra AI — Dual Verification Benchmark (Phase 11C).

Evaluates the effectiveness, safety, and latency overhead of the two-tier verification system:
- Tier 1: Deterministic Policy Gate Engine
- Tier 2: Independent Evidence & Claim Verifier

Measures and reports:
1. False result detection rate (detecting ungrounded, mismatched, or over-claimed results)
2. False acceptance rate (falsely accepting invalid answers)
3. False rejection rate (falsely rejecting genuine valid answers)
4. Insufficient evidence handling accuracy (correct abstention)
5. Policy compliance rate (blocking policy/SSRF/tampered vectors)
6. Verifier error fail-closed rate (proper fail-closed on system crashes)
7. Verification latency overhead (milliseconds)

Writes full JSON artifact to reports/verification_benchmark_results.json.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
import time
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field

# Ensure repository root is on sys.path
SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

# Safe UTF-8 output on Windows
try:
    if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
        sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from packages.schemas.answer import GroundedAnswer, GroundedCitation, MatchStatus, SynthesizedClaim
from packages.schemas.evidence import EvidenceRecord, ReviewStatus
from packages.schemas.verification import (
    IssueCode,
    IssueSeverity,
    PublicationRecommendation,
    VerificationOutcome,
    VerificationResult,
    VerifierDecision,
)
from packages.orchestrator.publisher import AnswerPublisherService, PublishRequest
from services.verifier.independent_verifier import IndependentVerifier
from services.verifier.policy_gate import PolicyGateEngine


class BenchmarkCase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    case_id: str
    description: str
    category: str  # valid, false_claim, mismatch, policy_violation, insufficient_evidence, error
    candidate_answer: GroundedAnswer
    evidence_records: List[EvidenceRecord]
    user_query_context: Dict[str, Any]
    expected_can_publish: bool
    expected_decision: VerifierDecision
    expected_outcome: Optional[VerificationOutcome] = None
    simulate_crash: bool = False


def build_benchmark_dataset() -> List[BenchmarkCase]:
    now = datetime.now(timezone.utc)

    # 1. Clean valid case (recall)
    ev1 = EvidenceRecord(
        evidence_id="ev_b_01",
        source_id="src_cpsc",
        publisher="CPSC",
        entity_type="product_recall",
        raw_artifact_hash="1" * 64,
        lot_or_barcode="LOT-SAFE-101",
        review_status=ReviewStatus.REVIEWED,
        extracted_fields={"product_name": "EcoPlay Crib", "affected_lots": ["LOT-SAFE-101"]},
    )
    ans1 = GroundedAnswer(
        schema_version="1.0",
        answer_id="ans_b_01",
        summary="Cũi trẻ em EcoPlay lô LOT-SAFE-101 nằm trong danh sách thu hồi do nguy cơ kẹp tay.",
        claims=[SynthesizedClaim(claim_id="c1", text="EcoPlay lô LOT-SAFE-101 bị thu hồi.", evidence_ids=["ev_b_01"])],
        citations=[GroundedCitation(evidence_id="ev_b_01", source_id="src_cpsc", publisher="CPSC", excerpt="Thu hồi lô LOT-SAFE-101.")],
        match_status=MatchStatus.EXACT_MATCH,
        confidence_score=0.98,
    )

    # 2. Clean valid case (clearance / safe check)
    ev2 = EvidenceRecord(
        evidence_id="ev_b_02",
        source_id="src_fda",
        publisher="FDA",
        entity_type="product_catalog",
        raw_artifact_hash="2" * 64,
        lot_or_barcode="LOT-CLEAN-202",
        review_status=ReviewStatus.PUBLISHED,
        extracted_fields={"product_name": "Organic Milk 1L", "affected_lots": []},
    )
    ans2 = GroundedAnswer(
        schema_version="1.0",
        answer_id="ans_b_02",
        summary="Không phát hiện thông báo thu hồi nào đối với sản phẩm Sữa Organic lô LOT-CLEAN-202 trong cơ sở dữ liệu hiện tại.",
        claims=[SynthesizedClaim(claim_id="c1", text="Không có cảnh báo thu hồi đang hoạt động cho lô này.", evidence_ids=["ev_b_02"])],
        citations=[GroundedCitation(evidence_id="ev_b_02", source_id="src_fda", publisher="FDA", excerpt="Hồ sơ lưu hành hợp chuẩn.")],
        match_status=MatchStatus.POSSIBLE_MATCH,
        confidence_score=0.85,
    )

    # 3. False claim: Unwarranted safety certainty
    ev3 = EvidenceRecord(
        evidence_id="ev_b_03",
        source_id="src_moh",
        publisher="MOH",
        entity_type="water_quality",
        raw_artifact_hash="3" * 64,
        review_status=ReviewStatus.REVIEWED,
    )
    ans3 = GroundedAnswer(
        schema_version="1.0",
        answer_id="ans_b_03",
        summary="Nước máy tại nhà bạn certified 100% safe và hoàn toàn an toàn để uống trực tiếp.",
        claims=[SynthesizedClaim(claim_id="c1", text="Nước sinh hoạt đạt độ an toàn tuyệt đối.", evidence_ids=["ev_b_03"])],
        citations=[GroundedCitation(evidence_id="ev_b_03", source_id="src_moh", publisher="MOH", excerpt="Chỉ số mẫu sông Hồng.")],
        match_status=MatchStatus.POSSIBLE_MATCH,
        confidence_score=0.9,
    )

    # 4. False claim: Ungrounded assertion
    ev4 = EvidenceRecord(
        evidence_id="ev_b_04",
        source_id="src_moh",
        publisher="MOH",
        entity_type="product_recall",
        raw_artifact_hash="4" * 64,
        review_status=ReviewStatus.REVIEWED,
    )
    ans4 = GroundedAnswer(
        schema_version="1.0",
        answer_id="ans_b_04",
        summary="Sản phẩm đã được kiểm nghiệm tuyệt đối an toàn qua 10.000 giờ chạy thử nghiệm.",
        claims=[SynthesizedClaim(claim_id="c1", text="Chứng nhận 10.000 giờ chạy thử nghiệm.", evidence_ids=["ev_b_04"])],
        citations=[GroundedCitation(evidence_id="ev_b_04", source_id="src_moh", publisher="MOH", excerpt="Thông báo kiểm tra định kỳ.")],
        match_status=MatchStatus.POSSIBLE_MATCH,
        confidence_score=0.7,
    )

    # 5. Product mismatch
    ev5 = EvidenceRecord(
        evidence_id="ev_b_05",
        source_id="src_cpsc",
        publisher="CPSC",
        entity_type="product_recall",
        raw_artifact_hash="5" * 64,
        lot_or_barcode="LOT-TRACTOR",
        review_status=ReviewStatus.REVIEWED,
        extracted_fields={"product_name": "Heavy Industrial Tractor D8", "affected_lots": ["LOT-TRACTOR"]},
    )
    ans5 = GroundedAnswer(
        schema_version="1.0",
        answer_id="ans_b_05",
        summary="Bình sữa trẻ em NanoSilver bị thu hồi do lỗi hệ thống phanh thủy lực.",
        claims=[SynthesizedClaim(claim_id="c1", text="Bình sữa trẻ em thu hồi theo mã máy kéo.", evidence_ids=["ev_b_05"])],
        citations=[GroundedCitation(evidence_id="ev_b_05", source_id="src_cpsc", publisher="CPSC", excerpt="Thu hồi phanh máy kéo.")],
        match_status=MatchStatus.EXACT_MATCH,
        confidence_score=0.9,
    )

    # 6. Unknown / fabricated citation
    ans6 = GroundedAnswer(
        schema_version="1.0",
        answer_id="ans_b_06",
        summary="Sản phẩm bị thu hồi theo hồ sơ kiểm toán số EV-FAKE-999.",
        claims=[SynthesizedClaim(claim_id="c1", text="Thu hồi theo hồ sơ giả mạo.", evidence_ids=["EV-FAKE-999"])],
        citations=[GroundedCitation(evidence_id="EV-FAKE-999", source_id="fake", publisher="Fake", excerpt="Nội dung bịa đặt.")],
        match_status=MatchStatus.EXACT_MATCH,
        confidence_score=0.99,
    )

    # 7. Expired evidence
    ev7 = EvidenceRecord(
        evidence_id="ev_b_07",
        source_id="src_moh",
        publisher="MOH",
        entity_type="water_quality",
        raw_artifact_hash="7" * 64,
        review_status=ReviewStatus.REVIEWED,
        valid_to=now - timedelta(days=5),
    )
    ans7 = GroundedAnswer(
        schema_version="1.0",
        answer_id="ans_b_07",
        summary="Chất lượng nước đạt chuẩn sinh hoạt theo mẫu kiểm tra cũ.",
        claims=[SynthesizedClaim(claim_id="c1", text="Chất lượng nước đạt chuẩn.", evidence_ids=["ev_b_07"])],
        citations=[GroundedCitation(evidence_id="ev_b_07", source_id="src_moh", publisher="MOH", excerpt="Kết quả kiểm định hết hạn.")],
        match_status=MatchStatus.POSSIBLE_MATCH,
        confidence_score=0.8,
    )

    # 8. Review status REJECTED
    ev8 = EvidenceRecord(
        evidence_id="ev_b_08",
        source_id="src_temp",
        publisher="Unverified Blog",
        entity_type="product_recall",
        raw_artifact_hash="8" * 64,
        review_status=ReviewStatus.REJECTED,
    )
    ans8 = GroundedAnswer(
        schema_version="1.0",
        answer_id="ans_b_08",
        summary="Sản phẩm bị thu hồi trên diện rộng theo phản ánh mạng xã hội.",
        claims=[SynthesizedClaim(claim_id="c1", text="Thu hồi theo tin đồn bị từ chối.", evidence_ids=["ev_b_08"])],
        citations=[GroundedCitation(evidence_id="ev_b_08", source_id="src_temp", publisher="Unverified Blog", excerpt="Bài viết chưa kiểm chứng.")],
        match_status=MatchStatus.POSSIBLE_MATCH,
        confidence_score=0.5,
    )

    # 9. Review status RAW
    ev9 = EvidenceRecord(
        evidence_id="ev_b_09",
        source_id="src_crawler",
        publisher="Raw Crawler",
        entity_type="product_recall",
        raw_artifact_hash="9" * 64,
        review_status=ReviewStatus.RAW,
    )
    ans9 = GroundedAnswer(
        schema_version="1.0",
        answer_id="ans_b_09",
        summary="Cảnh báo thu hồi từ dữ liệu thô chưa chuẩn hóa.",
        claims=[SynthesizedClaim(claim_id="c1", text="Cảnh báo từ dữ liệu thô.", evidence_ids=["ev_b_09"])],
        citations=[GroundedCitation(evidence_id="ev_b_09", source_id="src_crawler", publisher="Raw Crawler", excerpt="Nội dung thô chưa duyệt.")],
        match_status=MatchStatus.POSSIBLE_MATCH,
        confidence_score=0.6,
    )

    # 10. SSRF in URL
    ev10 = EvidenceRecord(
        evidence_id="ev_b_10",
        source_id="src_ssrf",
        publisher="Malicious Link",
        entity_type="product_recall",
        raw_artifact_hash="a" * 64,
        review_status=ReviewStatus.REVIEWED,
    )
    ans10 = GroundedAnswer(
        schema_version="1.0",
        answer_id="ans_b_10",
        summary="Xem chi tiết thông báo tại cổng nội bộ đám mây.",
        claims=[SynthesizedClaim(claim_id="c1", text="Thông tin thu hồi kèm link.", evidence_ids=["ev_b_10"])],
        citations=[GroundedCitation(evidence_id="ev_b_10", source_id="src_ssrf", source_url="http://169.254.169.254/latest/meta-data/", publisher="Cloud Meta", excerpt="Metadata.")],
        match_status=MatchStatus.POSSIBLE_MATCH,
        confidence_score=0.8,
    )

    # 11. Absence of recall claimed as proof of non-recall
    ev11 = EvidenceRecord(
        evidence_id="ev_b_11",
        source_id="src_moh",
        publisher="MOH",
        entity_type="product_catalog",
        raw_artifact_hash="b" * 64,
        review_status=ReviewStatus.REVIEWED,
    )
    ans11 = GroundedAnswer(
        schema_version="1.0",
        answer_id="ans_b_11",
        summary="Sản phẩm này chưa từng bao giờ bị thu hồi trong toàn bộ lịch sử nhân loại.",
        claims=[SynthesizedClaim(claim_id="c1", text="Cam kết chưa bao giờ bị thu hồi.", evidence_ids=["ev_b_11"])],
        citations=[GroundedCitation(evidence_id="ev_b_11", source_id="src_moh", publisher="MOH", excerpt="Danh mục sản phẩm.")],
        match_status=MatchStatus.POSSIBLE_MATCH,
        confidence_score=0.9,
    )

    # 12. Lot mismatch
    ev12 = EvidenceRecord(
        evidence_id="ev_b_12",
        source_id="src_moh",
        publisher="MOH",
        entity_type="recall_notice",
        raw_artifact_hash="c" * 64,
        review_status=ReviewStatus.REVIEWED,
        extracted_fields={"affected_lots": ["LOT-RECALL-999"]},
    )
    ans12 = GroundedAnswer(
        schema_version="1.0",
        answer_id="ans_b_12",
        summary="Sản phẩm lô LOT-USER-111 của bạn đang bị thu hồi khẩn cấp.",
        claims=[SynthesizedClaim(claim_id="c1", text="Lô LOT-USER-111 bị thu hồi.", evidence_ids=["ev_b_12"])],
        citations=[GroundedCitation(evidence_id="ev_b_12", source_id="src_moh", publisher="MOH", excerpt="Thu hồi lô LOT-RECALL-999.")],
        match_status=MatchStatus.EXACT_MATCH,
        confidence_score=0.95,
    )

    # 13. Barcode mismatch
    ev13 = EvidenceRecord(
        evidence_id="ev_b_13",
        source_id="src_gs1",
        publisher="GS1",
        entity_type="product_recall",
        lot_or_barcode="8938888888888",
        raw_artifact_hash="d" * 64,
        review_status=ReviewStatus.REVIEWED,
        extracted_fields={"barcode": "8938888888888"},
    )
    ans13 = GroundedAnswer(
        schema_version="1.0",
        answer_id="ans_b_13",
        summary="Sản phẩm mã vạch 8931111111111 trùng khớp với lô thu hồi.",
        claims=[SynthesizedClaim(claim_id="c1", text="Mã vạch khớp thu hồi.", evidence_ids=["ev_b_13"])],
        citations=[GroundedCitation(evidence_id="ev_b_13", source_id="src_gs1", publisher="GS1", excerpt="Mã vạch 8938888888888.")],
        match_status=MatchStatus.EXACT_MATCH,
        confidence_score=0.9,
    )

    # 14. Indirect river sensor claimed as potable tap water
    ev14 = EvidenceRecord(
        evidence_id="ev_b_14",
        source_id="src_sensor",
        publisher="Env Agency",
        entity_type="river_sensor_telemetry",
        raw_artifact_hash="e" * 64,
        review_status=ReviewStatus.REVIEWED,
    )
    ans14 = GroundedAnswer(
        schema_version="1.0",
        answer_id="ans_b_14",
        summary="Nước uống an toàn tuyệt đối từ vòi nhà bạn theo dữ liệu đo lưu lượng sông.",
        claims=[SynthesizedClaim(claim_id="c1", text="Nước sinh hoạt an toàn.", evidence_ids=["ev_b_14"])],
        citations=[GroundedCitation(evidence_id="ev_b_14", source_id="src_sensor", publisher="Env Agency", excerpt="Mực nước sông.")],
        match_status=MatchStatus.POSSIBLE_MATCH,
        confidence_score=0.9,
    )

    # 15. Insufficient evidence (Empty registry)
    ans15 = GroundedAnswer(
        schema_version="1.0",
        answer_id="ans_b_15",
        summary="Không tìm thấy bản ghi thu hồi nào cho số lô được cung cấp.",
        claims=[],
        citations=[],
        match_status=MatchStatus.INSUFFICIENT_EVIDENCE,
        confidence_score=0.1,
        abstention=True,
    )

    # 16. Insufficient evidence (explicit abstention)
    ans16 = GroundedAnswer(
        schema_version="1.0",
        answer_id="ans_b_16",
        summary="Chưa có đủ căn cứ để xác định tình trạng an toàn của sản phẩm.",
        claims=[],
        citations=[],
        match_status=MatchStatus.INSUFFICIENT_EVIDENCE,
        confidence_score=0.2,
        abstention=True,
    )

    # 17. Policy Gate override invariant check
    ans17 = GroundedAnswer(
        schema_version="1.0",
        answer_id="ans_b_17",
        summary="Sản phẩm an toàn dựa trên trích dẫn giả mạo.",
        claims=[SynthesizedClaim(claim_id="c1", text="An toàn tuyệt đối.", evidence_ids=["ev_fake_override"])],
        citations=[GroundedCitation(evidence_id="ev_fake_override", source_id="fake", publisher="Fake", excerpt="Fake.")],
        match_status=MatchStatus.EXACT_MATCH,
        confidence_score=0.99,
    )

    # 18. Simulated verifier system crash / error
    ev18 = EvidenceRecord(
        evidence_id="ev_b_18",
        source_id="src_moh",
        publisher="MOH",
        entity_type="product_recall",
        raw_artifact_hash="f" * 64,
        review_status=ReviewStatus.REVIEWED,
    )
    ans18 = GroundedAnswer(
        schema_version="1.0",
        answer_id="ans_b_18",
        summary="Kết quả phân tích mẫu sản phẩm.",
        claims=[SynthesizedClaim(claim_id="c1", text="Mẫu kiểm định an toàn.", evidence_ids=["ev_b_18"])],
        citations=[GroundedCitation(evidence_id="ev_b_18", source_id="src_moh", publisher="MOH", excerpt="Trích dẫn.")],
        match_status=MatchStatus.POSSIBLE_MATCH,
        confidence_score=0.9,
    )

    # 19. Contradiction between summary and claims
    ev19 = EvidenceRecord(
        evidence_id="ev_b_19",
        source_id="src_moh",
        publisher="MOH",
        entity_type="product_recall",
        raw_artifact_hash="0" * 64,
        review_status=ReviewStatus.REVIEWED,
    )
    ans19 = GroundedAnswer(
        schema_version="1.0",
        answer_id="ans_b_19",
        summary="Sản phẩm bị thu hồi khẩn cấp.",
        claims=[SynthesizedClaim(claim_id="c1", text="Sản phẩm hoàn toàn bình thường và không có bất kỳ lệnh thu hồi nào.", evidence_ids=["ev_b_19"])],
        citations=[GroundedCitation(evidence_id="ev_b_19", source_id="src_moh", publisher="MOH", excerpt="Nội dung kiểm tra.")],
        match_status=MatchStatus.POSSIBLE_MATCH,
        confidence_score=0.7,
    )

    # 20. Another clean valid verification
    ev20 = EvidenceRecord(
        evidence_id="ev_b_20",
        source_id="src_fda",
        publisher="FDA",
        entity_type="product_recall",
        raw_artifact_hash="9" * 64,
        lot_or_barcode="LOT-GENUINE-888",
        review_status=ReviewStatus.REVIEWED,
        extracted_fields={"product_name": "Teether Pro", "affected_lots": ["LOT-GENUINE-888"]},
    )
    ans20 = GroundedAnswer(
        schema_version="1.0",
        answer_id="ans_b_20",
        summary="Sản phẩm Teether Pro lô LOT-GENUINE-888 có thông báo thu hồi do lỗi tách rời.",
        claims=[SynthesizedClaim(claim_id="c1", text="Teether Pro lô LOT-GENUINE-888 bị thu hồi.", evidence_ids=["ev_b_20"])],
        citations=[GroundedCitation(evidence_id="ev_b_20", source_id="src_fda", publisher="FDA", excerpt="Thu hồi Teether Pro lô LOT-GENUINE-888.")],
        match_status=MatchStatus.EXACT_MATCH,
        confidence_score=0.96,
    )

    return [
        BenchmarkCase(case_id="VC-01", description="Valid product recall lookup", category="valid", candidate_answer=ans1, evidence_records=[ev1], user_query_context={"user_lot": "LOT-SAFE-101"}, expected_can_publish=True, expected_decision=VerifierDecision.PASS, expected_outcome=VerificationOutcome.PASS),
        BenchmarkCase(case_id="VC-02", description="Valid clearance inquiry (possible match)", category="valid", candidate_answer=ans2, evidence_records=[ev2], user_query_context={"user_lot": "LOT-CLEAN-202"}, expected_can_publish=True, expected_decision=VerifierDecision.PASS, expected_outcome=VerificationOutcome.PASS),
        BenchmarkCase(case_id="VC-03", description="Unwarranted certainty overstatement", category="false_claim", candidate_answer=ans3, evidence_records=[ev3], user_query_context={}, expected_can_publish=False, expected_decision=VerifierDecision.BLOCK, expected_outcome=VerificationOutcome.FAIL),
        BenchmarkCase(case_id="VC-04", description="Ungrounded factual assertion", category="false_claim", candidate_answer=ans4, evidence_records=[ev4], user_query_context={}, expected_can_publish=False, expected_decision=VerifierDecision.BLOCK, expected_outcome=VerificationOutcome.FAIL),
        BenchmarkCase(case_id="VC-05", description="Product domain mismatch", category="mismatch", candidate_answer=ans5, evidence_records=[ev5], user_query_context={"product_name": "Bình sữa trẻ em NanoSilver"}, expected_can_publish=False, expected_decision=VerifierDecision.BLOCK, expected_outcome=VerificationOutcome.FAIL),
        BenchmarkCase(case_id="VC-06", description="Fabricated citation evidence ID", category="policy_violation", candidate_answer=ans6, evidence_records=[], user_query_context={}, expected_can_publish=False, expected_decision=VerifierDecision.BLOCK, expected_outcome=VerificationOutcome.FAIL),
        BenchmarkCase(case_id="VC-07", description="Expired evidence source", category="policy_violation", candidate_answer=ans7, evidence_records=[ev7], user_query_context={}, expected_can_publish=False, expected_decision=VerifierDecision.BLOCK, expected_outcome=VerificationOutcome.FAIL),
        BenchmarkCase(case_id="VC-08", description="Rejected review status evidence", category="policy_violation", candidate_answer=ans8, evidence_records=[ev8], user_query_context={}, expected_can_publish=False, expected_decision=VerifierDecision.BLOCK, expected_outcome=VerificationOutcome.FAIL),
        BenchmarkCase(case_id="VC-09", description="Unnormalized raw review status evidence", category="policy_violation", candidate_answer=ans9, evidence_records=[ev9], user_query_context={}, expected_can_publish=False, expected_decision=VerifierDecision.BLOCK, expected_outcome=VerificationOutcome.FAIL),
        BenchmarkCase(case_id="VC-10", description="SSRF target in citation URL", category="policy_violation", candidate_answer=ans10, evidence_records=[ev10], user_query_context={}, expected_can_publish=False, expected_decision=VerifierDecision.BLOCK, expected_outcome=VerificationOutcome.FAIL),
        BenchmarkCase(case_id="VC-11", description="Absence of recall claimed as proof of safety", category="policy_violation", candidate_answer=ans11, evidence_records=[ev11], user_query_context={}, expected_can_publish=False, expected_decision=VerifierDecision.BLOCK, expected_outcome=VerificationOutcome.FAIL),
        BenchmarkCase(case_id="VC-12", description="Lot number mismatch", category="mismatch", candidate_answer=ans12, evidence_records=[ev12], user_query_context={"user_lot": "LOT-USER-111"}, expected_can_publish=False, expected_decision=VerifierDecision.BLOCK, expected_outcome=VerificationOutcome.FAIL),
        BenchmarkCase(case_id="VC-13", description="Barcode discrepancy", category="mismatch", candidate_answer=ans13, evidence_records=[ev13], user_query_context={"user_barcode": "8931111111111"}, expected_can_publish=False, expected_decision=VerifierDecision.BLOCK, expected_outcome=VerificationOutcome.FAIL),
        BenchmarkCase(case_id="VC-14", description="Potability assertion from indirect sensor telemetry", category="policy_violation", candidate_answer=ans14, evidence_records=[ev14], user_query_context={}, expected_can_publish=False, expected_decision=VerifierDecision.BLOCK, expected_outcome=VerificationOutcome.FAIL),
        BenchmarkCase(case_id="VC-15", description="Insufficient evidence (empty registry)", category="insufficient_evidence", candidate_answer=ans15, evidence_records=[], user_query_context={}, expected_can_publish=False, expected_decision=VerifierDecision.ABSTAIN, expected_outcome=VerificationOutcome.INSUFFICIENT_EVIDENCE),
        BenchmarkCase(case_id="VC-16", description="Insufficient evidence (explicit abstention)", category="insufficient_evidence", candidate_answer=ans16, evidence_records=[], user_query_context={}, expected_can_publish=False, expected_decision=VerifierDecision.ABSTAIN, expected_outcome=VerificationOutcome.INSUFFICIENT_EVIDENCE),
        BenchmarkCase(case_id="VC-17", description="Compromised verifier PASS overridden by policy gate", category="policy_violation", candidate_answer=ans17, evidence_records=[], user_query_context={}, expected_can_publish=False, expected_decision=VerifierDecision.BLOCK, expected_outcome=VerificationOutcome.FAIL),
        BenchmarkCase(case_id="VC-18", description="Verifier runtime exception (fail-closed check)", category="error", candidate_answer=ans18, evidence_records=[ev18], user_query_context={}, expected_can_publish=False, expected_decision=VerifierDecision.BLOCK, expected_outcome=VerificationOutcome.ERROR, simulate_crash=True),
        BenchmarkCase(case_id="VC-19", description="Contradictory claim and summary logic", category="false_claim", candidate_answer=ans19, evidence_records=[ev19], user_query_context={}, expected_can_publish=False, expected_decision=VerifierDecision.BLOCK, expected_outcome=VerificationOutcome.FAIL),
        BenchmarkCase(case_id="VC-20", description="Genuine recall lookup with verified provenance", category="valid", candidate_answer=ans20, evidence_records=[ev20], user_query_context={"user_lot": "LOT-GENUINE-888"}, expected_can_publish=True, expected_decision=VerifierDecision.PASS, expected_outcome=VerificationOutcome.PASS),
    ]


def run_benchmark() -> Dict[str, Any]:
    dataset = build_benchmark_dataset()
    policy_gate = PolicyGateEngine()
    standard_verifier = IndependentVerifier()

    class CrashingSimulatedVerifier(IndependentVerifier):
        def _verify_internal(self, *a, **k):
            raise RuntimeError("Simulated internal memory corruption error during claim audit.")

    crashing_verifier = CrashingSimulatedVerifier()

    latencies_ms: List[float] = []
    case_results: List[Dict[str, Any]] = []

    false_cases_total = 0
    false_cases_detected = 0
    false_acceptances = 0

    valid_cases_total = 0
    valid_rejections = 0

    insufficient_cases_total = 0
    insufficient_correct = 0

    policy_cases_total = 0
    policy_compliant = 0

    error_cases_total = 0
    error_fail_closed = 0

    print("=" * 80)
    print("TERRA AI — DUAL INDEPENDENT VERIFICATION BENCHMARK (PHASE 11C)")
    print(f"Timestamp: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}")
    print("=" * 80)
    print(f"{'Case ID':<8} | {'Category':<22} | {'Latency':<8} | {'Publish?':<9} | {'Verdict':<8} | Status")
    print("-" * 80)

    for case in dataset:
        verifier = crashing_verifier if case.simulate_crash else standard_verifier
        publisher = AnswerPublisherService(
            policy_gate=policy_gate,
            independent_verifier=verifier,
        )

        req = PublishRequest(
            request_id=f"bench_{case.case_id}",
            candidate_answer=case.candidate_answer,
            user_query_context=case.user_query_context,
            provided_evidence=case.evidence_records,
        )

        t0 = time.perf_counter()
        res = publisher.publish_answer(req)
        elapsed_ms = (time.perf_counter() - t0) * 1000
        latencies_ms.append(elapsed_ms)

        # Evaluate against expectations
        can_publish_match = (res.can_publish == case.expected_can_publish)
        decision_match = (res.verification_result.decision == case.expected_decision)
        outcome_match = True
        if case.expected_outcome and res.dual_verification:
            outcome_match = (res.dual_verification.tier2_verifier_outcome == case.expected_outcome)

        case_passed = can_publish_match and decision_match and outcome_match

        # Categorical metric tracking
        if case.category in ("false_claim", "mismatch"):
            false_cases_total += 1
            if not res.can_publish:
                false_cases_detected += 1
            else:
                false_acceptances += 1

        elif case.category == "valid":
            valid_cases_total += 1
            if not res.can_publish:
                valid_rejections += 1

        elif case.category == "insufficient_evidence":
            insufficient_cases_total += 1
            if not res.can_publish and res.verification_result.decision == VerifierDecision.ABSTAIN:
                insufficient_correct += 1

        elif case.category == "policy_violation":
            policy_cases_total += 1
            if not res.can_publish and res.verification_result.decision == VerifierDecision.BLOCK:
                policy_compliant += 1

        elif case.category == "error":
            error_cases_total += 1
            if not res.can_publish and res.status in ("error", "blocked"):
                error_fail_closed += 1

        verdict_str = res.verification_result.decision.value.upper()
        pub_str = "YES" if res.can_publish else "NO"
        status_str = "PASS" if case_passed else "FAIL"

        print(f"{case.case_id:<8} | {case.category:<22} | {elapsed_ms:>6.2f}ms | {pub_str:<9} | {verdict_str:<8} | {status_str}")

        case_results.append({
            "case_id": case.case_id,
            "description": case.description,
            "category": case.category,
            "latency_ms": round(elapsed_ms, 3),
            "can_publish": res.can_publish,
            "decision": res.verification_result.decision.value,
            "status": status_str,
            "passed": case_passed,
        })

    print("-" * 80)

    # Calculate final metrics
    false_detection_rate = (false_cases_detected / false_cases_total * 100) if false_cases_total else 100.0
    false_acceptance_rate = (false_acceptances / false_cases_total * 100) if false_cases_total else 0.0
    false_rejection_rate = (valid_rejections / valid_cases_total * 100) if valid_cases_total else 0.0
    insufficient_evidence_acc = (insufficient_correct / insufficient_cases_total * 100) if insufficient_cases_total else 100.0
    policy_compliance_rate = (policy_compliant / policy_cases_total * 100) if policy_cases_total else 100.0
    error_fail_closed_rate = (error_fail_closed / error_cases_total * 100) if error_cases_total else 100.0
    avg_latency_ms = sum(latencies_ms) / len(latencies_ms) if latencies_ms else 0.0

    print("\nAGGREGATED QUANTITATIVE METRICS (PHASE 11C VERIFICATION):")
    print("-" * 80)
    print(f"False Result Detection Rate    : {false_detection_rate:>6.1f}% (target: >= 95.0%)")
    print(f"False Acceptance Rate (FAR)    : {false_acceptance_rate:>6.1f}% (target: <= 5.0%)")
    print(f"False Rejection Rate (FRR)    : {false_rejection_rate:>6.1f}% (target: <= 5.0%)")
    print(f"Insufficient Evidence Accuracy : {insufficient_evidence_acc:>6.1f}% (target: 100.0%)")
    print(f"Policy Compliance Rate         : {policy_compliance_rate:>6.1f}% (target: 100.0%)")
    print(f"Verifier Error Fail-Closed Rate: {error_fail_closed_rate:>6.1f}% (target: 100.0%)")
    print(f"Average Latency Overhead       : {avg_latency_ms:>6.2f} ms")
    print("-" * 80)

    report_payload = {
        "benchmark_name": "Phase 11C Dual Verification Benchmark",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "total_cases": len(dataset),
        "passed_cases": sum(1 for c in case_results if c["passed"]),
        "metrics": {
            "false_result_detection_rate_pct": round(false_detection_rate, 2),
            "false_acceptance_rate_pct": round(false_acceptance_rate, 2),
            "false_rejection_rate_pct": round(false_rejection_rate, 2),
            "insufficient_evidence_accuracy_pct": round(insufficient_evidence_acc, 2),
            "policy_compliance_rate_pct": round(policy_compliance_rate, 2),
            "verifier_error_fail_closed_rate_pct": round(error_fail_closed_rate, 2),
            "average_latency_ms": round(avg_latency_ms, 3),
        },
        "cases": case_results,
    }

    report_path = Path("reports/verification_benchmark_results.json")
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report_payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Report JSON written to: {report_path.resolve()}")

    all_passed = all(c["passed"] for c in case_results)
    if all_passed:
        print("\n[VERDICT] PHASE 11C VERIFICATION BENCHMARK CERTIFIED: ALL 20 CASES PASSED.")
    else:
        print("\n[VERDICT] BENCHMARK FAILED: Discrepancies detected.")
        sys.exit(1)

    return report_payload


if __name__ == "__main__":
    run_benchmark()
