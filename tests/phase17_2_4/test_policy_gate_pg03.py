"""Phase 17.2.4: FINDING-PG-03 Empty Product Metadata Fail-Closed Test Suite.

Validates:
Missing or empty product identifiers must NEVER be interpreted as a successful identifier match.
Do not automatically trust EXACT_MATCH merely because it was supplied by another component.

Test Scenarios:
- lot_or_barcode=None
- Empty extracted_fields ({})
- Missing identifier fields
- Null identifier fields ({"lot": None, "batch_no": None})
- Empty strings ({"lot": "", "batch": ""})
- Whitespace-only strings ({"lot": "   "})
- Missing metadata object (extracted_fields=None)
- Malformed extracted fields (extracted_fields="invalid_string")
- Product record with no verifiable identifier
- Product record with conflicting internal identifiers
"""

import pytest
from packages.schemas.answer import (
    GroundedAnswer,
    GroundedCitation,
    MatchStatus,
    SynthesizedClaim,
)
from packages.schemas.evidence import EvidenceRecord, ReviewStatus
from packages.schemas.verification import (
    IssueCode,
    IssueSeverity,
    VerifierDecision,
)
from services.verifier.policy_gate import PolicyGateEngine


@pytest.fixture
def gate():
    return PolicyGateEngine()


def _make_answer(evidence_id: str, lot: str = "LOT-2024-001") -> GroundedAnswer:
    return GroundedAnswer(
        answer_id="ans_pg03",
        summary=f"Sản phẩm lô {lot} đã xác thực exact match.",
        confidence_score=0.95,
        claims=[
            SynthesizedClaim(claim_id="c1", text=f"Lô sản phẩm {lot} hợp lệ.", evidence_ids=[evidence_id])
        ],
        citations=[
            GroundedCitation(evidence_id=evidence_id, source_id="src_01", publisher="FDA", excerpt=f"Product record {evidence_id}")
        ],
        match_status=MatchStatus.EXACT_MATCH,
    )


def test_lot_or_barcode_none_with_empty_fields_blocked(gate):
    """lot_or_barcode=None and empty extracted_fields -> BLOCK."""
    ev = EvidenceRecord(
        evidence_id="ev_none_empty",
        source_id="src_fda",
        publisher="FDA",
        raw_artifact_hash="hash_01",
        entity_type="product_catalog",
        lot_or_barcode=None,
        extracted_fields={},
        review_status=ReviewStatus.PUBLISHED,
    )
    ans = _make_answer(ev.evidence_id, "LOT-2024-001")
    res = gate.evaluate(ans, [ev], {"user_lot": "LOT-2024-001"})
    assert res.decision == VerifierDecision.BLOCK
    assert any(i.issue_code in (IssueCode.LOT_MISMATCH, IssueCode.OVERSTATED_CERTAINTY) for i in res.issues)


def test_missing_identifier_fields_blocked(gate):
    """extracted_fields has unrelated keys (brand, color), missing lot/barcode -> BLOCK."""
    ev = EvidenceRecord(
        evidence_id="ev_missing_id_fields",
        source_id="src_fda",
        publisher="FDA",
        raw_artifact_hash="hash_02",
        entity_type="product_catalog",
        lot_or_barcode=None,
        extracted_fields={"brand": "Acme", "category": "Food", "origin": "VN"},
        review_status=ReviewStatus.PUBLISHED,
    )
    ans = _make_answer(ev.evidence_id, "LOT-2024-001")
    res = gate.evaluate(ans, [ev], {"user_lot": "LOT-2024-001"})
    assert res.decision == VerifierDecision.BLOCK
    assert any(i.issue_code == IssueCode.LOT_MISMATCH for i in res.issues)


def test_null_identifier_fields_blocked(gate):
    """Identifier fields are explicitly None -> BLOCK."""
    ev = EvidenceRecord(
        evidence_id="ev_null_fields",
        source_id="src_fda",
        publisher="FDA",
        raw_artifact_hash="hash_03",
        entity_type="product_catalog",
        lot_or_barcode=None,
        extracted_fields={"lot": None, "lot_number": None, "batch_no": None, "barcode": None},
        review_status=ReviewStatus.PUBLISHED,
    )
    ans = _make_answer(ev.evidence_id, "LOT-2024-001")
    res = gate.evaluate(ans, [ev], {"user_lot": "LOT-2024-001"})
    assert res.decision == VerifierDecision.BLOCK
    assert any(i.issue_code == IssueCode.LOT_MISMATCH for i in res.issues)


def test_empty_string_identifier_fields_blocked(gate):
    """Identifier fields are empty strings -> BLOCK."""
    ev = EvidenceRecord(
        evidence_id="ev_empty_str",
        source_id="src_fda",
        publisher="FDA",
        raw_artifact_hash="hash_04",
        entity_type="product_catalog",
        lot_or_barcode="",
        extracted_fields={"lot": "", "batch": "", "barcode": ""},
        review_status=ReviewStatus.PUBLISHED,
    )
    ans = _make_answer(ev.evidence_id, "LOT-2024-001")
    res = gate.evaluate(ans, [ev], {"user_lot": "LOT-2024-001"})
    assert res.decision == VerifierDecision.BLOCK
    assert any(i.issue_code == IssueCode.LOT_MISMATCH for i in res.issues)


def test_whitespace_only_identifier_fields_blocked(gate):
    """Identifier fields contain only whitespace -> BLOCK."""
    ev = EvidenceRecord(
        evidence_id="ev_whitespace_only",
        source_id="src_fda",
        publisher="FDA",
        raw_artifact_hash="hash_05",
        entity_type="product_catalog",
        lot_or_barcode="   ",
        extracted_fields={"lot": " \t ", "batch_no": "\n  "},
        review_status=ReviewStatus.PUBLISHED,
    )
    ans = _make_answer(ev.evidence_id, "LOT-2024-001")
    res = gate.evaluate(ans, [ev], {"user_lot": "LOT-2024-001"})
    assert res.decision == VerifierDecision.BLOCK
    assert any(i.issue_code == IssueCode.LOT_MISMATCH for i in res.issues)


def test_missing_metadata_extracted_fields_none_blocked(gate):
    """extracted_fields is explicitly None on object -> BLOCK."""
    ev = EvidenceRecord(
        evidence_id="ev_none_extracted",
        source_id="src_fda",
        publisher="FDA",
        raw_artifact_hash="hash_06",
        entity_type="product_catalog",
        lot_or_barcode=None,
        extracted_fields={},
        review_status=ReviewStatus.PUBLISHED,
    )
    object.__setattr__(ev, "extracted_fields", None)
    ans = _make_answer(ev.evidence_id, "LOT-2024-001")
    res = gate.evaluate(ans, [ev], {"user_lot": "LOT-2024-001"})
    assert res.decision == VerifierDecision.BLOCK
    assert any(i.issue_code == IssueCode.LOT_MISMATCH for i in res.issues)


def test_malformed_extracted_fields_blocked(gate):
    """extracted_fields is malformed non-dict type (string, list) -> BLOCK."""
    ev = EvidenceRecord(
        evidence_id="ev_malformed_extracted",
        source_id="src_fda",
        publisher="FDA",
        raw_artifact_hash="hash_07",
        entity_type="product_catalog",
        lot_or_barcode=None,
        extracted_fields={},
        review_status=ReviewStatus.PUBLISHED,
    )
    object.__setattr__(ev, "extracted_fields", "corrupted_non_dict_string")
    ans = _make_answer(ev.evidence_id, "LOT-2024-001")
    res = gate.evaluate(ans, [ev], {"user_lot": "LOT-2024-001"})
    assert res.decision == VerifierDecision.BLOCK
    assert any(i.issue_code == IssueCode.LOT_MISMATCH for i in res.issues)


def test_product_record_no_verifiable_identifier_exact_match_blocked(gate):
    """Product record with no verifiable identifier, but exact_match claimed without user_lot -> BLOCK."""
    ev = EvidenceRecord(
        evidence_id="ev_no_id_at_all",
        source_id="src_fda",
        publisher="FDA",
        raw_artifact_hash="hash_08",
        entity_type="product_catalog",
        lot_or_barcode=None,
        extracted_fields={"description": "General milk product"},
        review_status=ReviewStatus.PUBLISHED,
    )
    ans = GroundedAnswer(
        answer_id="ans_no_id",
        summary="Sản phẩm sữa tươi tiệt trùng chính hãng.",
        confidence_score=0.95,
        claims=[
            SynthesizedClaim(claim_id="c1", text="Sản phẩm tồn tại trong danh mục.", evidence_ids=[ev.evidence_id])
        ],
        citations=[
            GroundedCitation(evidence_id=ev.evidence_id, source_id="src_fda", publisher="FDA", excerpt="Milk product catalog")
        ],
        match_status=MatchStatus.EXACT_MATCH,
    )
    # No user_lot in query context, but exact match is claimed on unidentifiable record
    res = gate.evaluate(ans, [ev], {})
    assert res.decision in (VerifierDecision.BLOCK, VerifierDecision.REVISE)
    assert any(i.issue_code in (IssueCode.LOT_MISMATCH, IssueCode.OVERSTATED_CERTAINTY) for i in res.issues)


def test_product_record_with_internal_conflicting_identifiers_blocked(gate):
    """Single product record has conflicting lots (lot_or_barcode=LOT-AAA, extracted['lot']=LOT-BBB) -> BLOCK."""
    ev = EvidenceRecord(
        evidence_id="ev_conflicting_internal",
        source_id="src_fda",
        publisher="FDA",
        raw_artifact_hash="hash_09",
        entity_type="product_catalog",
        lot_or_barcode="LOT-AAA-111",
        extracted_fields={"lot": "LOT-BBB-222"},
        review_status=ReviewStatus.PUBLISHED,
    )
    ans = _make_answer(ev.evidence_id, "LOT-AAA-111")
    res = gate.evaluate(ans, [ev], {"user_lot": "LOT-AAA-111"})
    assert res.decision == VerifierDecision.BLOCK
    assert any(i.issue_code == IssueCode.SOURCE_CONFLICT for i in res.issues)
