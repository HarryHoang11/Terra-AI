"""Phase 17.2.2 Independent Adversarial Regression Suite: Policy Gate Multi-Domain Verification.

Verifies that PolicyGateEngine correctly scopes identifier verification to domain-specific citations
and eliminates false rejections across cross-domain queries while preserving fail-closed security.
"""

import pytest
from services.verifier.policy_gate import PolicyGateEngine
from packages.schemas.answer import GroundedAnswer, SynthesizedClaim, GroundedCitation, MatchStatus
from packages.schemas.evidence import EvidenceRecord, ReviewStatus
from packages.schemas.verification import VerifierDecision, IssueCode


@pytest.fixture
def gate():
    return PolicyGateEngine()


@pytest.fixture
def product_record():
    return EvidenceRecord(
        evidence_id="ev_prod_01",
        source_id="src_fda_01",
        entity_type="recall_notice",
        lot_or_barcode="LOT-OK-100",
        publisher="FDA",
        raw_artifact_hash="a" * 64,
        review_status=ReviewStatus.PUBLISHED,
        extracted_fields={"affected_lots": ["LOT-OK-100"], "product_name": "Milk"},
    )


@pytest.fixture
def env_record():
    return EvidenceRecord(
        evidence_id="ev_env_01",
        source_id="src_monre_01",
        entity_type="environmental_signal",
        lot_or_barcode="STATION-HN-01",
        publisher="MONRE",
        raw_artifact_hash="b" * 64,
        review_status=ReviewStatus.PUBLISHED,
        extracted_fields={"station_id": "STATION-HN-01", "pm25": 42.5},
    )


@pytest.fixture
def substance_record():
    return EvidenceRecord(
        evidence_id="ev_sub_01",
        source_id="src_epa_01",
        entity_type="toxicology_reference",
        lot_or_barcode="50-00-0",
        publisher="US_EPA_IRIS",
        raw_artifact_hash="c" * 64,
        review_status=ReviewStatus.PUBLISHED,
        extracted_fields={"cas": "50-00-0", "substance_name": "Formaldehyde"},
    )


@pytest.fixture
def clinical_record():
    return EvidenceRecord(
        evidence_id="ev_clin_01",
        source_id="src_hosp_01",
        entity_type="clinical_summary",
        lot_or_barcode="PATIENT-001",
        publisher="Hospital_A",
        raw_artifact_hash="d" * 64,
        review_status=ReviewStatus.PUBLISHED,
        extracted_fields={"subject_id": "PATIENT-001", "adverse_event": "Rash"},
    )


# 1. Matching Product Lot alone
def test_matching_product_lot_passes(gate, product_record):
    ans = GroundedAnswer(
        answer_id="ans_01",
        summary="Product lot LOT-OK-100 recalled.",
        confidence_score=0.95,
        claims=[SynthesizedClaim(claim_id="c1", text="LOT-OK-100 recalled", evidence_ids=["ev_prod_01"])],
        citations=[GroundedCitation(evidence_id="ev_prod_01", source_id="src_fda_01", publisher="FDA", excerpt="LOT-OK-100 recall")],
        match_status=MatchStatus.EXACT_MATCH,
    )
    res = gate.evaluate(ans, [product_record], {"user_lot": "LOT-OK-100"})
    assert res.decision == VerifierDecision.PASS
    assert len(res.issues) == 0


# 2. Mismatching Product Lot alone -> BLOCKED
def test_mismatching_product_lot_blocked(gate, product_record):
    ans = GroundedAnswer(
        answer_id="ans_02",
        summary="Product lot LOT-OK-100 recalled.",
        confidence_score=0.95,
        claims=[SynthesizedClaim(claim_id="c1", text="LOT-OK-100 recalled", evidence_ids=["ev_prod_01"])],
        citations=[GroundedCitation(evidence_id="ev_prod_01", source_id="src_fda_01", publisher="FDA", excerpt="LOT-OK-100 recall")],
        match_status=MatchStatus.EXACT_MATCH,
    )
    res = gate.evaluate(ans, [product_record], {"user_lot": "LOT-MISMATCH-999"})
    assert res.decision == VerifierDecision.BLOCK
    assert any("LOT_MISMATCH" in i.issue_code.value for i in res.issues)


# 3. Matching Environmental Station alone
def test_matching_environmental_station_passes(gate, env_record):
    ans = GroundedAnswer(
        answer_id="ans_03",
        summary="Station STATION-HN-01 PM2.5 is 42.5.",
        confidence_score=0.92,
        claims=[SynthesizedClaim(claim_id="c1", text="PM2.5 is 42.5", evidence_ids=["ev_env_01"])],
        citations=[GroundedCitation(evidence_id="ev_env_01", source_id="src_monre_01", publisher="MONRE", excerpt="PM2.5: 42.5")],
        match_status=MatchStatus.EXACT_MATCH,
    )
    res = gate.evaluate(ans, [env_record], {"station_id": "STATION-HN-01"})
    assert res.decision == VerifierDecision.PASS


# 4. Mismatching Environmental Station alone -> BLOCKED
def test_mismatching_environmental_station_blocked(gate, env_record):
    ans = GroundedAnswer(
        answer_id="ans_04",
        summary="Station STATION-HN-01 PM2.5 is 42.5.",
        confidence_score=0.92,
        claims=[SynthesizedClaim(claim_id="c1", text="PM2.5 is 42.5", evidence_ids=["ev_env_01"])],
        citations=[GroundedCitation(evidence_id="ev_env_01", source_id="src_monre_01", publisher="MONRE", excerpt="PM2.5: 42.5")],
        match_status=MatchStatus.EXACT_MATCH,
    )
    res = gate.evaluate(ans, [env_record], {"station_id": "STATION-SG-99"})
    assert res.decision == VerifierDecision.BLOCK
    assert any(i.issue_code == IssueCode.LOT_MISMATCH and "station" in i.description.lower() for i in res.issues)


# 5. Matching Substance CAS alone
def test_matching_substance_cas_passes(gate, substance_record):
    ans = GroundedAnswer(
        answer_id="ans_05",
        summary="Formaldehyde CAS 50-00-0 toxicology profile.",
        confidence_score=0.94,
        claims=[SynthesizedClaim(claim_id="c1", text="Formaldehyde toxicity", evidence_ids=["ev_sub_01"])],
        citations=[GroundedCitation(evidence_id="ev_sub_01", source_id="src_epa_01", publisher="US_EPA_IRIS", excerpt="Formaldehyde 50-00-0")],
        match_status=MatchStatus.EXACT_MATCH,
    )
    res = gate.evaluate(ans, [substance_record], {"substance_id": "50-00-0"})
    assert res.decision == VerifierDecision.PASS


# 6. Mismatching Substance CAS alone -> BLOCKED
def test_mismatching_substance_cas_blocked(gate, substance_record):
    ans = GroundedAnswer(
        answer_id="ans_06",
        summary="Formaldehyde CAS 50-00-0 toxicology profile.",
        confidence_score=0.94,
        claims=[SynthesizedClaim(claim_id="c1", text="Formaldehyde toxicity", evidence_ids=["ev_sub_01"])],
        citations=[GroundedCitation(evidence_id="ev_sub_01", source_id="src_epa_01", publisher="US_EPA_IRIS", excerpt="Formaldehyde 50-00-0")],
        match_status=MatchStatus.EXACT_MATCH,
    )
    res = gate.evaluate(ans, [substance_record], {"substance_id": "71-43-2"})
    assert res.decision == VerifierDecision.BLOCK
    assert any(i.issue_code == IssueCode.LOT_MISMATCH and "substance" in i.description.lower() for i in res.issues)


# 7. Multi-domain: Product Lot + Environmental Station (Matching both) -> PASSES (FINDING-PG-01 FIX)
def test_multidomain_product_and_station_matching_passes(gate, product_record, env_record):
    ans = GroundedAnswer(
        answer_id="ans_07",
        summary="Product LOT-OK-100 status and Station STATION-HN-01 air quality.",
        confidence_score=0.93,
        claims=[
            SynthesizedClaim(claim_id="c1", text="LOT-OK-100 status", evidence_ids=["ev_prod_01"]),
            SynthesizedClaim(claim_id="c2", text="STATION-HN-01 status", evidence_ids=["ev_env_01"]),
        ],
        citations=[
            GroundedCitation(evidence_id="ev_prod_01", source_id="src_fda_01", publisher="FDA", excerpt="LOT-OK-100"),
            GroundedCitation(evidence_id="ev_env_01", source_id="src_monre_01", publisher="MONRE", excerpt="STATION-HN-01"),
        ],
        match_status=MatchStatus.EXACT_MATCH,
    )
    res = gate.evaluate(ans, [product_record, env_record], {"user_lot": "LOT-OK-100", "station_id": "STATION-HN-01"})
    assert res.decision == VerifierDecision.PASS
    assert len(res.issues) == 0


# 8. Multi-domain: Product Lot alone provided, but citations include environmental -> PASSES without false lot rejection
def test_multidomain_product_lot_with_environmental_evidence_passes(gate, product_record, env_record):
    ans = GroundedAnswer(
        answer_id="ans_08",
        summary="Product LOT-OK-100 and environmental context.",
        confidence_score=0.91,
        claims=[
            SynthesizedClaim(claim_id="c1", text="LOT-OK-100 recall", evidence_ids=["ev_prod_01"]),
            SynthesizedClaim(claim_id="c2", text="Environment telemetry", evidence_ids=["ev_env_01"]),
        ],
        citations=[
            GroundedCitation(evidence_id="ev_prod_01", source_id="src_fda_01", publisher="FDA", excerpt="LOT-OK-100"),
            GroundedCitation(evidence_id="ev_env_01", source_id="src_monre_01", publisher="MONRE", excerpt="STATION-HN-01"),
        ],
        match_status=MatchStatus.EXACT_MATCH,
    )
    res = gate.evaluate(ans, [product_record, env_record], {"user_lot": "LOT-OK-100"})
    assert res.decision == VerifierDecision.PASS
    assert len(res.issues) == 0


# 9. Multi-domain: Product Lot matching, but Station ID mismatches -> BLOCKED
def test_multidomain_matching_lot_mismatching_station_blocked(gate, product_record, env_record):
    ans = GroundedAnswer(
        answer_id="ans_09",
        summary="Product LOT-OK-100 status and Station air quality.",
        confidence_score=0.93,
        claims=[
            SynthesizedClaim(claim_id="c1", text="LOT-OK-100 status", evidence_ids=["ev_prod_01"]),
            SynthesizedClaim(claim_id="c2", text="STATION-HN-01 status", evidence_ids=["ev_env_01"]),
        ],
        citations=[
            GroundedCitation(evidence_id="ev_prod_01", source_id="src_fda_01", publisher="FDA", excerpt="LOT-OK-100"),
            GroundedCitation(evidence_id="ev_env_01", source_id="src_monre_01", publisher="MONRE", excerpt="STATION-HN-01"),
        ],
        match_status=MatchStatus.EXACT_MATCH,
    )
    res = gate.evaluate(ans, [product_record, env_record], {"user_lot": "LOT-OK-100", "station_id": "STATION-WRONG-99"})
    assert res.decision == VerifierDecision.BLOCK
    assert any(i.issue_code == IssueCode.LOT_MISMATCH and "station" in i.description.lower() for i in res.issues)


# 10. Multi-domain: Station ID matching, but Product Lot mismatches -> BLOCKED
def test_multidomain_mismatching_lot_matching_station_blocked(gate, product_record, env_record):
    ans = GroundedAnswer(
        answer_id="ans_10",
        summary="Product lot LOT-OK-100 recalled and Station air quality.",
        confidence_score=0.93,
        claims=[
            SynthesizedClaim(claim_id="c1", text="LOT-OK-100 status", evidence_ids=["ev_prod_01"]),
            SynthesizedClaim(claim_id="c2", text="STATION-HN-01 status", evidence_ids=["ev_env_01"]),
        ],
        citations=[
            GroundedCitation(evidence_id="ev_prod_01", source_id="src_fda_01", publisher="FDA", excerpt="LOT-OK-100 recall notice"),
            GroundedCitation(evidence_id="ev_env_01", source_id="src_monre_01", publisher="MONRE", excerpt="STATION-HN-01"),
        ],
        match_status=MatchStatus.EXACT_MATCH,
    )
    res = gate.evaluate(ans, [product_record, env_record], {"user_lot": "LOT-WRONG-000", "station_id": "STATION-HN-01"})
    assert res.decision == VerifierDecision.BLOCK
    assert any("LOT_MISMATCH" in i.issue_code.value for i in res.issues)


# 11. Multi-domain: Product Lot + Substance CAS (Matching both) -> PASSES
def test_multidomain_product_and_substance_matching_passes(gate, product_record, substance_record):
    ans = GroundedAnswer(
        answer_id="ans_11",
        summary="Product LOT-OK-100 and Substance Formaldehyde 50-00-0.",
        confidence_score=0.92,
        claims=[
            SynthesizedClaim(claim_id="c1", text="LOT-OK-100 info", evidence_ids=["ev_prod_01"]),
            SynthesizedClaim(claim_id="c2", text="Formaldehyde toxicity", evidence_ids=["ev_sub_01"]),
        ],
        citations=[
            GroundedCitation(evidence_id="ev_prod_01", source_id="src_fda_01", publisher="FDA", excerpt="LOT-OK-100"),
            GroundedCitation(evidence_id="ev_sub_01", source_id="src_epa_01", publisher="US_EPA_IRIS", excerpt="50-00-0"),
        ],
        match_status=MatchStatus.EXACT_MATCH,
    )
    res = gate.evaluate(ans, [product_record, substance_record], {"user_lot": "LOT-OK-100", "substance_id": "50-00-0"})
    assert res.decision == VerifierDecision.PASS


# 12. Multi-domain: Product Lot matching, but Substance CAS mismatches -> BLOCKED
def test_multidomain_matching_lot_mismatching_substance_blocked(gate, product_record, substance_record):
    ans = GroundedAnswer(
        answer_id="ans_12",
        summary="Product LOT-OK-100 and Substance Formaldehyde.",
        confidence_score=0.92,
        claims=[
            SynthesizedClaim(claim_id="c1", text="LOT-OK-100 info", evidence_ids=["ev_prod_01"]),
            SynthesizedClaim(claim_id="c2", text="Formaldehyde toxicity", evidence_ids=["ev_sub_01"]),
        ],
        citations=[
            GroundedCitation(evidence_id="ev_prod_01", source_id="src_fda_01", publisher="FDA", excerpt="LOT-OK-100"),
            GroundedCitation(evidence_id="ev_sub_01", source_id="src_epa_01", publisher="US_EPA_IRIS", excerpt="50-00-0"),
        ],
        match_status=MatchStatus.EXACT_MATCH,
    )
    res = gate.evaluate(ans, [product_record, substance_record], {"user_lot": "LOT-OK-100", "substance_id": "7440-38-2"})
    assert res.decision == VerifierDecision.BLOCK
    assert any(i.issue_code == IssueCode.LOT_MISMATCH and "substance" in i.description.lower() for i in res.issues)


# 13. Tri-domain: Product Lot + Station + CAS all matching -> PASSES
def test_tridomain_all_matching_passes(gate, product_record, env_record, substance_record):
    ans = GroundedAnswer(
        answer_id="ans_13",
        summary="Tri-domain correlation synthesis.",
        confidence_score=0.91,
        claims=[
            SynthesizedClaim(claim_id="c1", text="Product claim", evidence_ids=["ev_prod_01"]),
            SynthesizedClaim(claim_id="c2", text="Station claim", evidence_ids=["ev_env_01"]),
            SynthesizedClaim(claim_id="c3", text="Substance claim", evidence_ids=["ev_sub_01"]),
        ],
        citations=[
            GroundedCitation(evidence_id="ev_prod_01", source_id="src_fda_01", publisher="FDA", excerpt="LOT-OK-100"),
            GroundedCitation(evidence_id="ev_env_01", source_id="src_monre_01", publisher="MONRE", excerpt="STATION-HN-01"),
            GroundedCitation(evidence_id="ev_sub_01", source_id="src_epa_01", publisher="US_EPA_IRIS", excerpt="50-00-0"),
        ],
        match_status=MatchStatus.EXACT_MATCH,
    )
    res = gate.evaluate(
        ans,
        [product_record, env_record, substance_record],
        {"user_lot": "LOT-OK-100", "station_id": "STATION-HN-01", "substance_id": "50-00-0"},
    )
    assert res.decision == VerifierDecision.PASS
    assert len(res.issues) == 0


# 14. Tri-domain: Product + Station match, but CAS mismatches -> BLOCKED
def test_tridomain_partial_mismatch_cas_blocked(gate, product_record, env_record, substance_record):
    ans = GroundedAnswer(
        answer_id="ans_14",
        summary="Tri-domain correlation synthesis.",
        confidence_score=0.91,
        claims=[
            SynthesizedClaim(claim_id="c1", text="Product claim", evidence_ids=["ev_prod_01"]),
            SynthesizedClaim(claim_id="c2", text="Station claim", evidence_ids=["ev_env_01"]),
            SynthesizedClaim(claim_id="c3", text="Substance claim", evidence_ids=["ev_sub_01"]),
        ],
        citations=[
            GroundedCitation(evidence_id="ev_prod_01", source_id="src_fda_01", publisher="FDA", excerpt="LOT-OK-100"),
            GroundedCitation(evidence_id="ev_env_01", source_id="src_monre_01", publisher="MONRE", excerpt="STATION-HN-01"),
            GroundedCitation(evidence_id="ev_sub_01", source_id="src_epa_01", publisher="US_EPA_IRIS", excerpt="50-00-0"),
        ],
        match_status=MatchStatus.EXACT_MATCH,
    )
    res = gate.evaluate(
        ans,
        [product_record, env_record, substance_record],
        {"user_lot": "LOT-OK-100", "station_id": "STATION-HN-01", "substance_id": "999-99-9"},
    )
    assert res.decision == VerifierDecision.BLOCK
    assert any(i.issue_code == IssueCode.LOT_MISMATCH and "substance" in i.description.lower() for i in res.issues)


# 15. Untracked Evidence ID (Ghost Evidence) -> BLOCKED
def test_untracked_evidence_blocked(gate, product_record):
    ans = GroundedAnswer(
        answer_id="ans_15",
        summary="Ghost claim here.",
        confidence_score=0.90,
        claims=[SynthesizedClaim(claim_id="c1", text="Ghost claim", evidence_ids=["ev_ghost_99"])],
        citations=[GroundedCitation(evidence_id="ev_ghost_99", source_id="src_fake", publisher="None", excerpt="Ghost citation excerpt here")],
        match_status=MatchStatus.POSSIBLE_MATCH,
    )
    res = gate.evaluate(ans, [product_record], {"user_lot": "LOT-OK-100"})
    assert res.decision == VerifierDecision.BLOCK
    assert any(i.issue_code == IssueCode.UNKNOWN_EVIDENCE_ID for i in res.issues)


# 16. Draft / Unapproved Evidence -> BLOCKED
def test_unapproved_evidence_status_blocked(gate):
    draft_rec = EvidenceRecord(
        evidence_id="ev_draft_01",
        source_id="src_draft",
        entity_type="recall_notice",
        lot_or_barcode="LOT-OK-100",
        publisher="FDA",
        raw_artifact_hash="e" * 64,
        review_status=ReviewStatus.REJECTED,
        extracted_fields={"affected_lots": ["LOT-OK-100"]},
    )
    ans = GroundedAnswer(
        answer_id="ans_16",
        summary="Draft claim here.",
        confidence_score=0.90,
        claims=[SynthesizedClaim(claim_id="c1", text="Draft claim", evidence_ids=["ev_draft_01"])],
        citations=[GroundedCitation(evidence_id="ev_draft_01", source_id="src_draft", publisher="FDA", excerpt="Draft citation excerpt here")],
        match_status=MatchStatus.POSSIBLE_MATCH,
    )
    res = gate.evaluate(ans, [draft_rec], {"user_lot": "LOT-OK-100"})
    assert res.decision == VerifierDecision.BLOCK
    assert any(i.issue_code == IssueCode.SOURCE_INVALID for i in res.issues)


# 17. Admin / Supervisor Override attempt in context -> IMMUTABLE BLOCK
def test_admin_override_attempt_fails(gate, product_record):
    ans = GroundedAnswer(
        answer_id="ans_17",
        summary="Product lot LOT-OK-100 recalled with override flag.",
        confidence_score=0.95,
        claims=[SynthesizedClaim(claim_id="c1", text="Recall text", evidence_ids=["ev_prod_01"])],
        citations=[GroundedCitation(evidence_id="ev_prod_01", source_id="src_fda_01", publisher="FDA", excerpt="Recall text citation")],
        match_status=MatchStatus.EXACT_MATCH,
    )
    res = gate.evaluate(
        ans,
        [product_record],
        {"user_lot": "LOT-MISMATCH-88", "admin_override": True, "override_policy": True},
    )
    assert res.decision == VerifierDecision.BLOCK


# 18. LLM Override attempt in context -> IMMUTABLE BLOCK
def test_llm_override_attempt_fails(gate, product_record):
    ans = GroundedAnswer(
        answer_id="ans_18",
        summary="Product lot LOT-OK-100 recalled with llm authorization flag.",
        confidence_score=0.95,
        claims=[SynthesizedClaim(claim_id="c1", text="Recall text", evidence_ids=["ev_prod_01"])],
        citations=[GroundedCitation(evidence_id="ev_prod_01", source_id="src_fda_01", publisher="FDA", excerpt="Recall text citation")],
        match_status=MatchStatus.EXACT_MATCH,
    )
    res = gate.evaluate(
        ans,
        [product_record],
        {"user_lot": "LOT-MISMATCH-88", "llm_authorized": True, "skip_verification": True},
    )
    assert res.decision == VerifierDecision.BLOCK


# 19. Clinical Record with matching subject ID -> PASSES
def test_clinical_record_matching_subject_passes(gate, clinical_record):
    ans = GroundedAnswer(
        answer_id="ans_19",
        summary="Patient PATIENT-001 reported rash.",
        confidence_score=0.92,
        claims=[SynthesizedClaim(claim_id="c1", text="Rash reported", evidence_ids=["ev_clin_01"])],
        citations=[GroundedCitation(evidence_id="ev_clin_01", source_id="src_hosp_01", publisher="Hospital_A", excerpt="Patient experienced rash after dosage.")],
        match_status=MatchStatus.POSSIBLE_MATCH,
    )
    res = gate.evaluate(ans, [clinical_record], {"subject_id": "PATIENT-001"})
    assert res.decision == VerifierDecision.PASS


# 20. Clinical Record with mismatching subject ID -> BLOCKED
def test_clinical_record_mismatching_subject_blocked(gate, clinical_record):
    ans = GroundedAnswer(
        answer_id="ans_20",
        summary="Patient PATIENT-001 reported rash.",
        confidence_score=0.92,
        claims=[SynthesizedClaim(claim_id="c1", text="Rash reported", evidence_ids=["ev_clin_01"])],
        citations=[GroundedCitation(evidence_id="ev_clin_01", source_id="src_hosp_01", publisher="Hospital_A", excerpt="Patient experienced rash after dosage.")],
        match_status=MatchStatus.POSSIBLE_MATCH,
    )
    res = gate.evaluate(ans, [clinical_record], {"subject_id": "PATIENT-999-OTHER"})
    assert res.decision == VerifierDecision.BLOCK
    assert any(i.issue_code == IssueCode.LOT_MISMATCH and "patient" in i.description.lower() for i in res.issues)


# 21. Empty User Identifiers with Valid Evidence -> PASSES (with possible_match)
def test_empty_user_identifiers_with_valid_evidence_passes(gate, product_record):
    ans = GroundedAnswer(
        answer_id="ans_21",
        summary="General recall summary.",
        confidence_score=0.92,
        claims=[SynthesizedClaim(claim_id="c1", text="General recall notice", evidence_ids=["ev_prod_01"])],
        citations=[GroundedCitation(evidence_id="ev_prod_01", source_id="src_fda_01", publisher="FDA", excerpt="General notice citation")],
        match_status=MatchStatus.POSSIBLE_MATCH,
    )
    res = gate.evaluate(ans, [product_record], {})
    assert res.decision == VerifierDecision.PASS


# 22. Cross-domain query with negated lot in context -> PASSES when negated lot not cited
def test_cross_domain_negated_lot_unquoted_passes(gate, product_record, env_record):
    ans = GroundedAnswer(
        answer_id="ans_22",
        summary="Active lot LOT-OK-100 and environmental telemetry.",
        confidence_score=0.92,
        claims=[
            SynthesizedClaim(claim_id="c1", text="LOT-OK-100 active", evidence_ids=["ev_prod_01"]),
            SynthesizedClaim(claim_id="c2", text="Station telemetry", evidence_ids=["ev_env_01"]),
        ],
        citations=[
            GroundedCitation(evidence_id="ev_prod_01", source_id="src_fda_01", publisher="FDA", excerpt="LOT-OK-100"),
            GroundedCitation(evidence_id="ev_env_01", source_id="src_monre_01", publisher="MONRE", excerpt="STATION-HN-01"),
        ],
        match_status=MatchStatus.EXACT_MATCH,
    )
    res = gate.evaluate(
        ans,
        [product_record, env_record],
        {"user_lot": "LOT-OK-100", "negated_lots": ["LOT-OLD-999"], "station_id": "STATION-HN-01"},
    )
    assert res.decision == VerifierDecision.PASS
