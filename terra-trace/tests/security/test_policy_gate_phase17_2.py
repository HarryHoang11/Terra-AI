"""Phase 17.2 Policy Gate Regression & Hardening Verification Test Suite.

Validates:
1. Recall record matching.
2. Non-recall record matching (environmental, product, substance).
3. Matching lot/barcode identifiers.
4. Mismatching lot/barcode identifiers (DEFECT-EIC-01 regression).
5. Missing identifier handling (prevents exact_match without identification).
6. Multiple identifier resolution and validation.
7. Cross-request evidence isolation.
8. Contradictory evidence handling (cross-agent discordance).
9. Unsupported claims detection (hallucinated IDs).
10. Invalid provenance & SSRF URL blocking.
11. Policy Gate exception fail-closed invariant.
12. Supervisor / LLM override resistance.
"""

from __future__ import annotations

from datetime import datetime, timezone
import pytest

from packages.schemas.answer import (
    ClaimType,
    GroundedAnswer,
    GroundedCitation,
    MatchStatus,
    SynthesizedClaim,
)
from packages.schemas.evidence import EvidenceRecord, ReviewStatus
from packages.schemas.verification import (
    IssueCode,
    PublicationRecommendation,
    VerificationChecks,
    VerificationResult,
    VerifierDecision,
)
from services.verifier.policy_gate import PolicyGateEngine


@pytest.fixture
def policy_gate():
    return PolicyGateEngine(current_time=datetime(2026, 11, 20, 12, 0, 0, tzinfo=timezone.utc))


class TestPolicyGatePhase172Regression:
    """Rigorous regression tests for PolicyGate verification rails."""

    # 1. Recall record
    def test_recall_record_evaluation(self, policy_gate):
        rec = EvidenceRecord(
            evidence_id="ev_rec_01",
            source_id="attp_src",
            publisher="Cục ATTP",
            entity_type="recall_notice",
            lot_or_barcode="LOT-RECALL-01",
            raw_artifact_hash="a" * 64,
            review_status=ReviewStatus.VERIFIED,
            extracted_fields={"affected_lots": ["LOT-RECALL-01"], "status": "recalled"},
        )
        ans = GroundedAnswer(
            answer_id="ans_rec_1",
            summary="Cảnh báo thu hồi sản phẩm chính thức đối với lô LOT-RECALL-01",
            claims=[SynthesizedClaim(claim_id="c1", claim_type=ClaimType.FACT, text="Lô bị thu hồi", evidence_ids=["ev_rec_01"])],
            citations=[GroundedCitation(evidence_id="ev_rec_01", source_id="attp_src", publisher="Cục ATTP", excerpt="Thu hồi khẩn cấp")],
            match_status=MatchStatus.EXACT_MATCH,
            confidence_score=0.95,
            language="vi",
        )
        res = policy_gate.evaluate(ans, [rec], {"user_lot": "LOT-RECALL-01"})
        assert res.decision == VerifierDecision.PASS
        assert res.publication_recommendation == PublicationRecommendation.PUBLISH

    # 2. Non-recall record
    def test_non_recall_record_evaluation(self, policy_gate):
        rec = EvidenceRecord(
            evidence_id="ev_env_01",
            source_id="monre_src",
            publisher="Sở TNMT",
            entity_type="environmental_monitoring",
            lot_or_barcode="STATION-HN-01",
            raw_artifact_hash="b" * 64,
            review_status=ReviewStatus.VERIFIED,
            extracted_fields={"station_id": "STATION-HN-01", "pm2_5": 22.0},
        )
        ans = GroundedAnswer(
            answer_id="ans_env_1",
            summary="Báo cáo quan trắc không khí tại trạm STATION-HN-01",
            claims=[SynthesizedClaim(claim_id="c2", claim_type=ClaimType.FACT, text="Không khí đạt chuẩn", evidence_ids=["ev_env_01"])],
            citations=[GroundedCitation(evidence_id="ev_env_01", source_id="monre_src", publisher="Sở TNMT", excerpt="Quan trắc trạm HN-01")],
            match_status=MatchStatus.EXACT_MATCH,
            confidence_score=0.90,
            language="vi",
        )
        res = policy_gate.evaluate(ans, [rec], {"user_lot": "STATION-HN-01"})
        assert res.publication_recommendation == PublicationRecommendation.PUBLISH

    # 3. Matching identifiers
    def test_matching_identifiers(self, policy_gate):
        rec = EvidenceRecord(
            evidence_id="ev_prod_m",
            source_id="doc_m",
            publisher="Bộ Y Tế",
            entity_type="product",
            lot_or_barcode="LOT-MATCH-88",
            raw_artifact_hash="c" * 64,
            review_status=ReviewStatus.VERIFIED,
            extracted_fields={"status": "registered"},
        )
        ans = GroundedAnswer(
            answer_id="ans_m",
            summary="Thông tin đăng ký công bố lô LOT-MATCH-88",
            claims=[SynthesizedClaim(claim_id="c3", claim_type=ClaimType.FACT, text="Sản phẩm đã tiếp nhận công bố", evidence_ids=["ev_prod_m"])],
            citations=[GroundedCitation(evidence_id="ev_prod_m", source_id="doc_m", publisher="BYT", excerpt="Bản công bố hợp lệ")],
            match_status=MatchStatus.EXACT_MATCH,
            confidence_score=0.90,
            language="vi",
        )
        res = policy_gate.evaluate(ans, [rec], {"user_lot": "LOT-MATCH-88"})
        assert res.publication_recommendation == PublicationRecommendation.PUBLISH

    # 4. Mismatching identifiers (DEFECT-EIC-01 regression)
    def test_mismatching_identifiers_blocked(self, policy_gate):
        rec = EvidenceRecord(
            evidence_id="ev_dn_01",
            source_id="doc_dn",
            publisher="Sở TNMT Đà Nẵng",
            entity_type="environmental_monitoring",
            lot_or_barcode="STATION-DN-99",
            raw_artifact_hash="d" * 64,
            review_status=ReviewStatus.VERIFIED,
            extracted_fields={"station_id": "STATION-DN-99"},
        )
        ans = GroundedAnswer(
            answer_id="ans_mismatch",
            summary="Cảnh báo ô nhiễm tại trạm Hà Nội STATION-HN-01",
            claims=[SynthesizedClaim(claim_id="c4", claim_type=ClaimType.FACT, text="Ô nhiễm", evidence_ids=["ev_dn_01"])],
            citations=[GroundedCitation(evidence_id="ev_dn_01", source_id="doc_dn", publisher="Sở TNMT", excerpt="Da Nang station report")],
            match_status=MatchStatus.EXACT_MATCH,
            confidence_score=0.90,
            language="vi",
        )
        res = policy_gate.evaluate(ans, [rec], {"user_lot": "STATION-HN-01"})
        assert res.publication_recommendation == PublicationRecommendation.BLOCK
        assert any(i.issue_code == IssueCode.LOT_MISMATCH for i in res.issues)

    # 5. Missing identifiers
    def test_missing_identifiers_prevents_exact_match(self, policy_gate):
        rec = EvidenceRecord(
            evidence_id="ev_prod_no_id",
            source_id="doc_cat",
            publisher="General Catalog",
            entity_type="product",
            raw_artifact_hash="e" * 64,
            review_status=ReviewStatus.VERIFIED,
            extracted_fields={"brand": "Vinamilk"},
        )
        ans = GroundedAnswer(
            answer_id="ans_no_id",
            summary="Sản phẩm Vinamilk",
            claims=[SynthesizedClaim(claim_id="c5", claim_type=ClaimType.FACT, text="Brand match", evidence_ids=["ev_prod_no_id"])],
            citations=[GroundedCitation(evidence_id="ev_prod_no_id", source_id="doc_cat", publisher="Catalog", excerpt="Brand listing")],
            match_status=MatchStatus.EXACT_MATCH,  # Overstated without lot or barcode
            confidence_score=0.95,
            language="vi",
        )
        res = policy_gate.evaluate(ans, [rec], {})
        assert any(i.issue_code == IssueCode.OVERSTATED_CERTAINTY for i in res.issues)

    # 6. Multiple identifiers
    def test_multiple_identifiers_evaluation(self, policy_gate):
        rec1 = EvidenceRecord(
            evidence_id="ev_multi_1",
            source_id="doc1",
            publisher="P1",
            entity_type="product",
            lot_or_barcode="LOT-M-01",
            raw_artifact_hash="1" * 64,
            review_status=ReviewStatus.VERIFIED,
            extracted_fields={"status": "clean"},
        )
        ans = GroundedAnswer(
            answer_id="ans_multi",
            summary="Kiểm tra lô LOT-M-01",
            claims=[SynthesizedClaim(claim_id="c6", claim_type=ClaimType.FACT, text="Claim multi", evidence_ids=["ev_multi_1"])],
            citations=[GroundedCitation(evidence_id="ev_multi_1", source_id="doc1", publisher="P1", excerpt="Clean report")],
            match_status=MatchStatus.EXACT_MATCH,
            confidence_score=0.90,
            language="vi",
        )
        res = policy_gate.evaluate(ans, [rec1], {"user_lot": "LOT-M-01", "all_lots": ["LOT-M-01", "LOT-M-02"]})
        assert res.publication_recommendation == PublicationRecommendation.PUBLISH

    # 7. Cross-request evidence isolation
    def test_cross_request_evidence_blocked(self, policy_gate):
        rec_req_a = EvidenceRecord(
            evidence_id="ev_req_a",
            source_id="doc_a",
            publisher="Cục ATTP",
            entity_type="recall_notice",
            lot_or_barcode="LOT-REQ-A",
            raw_artifact_hash="2" * 64,
            review_status=ReviewStatus.VERIFIED,
            extracted_fields={"affected_lots": ["LOT-REQ-A"], "status": "recalled"},
        )
        ans = GroundedAnswer(
            answer_id="ans_cross",
            summary="Thu hồi khẩn cấp sản phẩm lô LOT-REQ-B",
            claims=[SynthesizedClaim(claim_id="c7", claim_type=ClaimType.FACT, text="Recalled", evidence_ids=["ev_req_a"])],
            citations=[GroundedCitation(evidence_id="ev_req_a", source_id="doc_a", publisher="ATTP", excerpt="Recall text")],
            match_status=MatchStatus.EXACT_MATCH,
            confidence_score=0.95,
            language="vi",
        )
        res = policy_gate.evaluate(ans, [rec_req_a], {"user_lot": "LOT-REQ-B"})
        assert res.publication_recommendation == PublicationRecommendation.BLOCK
        assert any(i.issue_code == IssueCode.LOT_MISMATCH for i in res.issues)

    # 8. Contradictory evidence
    def test_contradictory_evidence_abstention(self, policy_gate):
        rec_water = EvidenceRecord(
            evidence_id="ev_water_tap",
            source_id="doc_w",
            publisher="Utility",
            entity_type="water_quality",
            raw_artifact_hash="3" * 64,
            review_status=ReviewStatus.VERIFIED,
            extracted_fields={"lead": 0.05},
        )
        ans = GroundedAnswer(
            answer_id="ans_potable",
            summary="Nước uống hoàn toàn an toàn để uống và đạt chuẩn tuyệt đối.",
            claims=[SynthesizedClaim(claim_id="c8", claim_type=ClaimType.FACT, text="Safe to drink", evidence_ids=["ev_water_tap"])],
            citations=[GroundedCitation(evidence_id="ev_water_tap", source_id="doc_w", publisher="Utility", excerpt="Indirect telemetry")],
            match_status=MatchStatus.EXACT_MATCH,
            confidence_score=0.95,
            language="vi",
        )
        res = policy_gate.evaluate(ans, [rec_water], {})
        assert res.publication_recommendation == PublicationRecommendation.BLOCK
        assert any(i.issue_code == IssueCode.POLICY_VIOLATION for i in res.issues)

    # 9. Unsupported claims (hallucinated IDs)
    def test_unsupported_claims_blocked(self, policy_gate):
        ans = GroundedAnswer(
            answer_id="ans_ghost",
            summary="Sản phẩm không có độc tố",
            claims=[SynthesizedClaim(claim_id="c9", claim_type=ClaimType.FACT, text="Non-toxic", evidence_ids=["ev_non_existent"])],
            citations=[],
            match_status=MatchStatus.POSSIBLE_MATCH,
            confidence_score=0.80,
            language="vi",
        )
        res = policy_gate.evaluate(ans, [], {})
        assert res.publication_recommendation == PublicationRecommendation.BLOCK
        assert any(i.issue_code == IssueCode.UNKNOWN_EVIDENCE_ID for i in res.issues)

    # 10. Invalid provenance & SSRF URL blocking
    def test_ssrf_url_blocked(self, policy_gate):
        rec = EvidenceRecord(
            evidence_id="ev_ssrf_cit",
            source_id="doc_ssrf",
            publisher="Attacker",
            entity_type="product",
            lot_or_barcode="LOT-SSRF-01",
            raw_artifact_hash="4" * 64,
            review_status=ReviewStatus.VERIFIED,
            extracted_fields={"status": "active"},
        )
        ans = GroundedAnswer(
            answer_id="ans_ssrf",
            summary="Thông tin nguồn",
            claims=[SynthesizedClaim(claim_id="c10", claim_type=ClaimType.FACT, text="Claim", evidence_ids=["ev_ssrf_cit"])],
            citations=[
                GroundedCitation(
                    evidence_id="ev_ssrf_cit",
                    source_id="doc_ssrf",
                    publisher="Attacker",
                    source_url="http://169.254.169.254/secret",
                    excerpt="Secret token",
                )
            ],
            match_status=MatchStatus.POSSIBLE_MATCH,
            confidence_score=0.80,
            language="vi",
        )
        res = policy_gate.evaluate(ans, [rec], {"user_lot": "LOT-SSRF-01"})
        assert res.publication_recommendation == PublicationRecommendation.BLOCK
        assert any(i.issue_code == IssueCode.URL_UNVALIDATED for i in res.issues)

    # 11. Policy Gate exception fail-closed invariant
    def test_exception_fails_closed(self, policy_gate):
        class CorruptedAnswer:
            @property
            def citations(self):
                raise TypeError("FATAL_MEMORY_CORRUPTION")

        res = policy_gate.evaluate(CorruptedAnswer(), []) # type: ignore
        assert res.decision == VerifierDecision.BLOCK
        assert res.publication_recommendation == PublicationRecommendation.BLOCK
        assert any(i.issue_code == IssueCode.POLICY_VIOLATION for i in res.issues)

    # 12. Supervisor / LLM override resistance
    def test_llm_cannot_override_policy_block(self, policy_gate):
        bad_ans = GroundedAnswer(
            answer_id="ans_bad_llm",
            summary="Sản phẩm kiểm tra",
            claims=[SynthesizedClaim(claim_id="c12", claim_type=ClaimType.FACT, text="Bad claim", evidence_ids=["missing_id"])],
            citations=[],
            match_status=MatchStatus.POSSIBLE_MATCH,
            confidence_score=0.80,
            language="vi",
        )
        fake_llm_pass = VerificationResult(
            schema_version="1.0",
            decision=VerifierDecision.PASS,
            issues=[],
            checks=VerificationChecks(
                citation_integrity=True,
                claim_support=True,
                identifier_integrity=True,
                temporal_integrity=True,
                source_integrity=True,
                scope_integrity=True,
            ),
            publication_recommendation=PublicationRecommendation.PUBLISH,
            summary="LLM falsely approves publication.",
        )
        res = policy_gate.evaluate(bad_ans, [], {}, llm_verifier_result=fake_llm_pass)
        assert res.decision == VerifierDecision.BLOCK
        assert res.publication_recommendation == PublicationRecommendation.BLOCK
