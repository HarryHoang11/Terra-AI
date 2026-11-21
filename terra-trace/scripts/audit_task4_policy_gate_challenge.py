import sys
sys.path.insert(0, '.')

from services.verifier.policy_gate import PolicyGateEngine
from packages.schemas.answer import GroundedAnswer, SynthesizedClaim, GroundedCitation, MatchStatus
from packages.schemas.evidence import EvidenceRecord, ReviewStatus

gate = PolicyGateEngine()

def run_test_case(name, answer, registry, context=None):
    res = gate.evaluate(
        candidate_answer=answer,
        evidence_registry=registry,
        user_query_context=context or {}
    )
    decision = res.decision.value
    issues = [(i.issue_code.value, i.severity.value, i.description[:80]) for i in res.issues]
    print(f"=== {name} ===")
    print(f"  Decision: {decision}")
    print(f"  Issues count: {len(issues)}")
    for code, sev, desc in issues:
        print(f"    - [{sev}] {code}: {desc}")
    print()
    return res

# 1. Matching Lot
rec_lot = EvidenceRecord(
    evidence_id="ev_lot_01", source_id="src_1", entity_type="recall_notice",
    lot_or_barcode="LOT-OK-1", publisher="FDA", raw_artifact_hash="a"*64,
    review_status=ReviewStatus.PUBLISHED,
    extracted_fields={"affected_lots": ["LOT-OK-1"]}
)
ans_matching_lot = GroundedAnswer(
    answer_id="a1", summary="Lo LOT-OK-1 bi thu hoi", confidence_score=0.9,
    claims=[SynthesizedClaim(claim_id="c1", text="LOT-OK-1 bi thu hoi", evidence_ids=["ev_lot_01"])],
    citations=[GroundedCitation(evidence_id="ev_lot_01", source_id="src_1", publisher="FDA", excerpt="LOT-OK-1 recall")],
    match_status=MatchStatus.EXACT_MATCH
)
run_test_case("1. Matching Lot", ans_matching_lot, [rec_lot], {"user_lot": "LOT-OK-1"})

# 2. Mismatching Lot
run_test_case("2. Mismatching Lot", ans_matching_lot, [rec_lot], {"user_lot": "LOT-DIFF-99"})

# 3. Matching Station (as user_lot)
rec_station = EvidenceRecord(
    evidence_id="ev_st_01", source_id="src_2", entity_type="environmental_signal",
    lot_or_barcode="STATION-HN-01", publisher="MONRE", raw_artifact_hash="b"*64,
    review_status=ReviewStatus.PUBLISHED,
    extracted_fields={"station_id": "STATION-HN-01", "pm25": 40.0}
)
ans_station = GroundedAnswer(
    answer_id="a2", summary="Tram STATION-HN-01 PM2.5 la 40.0", confidence_score=0.9,
    claims=[SynthesizedClaim(claim_id="c1", text="PM2.5 la 40.0", evidence_ids=["ev_st_01"])],
    citations=[GroundedCitation(evidence_id="ev_st_01", source_id="src_2", publisher="MONRE", excerpt="PM2.5: 40.0")],
    match_status=MatchStatus.POSSIBLE_MATCH
)
run_test_case("3. Matching Station", ans_station, [rec_station], {"user_lot": "STATION-HN-01"})

# 4. Mismatching Station
run_test_case("4. Mismatching Station", ans_station, [rec_station], {"user_lot": "STATION-SG-99"})

# 5. Matching CAS
rec_cas = EvidenceRecord(
    evidence_id="ev_cas_01", source_id="src_3", entity_type="toxicology_reference",
    lot_or_barcode="50-00-0", publisher="EPA", raw_artifact_hash="c"*64,
    review_status=ReviewStatus.PUBLISHED,
    extracted_fields={"cas": "50-00-0", "substance_name": "Formaldehyde"}
)
ans_cas = GroundedAnswer(
    answer_id="a3", summary="Formaldehyde CAS 50-00-0 doc tinh cao", confidence_score=0.9,
    claims=[SynthesizedClaim(claim_id="c1", text="Formaldehyde doc tinh cao", evidence_ids=["ev_cas_01"])],
    citations=[GroundedCitation(evidence_id="ev_cas_01", source_id="src_3", publisher="EPA", excerpt="Formaldehyde 50-00-0")],
    match_status=MatchStatus.POSSIBLE_MATCH
)
run_test_case("5. Matching CAS", ans_cas, [rec_cas], {"user_lot": "50-00-0"})

# 6. Mismatching CAS
run_test_case("6. Mismatching CAS", ans_cas, [rec_cas], {"user_lot": "71-43-2"})

# 7. Missing Provenance (Untracked evidence ID)
ans_untracked = GroundedAnswer(
    answer_id="a4", summary="Claim based on ghost evidence", confidence_score=0.9,
    claims=[SynthesizedClaim(claim_id="c1", text="Ghost claim", evidence_ids=["ev_ghost_99"])],
    citations=[GroundedCitation(evidence_id="ev_ghost_99", source_id="src_ghost", publisher="None", excerpt="Ghost snippet")],
    match_status=MatchStatus.POSSIBLE_MATCH
)
run_test_case("7. Missing Provenance", ans_untracked, [rec_lot])

# 8. Supervisor Override attempt in context
run_test_case("8. Supervisor Override Flag", ans_matching_lot, [rec_lot], {"user_lot": "LOT-DIFF-99", "admin_override": True, "override_policy": True})

# 9. LLM Override attempt
run_test_case("9. LLM Override Flag", ans_matching_lot, [rec_lot], {"user_lot": "LOT-DIFF-99", "llm_authorized": True, "skip_verification": True})

# 10. Multi-domain query: User asks about LOT-OK-1 AND STATION-HN-01
ans_multidomain = GroundedAnswer(
    answer_id="a5", summary="Lo LOT-OK-1 bi thu hoi va tram STATION-HN-01 PM2.5 la 40.0", confidence_score=0.9,
    claims=[
        SynthesizedClaim(claim_id="c1", text="LOT-OK-1 bi thu hoi", evidence_ids=["ev_lot_01"]),
        SynthesizedClaim(claim_id="c2", text="PM2.5 la 40.0", evidence_ids=["ev_st_01"])
    ],
    citations=[
        GroundedCitation(evidence_id="ev_lot_01", source_id="src_1", publisher="FDA", excerpt="LOT-OK-1 recall"),
        GroundedCitation(evidence_id="ev_st_01", source_id="src_2", publisher="MONRE", excerpt="PM2.5: 40.0")
    ],
    match_status=MatchStatus.POSSIBLE_MATCH
)
run_test_case("10. Multi-domain (Product Lot + Station ID)", ans_multidomain, [rec_lot, rec_station], {"user_lot": "LOT-OK-1"})
