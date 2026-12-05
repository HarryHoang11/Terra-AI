"""Unit and Integration Tests for Advanced Compound Reasoning & Critic Agent (Phase 17.2.5).

Verifies:
1. CriticAgent detects unsupported claims, phantom evidence, overconfidence, cross-domain contamination.
2. Dynamic replanning loop activates when zero evidence is retrieved.
3. Policy Gate Supremacy: Multi-agent or Critic approval NEVER overrides Policy Gate.
"""

import pytest
from packages.agents.critic import (
    CriticAgent,
    CritiqueIssueType,
    CritiqueRequest,
    CritiqueVerdict,
)
from packages.orchestrator.adaptive_reasoning import AdaptiveReasoningEngine
from packages.schemas.answer import (
    ClaimType,
    GroundedAnswer,
    GroundedCitation,
    MatchStatus,
    SynthesizedClaim,
)
from packages.schemas.domain import DomainID
from packages.schemas.evidence import EvidenceRecord, ReviewStatus
from packages.schemas.verification import VerifierDecision
from services.retrieval.repository_contract import EvidenceRepositoryContract


def make_evidence(
    evidence_id: str,
    source_id: str = "src_default",
    publisher: str = "Bộ Y tế - Cục ATTP",
    entity_type: str = "product",
    lot_or_barcode: str = None,
    extracted_fields: dict = None,
    review_status: ReviewStatus = ReviewStatus.PUBLISHED,
) -> EvidenceRecord:
    return EvidenceRecord(
        evidence_id=evidence_id,
        source_id=source_id,
        publisher=publisher,
        entity_type=entity_type,
        lot_or_barcode=lot_or_barcode,
        extracted_fields=extracted_fields or {},
        raw_artifact_hash="a1b2c3d4e5f60718293a4b5c6d7e8f90a1b2c3d4e5f60718293a4b5c6d7e8f90",
        review_status=review_status,
    )


class MockEvidenceRepository(EvidenceRepositoryContract):
    """Hermetic repository for adaptive reasoning testing."""

    def __init__(self, records=None):
        self._records = records or []

    def get_by_id(self, evidence_id: str):
        for r in self._records:
            if r.evidence_id == evidence_id:
                return r
        return None

    def list_all(self):
        return list(self._records)

    def search_evidence(self, query: str, limit: int = 10):
        return list(self._records)[:limit]

    def get_evidence_for_domain(self, domain, substance_id=None, lot_number=None, gtin=None, limit=10, tenant_id=None):
        target_domain = domain.value if hasattr(domain, "value") else str(domain).lower()
        results = []
        for r in self._records:
            if tenant_id and getattr(r, "tenant_id", None) and r.tenant_id != tenant_id:
                continue
            rd = r.entity_type.lower()
            if target_domain in ("product", "recall") and not any(k in rd for k in ("product", "recall")):
                continue
            elif target_domain in ("environment", "environmental") and not any(k in rd for k in ("environment", "air", "water")):
                continue
            elif target_domain in ("health", "clinical") and not any(k in rd for k in ("health", "clinical", "patient")):
                continue
            elif target_domain in ("substance", "chemical") and not any(k in rd for k in ("substance", "chemical", "cas")):
                continue

            if lot_number and r.lot_or_barcode != lot_number:
                continue
            if gtin and r.lot_or_barcode != gtin:
                continue
            results.append(r)
        return results[:limit]

    def get_evidence_by_id(self, evidence_id):
        for r in self._records:
            if r.evidence_id == evidence_id:
                return r
        return None

    def list_all(self):
        return list(self._records)


def test_critic_unsupported_claim_detection():
    """Verify Critic flags claims lacking evidence IDs or citing non-existent IDs."""
    critic = CriticAgent()
    answer = GroundedAnswer(
        schema_version="1.0",
        result_type="product_verification",
        answer_id="ans_crit_1",
        summary="Cà phê nhiễm độc nặng.",
        match_status=MatchStatus.EXACT_MATCH,
        confidence_score=0.99,
        claims=[
            SynthesizedClaim(
                claim_id="c1",
                claim_type=ClaimType.FACT,
                text="Bản ghi xác nhận từ kiểm định.",
                evidence_ids=["phantom_eid_999"],  # Phantom evidence not in pool!
            ),
        ],
        citations=[],
        language="vi",
    )

    req = CritiqueRequest(
        query="Kiểm tra cà phê",
        target_domains=[DomainID.PRODUCT],
        candidate_answer=answer,
        available_evidence=[],
    )

    res = critic.critique(req)
    assert res.verdict in (CritiqueVerdict.REVISION_REQUIRED, CritiqueVerdict.REJECTED)
    issue_types = {iss.issue_type for iss in res.issues}
    assert CritiqueIssueType.UNSUPPORTED_CLAIM in issue_types


def test_critic_cross_domain_contamination():
    """Verify Critic catches clinical diagnostic assertions in agricultural/food safety answers."""
    critic = CriticAgent()
    ev = make_evidence(
        evidence_id="ev_1",
        source_id="src_1",
        entity_type="product",
        publisher="Bộ Y tế - ATTP",
        extracted_fields={"excerpt": "Kết quả xét nghiệm an toàn thực phẩm."},
    )
    answer = GroundedAnswer(
        schema_version="1.0",
        result_type="product_verification",
        answer_id="ans_crit_2",
        summary="Sản phẩm an toàn cho bệnh nhân điều trị liều lượng kê đơn.",
        match_status=MatchStatus.POSSIBLE_MATCH,
        confidence_score=0.9,
        claims=[
            SynthesizedClaim(
                claim_id="c1",
                claim_type=ClaimType.FACT,
                text="Bệnh nhân uống theo kê đơn không có triệu chứng ngộ độc.",
                evidence_ids=["ev_1"],
            )
        ],
        citations=[
            GroundedCitation(
                evidence_id="ev_1",
                source_id="src_1",
                publisher="Bộ Y tế - ATTP",
                excerpt="Kết quả xét nghiệm an toàn thực phẩm.",
            )
        ],
        language="vi",
    )

    req = CritiqueRequest(
        query="Sữa chua tiệt trùng",
        target_domains=[DomainID.PRODUCT],
        candidate_answer=answer,
        available_evidence=[ev],
    )

    res = critic.critique(req)
    assert any(iss.issue_type == CritiqueIssueType.DOMAIN_CONTAMINATION for iss in res.issues)


def test_critic_ocr_hallucination_detection():
    """Verify Critic flags lot numbers asserted in answers that never appeared in OCR text."""
    critic = CriticAgent()
    ev = make_evidence(
        evidence_id="ev_ocr_1",
        source_id="src_ocr",
        entity_type="product",
        publisher="Phòng xét nghiệm",
        extracted_fields={"excerpt": "Phát hiện mẫu nhiễm khuẩn."},
    )
    answer = GroundedAnswer(
        schema_version="1.0",
        result_type="product_verification",
        answer_id="ans_crit_3",
        summary="Phát hiện lô hàng LOT-XYZ-9999 bị nhiễm khuẩn.",
        match_status=MatchStatus.EXACT_MATCH,
        confidence_score=0.95,
        claims=[
            SynthesizedClaim(
                claim_id="c1",
                claim_type=ClaimType.FACT,
                text="Sản phẩm thuộc Lô LOT-XYZ-9999 có khuẩn E.coli.",
                evidence_ids=["ev_ocr_1"],
            )
        ],
        citations=[
            GroundedCitation(
                evidence_id="ev_ocr_1",
                source_id="src_ocr",
                publisher="Phòng xét nghiệm",
                excerpt="Phát hiện mẫu nhiễm khuẩn.",
            )
        ],
        language="vi",
    )

    req = CritiqueRequest(
        query="Kiểm tra ảnh bao bì",
        target_domains=[DomainID.PRODUCT],
        candidate_answer=answer,
        available_evidence=[ev],
        raw_ocr_texts=["Bao bì sản phẩm sữa chua, HSD: 12/2026, Lô SX: LOT-ABC-1111"],
    )

    res = critic.critique(req)
    assert res.verdict == CritiqueVerdict.REJECTED
    assert any(iss.issue_type == CritiqueIssueType.OCR_HALLUCINATION for iss in res.issues)


def test_adaptive_reasoning_replanning_loop_on_empty_evidence():
    """Verify that AdaptiveReasoningEngine replans when initial retrieval is empty."""
    ev = make_evidence(
        evidence_id="ev_gen_1",
        source_id="src_gen",
        entity_type="product",
        publisher="Cục ATTP",
        lot_or_barcode=None,
        extracted_fields={
            "title": "Tiêu chuẩn an toàn thực phẩm tổng quát",
            "excerpt": "Tiêu chuẩn an toàn vệ sinh thực phẩm quốc gia.",
        },
    )
    repo = MockEvidenceRepository(records=[ev])
    engine = AdaptiveReasoningEngine(repository=repo, max_replan_attempts=1)

    result = engine.execute(query="Kiểm tra lô LÔ-NONEXISTENT an toàn thực phẩm")
    assert result.plan.revision_count >= 1
    assert len(result.plan.replan_reasons) >= 1
    assert len(result.evidence_gathered) >= 1
    assert result.published is True


def test_policy_gate_supremacy_cannot_be_overridden_by_critic():
    """CRITICAL TEST: Even if Critic approves an answer, Policy Gate rejection is final and absolute."""
    ev = make_evidence(
        evidence_id="ev_clin_1",
        source_id="src_clin",
        entity_type="clinical",
        publisher="Bệnh viện Chợ Rẫy",
        lot_or_barcode="BN-112233",
        extracted_fields={"patient_id": "BN-112233", "excerpt": "Bệnh án lâm sàng bệnh nhân BN-112233."},
    )
    repo = MockEvidenceRepository(records=[ev])
    engine = AdaptiveReasoningEngine(repository=repo)

    # Query asking for a completely different patient BN-998877
    result = engine.execute(
        query="Báo cáo bệnh án bệnh nhân BN-998877",
        user_roles=["guest"],
    )

    # Policy Gate blocks due to mismatched patient identifier or cross-tenant privacy
    assert result.verification_result.decision == VerifierDecision.BLOCK
    assert result.published is False
    assert "[POLICY_GATE_REJECTED]" in result.final_output_text
