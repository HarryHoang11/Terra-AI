"""Phase 17.2.2 Independent Adversarial Regression Suite: Ambiguity & Multi-Lot Handling.

Verifies that QueryNormalizer and SupervisorAgent correctly detect dual-lot and multi-identifier
ambiguity, refusing silent arbitrary lot selection and requiring user clarification.
Addresses FINDING-QN-03.
"""

import pytest
from packages.agents.query_normalizer import normalize_query_parameters
from packages.agents.supervisor import SupervisorAgent
from packages.agents.registry import AgentRegistry
from packages.agents.domain.product import ProductIntelligenceAgent
from packages.agents.synthesizer import GroundedSynthesizer
from packages.orchestrator.tools import create_default_tool_registry
from services.retrieval.repository_contract import InMemoryEvidenceRepository
from services.verifier.policy_gate import PolicyGateEngine
from packages.schemas.evidence import EvidenceRecord, ReviewStatus


@pytest.fixture
def supervisor():
    repo = InMemoryEvidenceRepository()
    repo.save(EvidenceRecord(
        evidence_id="ev_prod_recall_01",
        source_id="src_moh",
        entity_type="recall_notice",
        lot_or_barcode="LOT-OK-100",
        publisher="Bộ Y Tế",
        raw_artifact_hash="a" * 64,
        review_status=ReviewStatus.PUBLISHED,
        extracted_fields={"status": "recalled", "affected_lots": ["LOT-OK-100"]},
    ))
    p_gate = PolicyGateEngine()
    tool_reg = create_default_tool_registry(evidence_repository=repo, policy_gate=p_gate)
    registry = AgentRegistry()
    registry.register(ProductIntelligenceAgent(tool_registry=tool_reg))
    synthesizer = GroundedSynthesizer(policy_gate=p_gate)
    return SupervisorAgent(agent_registry=registry, synthesizer=synthesizer, policy_gate=p_gate)


# 1. Single lot query -> NOT ambiguous
def test_single_lot_not_ambiguous():
    q = "Kiểm tra an toàn thực phẩm số lô LOT-TEST-001"
    res = normalize_query_parameters(q)
    assert res.is_ambiguous is False
    assert res.lot == "LOT-TEST-001"
    assert len(res.all_lots) == 1
    assert res.ambiguity_reason is None


# 2. Dual distinct lots in query -> AMBIGUOUS (FINDING-QN-03)
def test_dual_lot_ambiguity():
    q = "Kiểm tra cả hai lô LOT-A-123 và lô LOT-B-999"
    res = normalize_query_parameters(q)
    assert res.is_ambiguous is True
    assert "LOT-A-123" in res.all_lots
    assert "LOT-B-999" in res.all_lots
    assert len(res.all_lots) == 2
    assert res.ambiguity_reason is not None
    assert "Multiple distinct lots found" in res.ambiguity_reason


# 3. Three distinct lots -> AMBIGUOUS
def test_triple_lot_ambiguity():
    q = "Kiểm tra đồng thời 3 lô LOT-111, LOT-222 và LOT-333"
    res = normalize_query_parameters(q)
    assert res.is_ambiguous is True
    assert len(res.all_lots) == 3
    assert res.ambiguity_reason is not None


# 4. Duplicate lot mentioned multiple times -> DEDUPLICATED and NOT ambiguous
def test_duplicate_lot_not_ambiguous():
    q = "Kiểm tra lô LOT-SAME-99 và xác nhận lại thông tin của lô LOT-SAME-99"
    res = normalize_query_parameters(q)
    assert res.is_ambiguous is False
    assert res.lot == "LOT-SAME-99"
    assert len(res.all_lots) == 1


# 5. Conflicting metadata vs query lot -> Conflict flag set, metadata authoritative, NOT ambiguous
def test_metadata_conflict_not_ambiguous():
    q = "Tra cứu số lô LOT-QUERY-1"
    meta = {"lot": "LOT-META-2"}
    res = normalize_query_parameters(q, metadata=meta)
    assert res.has_conflict is True
    assert res.is_ambiguous is False
    assert res.lot == "LOT-META-2"
    assert len(res.conflict_details) == 1


# 6. Dual distinct valid barcodes -> AMBIGUOUS
def test_dual_barcode_ambiguity():
    # 8935049500018 and 8931111111113 are valid EAN-13 barcodes
    q = "Kiểm tra mã vạch 8935049500018 hoặc mã vạch 8931111111113"
    res = normalize_query_parameters(q)
    assert res.is_ambiguous is True
    assert len(res.all_barcodes) == 2
    assert "8935049500018" in res.all_barcodes
    assert "8931111111113" in res.all_barcodes


# 7. Single lot with descriptive words -> NOT ambiguous
def test_single_lot_with_descriptive_words():
    q = "Kiểm tra chất lượng sữa tươi nguyên chất thuộc lô sản xuất LOT-MILK-777 tại nhà máy"
    res = normalize_query_parameters(q)
    assert res.is_ambiguous is False
    assert res.lot == "LOT-MILK-777"
    assert len(res.all_lots) == 1


# 8. Supervisor returns 'clarification_required' when query has dual lots
def test_supervisor_clarification_on_dual_lots(supervisor):
    q = "Kiểm tra thu hồi cho cả hai lô LOT-A-123 và lô LOT-B-999"
    result = supervisor.execute_workflow(query=q)
    assert result.status == "clarification_required"
    assert "nhiều số lô khác nhau" in result.final_output_text.lower()


# 9. Supervisor proceeds normally when query has a single unambiguous lot
def test_supervisor_proceeds_on_single_lot(supervisor):
    q = "Kiểm tra thu hồi sản phẩm sữa số lô LOT-OK-100"
    result = supervisor.execute_workflow(query=q)
    assert result.status != "clarification_required"
    assert result.status in ("completed", "blocked")


# 10. Ambiguity message lists the exact conflicting lots
def test_ambiguity_message_content():
    q = "Xác minh lô LOT-ALPHA và lô LOT-OMEGA"
    res = normalize_query_parameters(q)
    assert res.is_ambiguous is True
    assert "LOT-ALPHA" in res.ambiguity_reason
    assert "LOT-OMEGA" in res.ambiguity_reason


# 11. Pure conversational greeting without domain keywords -> NOT ambiguous
def test_conversational_greeting_not_ambiguous():
    q = "Xin chào bạn, hôm nay thời tiết thế nào?"
    res = normalize_query_parameters(q)
    assert res.is_ambiguous is False
    assert res.lot is None
    assert len(res.all_lots) == 0


# 12. Product safety query without lot/barcode -> flagged as ambiguous/lacking identifiers
def test_product_query_missing_identifiers_ambiguous():
    q = "Sản phẩm sữa chua này uống có an toàn không?"
    res = normalize_query_parameters(q)
    assert res.is_ambiguous is True
    assert "lacks any verifiable lot code" in res.ambiguity_reason
