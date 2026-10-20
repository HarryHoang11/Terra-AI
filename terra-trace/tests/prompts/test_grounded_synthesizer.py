"""Tests for Grounded Synthesizer Prompt and Schemas."""

from pathlib import Path
import pytest
from pydantic import ValidationError

from packages.schemas.answer import (
    ClaimType,
    GroundedAnswer,
    GroundedCitation,
    MatchStatus,
    SynthesizedClaim,
)

BASE_DIR = Path(__file__).resolve().parent.parent.parent
PROMPT_PATH = BASE_DIR / "services" / "retrieval" / "prompts" / "grounded_synthesizer.v1.txt"


def test_grounded_synthesizer_prompt_contents():
    """Verify synthesizer prompt contains all grounding and abstention directives."""
    assert PROMPT_PATH.exists(), f"Prompt file missing at {PROMPT_PATH}"
    prompt_text = PROMPT_PATH.read_text(encoding="utf-8")

    assert "ROLE" in prompt_text
    assert "INPUT TRUST BOUNDARIES" in prompt_text
    assert "SYNTHESIS & GROUNDING RULES" in prompt_text
    assert "Claim-Evidence Binding" in prompt_text
    assert "Mandatory Safety Abstention" in prompt_text
    assert "OUTPUT RULES" in prompt_text

    # Match status enums
    assert "exact_match" in prompt_text
    assert "possible_match" in prompt_text
    assert "no_match" in prompt_text
    assert "insufficient_evidence" in prompt_text

    # Safety abstention rule
    assert "NEVER assert that a product, chemical, or water source is \"safe\"" in prompt_text


def test_grounded_answer_valid_schema():
    """Verify GroundedAnswer validates an evidence-grounded recall answer."""
    citation = GroundedCitation(
        evidence_id="ev-cpsc-991",
        source_id="cpsc_api",
        publisher="U.S. Consumer Product Safety Commission",
        source_url="https://cpsc.gov/recalls/2026/ecoplay-wooden-teether",
        excerpt="EcoPlay Wooden Teethers with LOT-4412 recalled due to small part detachment.",
    )
    claim = SynthesizedClaim(
        claim_id="cl-001",
        claim_type=ClaimType.FACT,
        text="EcoPlay Wooden Teethers with LOT-4412 are recalled due to choking hazard.",
        evidence_ids=["ev-cpsc-991"],
    )
    answer = GroundedAnswer(
        answer_id="ans-001",
        summary="The product is subject to an active safety recall.",
        claims=[claim],
        citations=[citation],
        match_status=MatchStatus.EXACT_MATCH,
        confidence_score=0.98,
        abstention=False,
        evidence_limits=["Recall notice applies to lots manufactured between 2025 and 2026."],
        suggested_followups=["Contact manufacturer for full refund."],
        language="en",
    )
    assert answer.match_status == MatchStatus.EXACT_MATCH
    assert answer.claims[0].evidence_ids == ["ev-cpsc-991"]
    assert answer.abstention is False


def test_grounded_claim_requires_evidence_id():
    """Verify SynthesizedClaim enforces at least one backing evidence ID."""
    with pytest.raises(ValidationError):
        SynthesizedClaim(
            claim_id="cl-bad",
            claim_type=ClaimType.FACT,
            text="This product is completely safe without any citation.",
            evidence_ids=[],  # Empty list violates min_length=1
        )


def test_safety_abstention_behavior():
    """Verify correct abstention payload when evidence is insufficient or indirect."""
    answer = GroundedAnswer(
        answer_id="ans-abstain-002",
        summary="Không đủ bằng chứng trực tiếp để xác định độ an toàn của nguồn nước gia đình.",
        claims=[],
        citations=[],
        match_status=MatchStatus.INSUFFICIENT_EVIDENCE,
        confidence_score=0.3,
        abstention=True,
        uncertainty_notes="Chỉ có dữ liệu cảm biến sông gián tiếp từ trạm đo xa; không có xét nghiệm mạng lưới cấp nước sinh hoạt.",
        evidence_limits=["Không có kết quả kiểm nghiệm vi sinh tại vòi nước."],
        suggested_followups=["Yêu cầu cơ quan cấp nước địa phương cung cấp báo cáo chất lượng nước sinh hoạt."],
        language="vi",
    )
    assert answer.abstention is True
    assert answer.match_status == MatchStatus.INSUFFICIENT_EVIDENCE
    assert answer.language == "vi"
