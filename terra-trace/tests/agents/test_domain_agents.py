"""Unit & Integration Tests for the Four Domain Agents (Phase 16)."""

import pytest
import base64

from packages.agents.context import AgentExecutionContext
from packages.agents.domain.environmental import EnvironmentalIntelligenceAgent
from packages.agents.domain.product import ProductIntelligenceAgent
from packages.agents.domain.substance import SubstanceIntelligenceAgent
from packages.agents.domain.synthetic_clinical import SyntheticClinicalIntelligenceAgent
from packages.agents.exceptions import AgentSecurityError
from packages.agents.models import AgentLifecycleStatus, AgentTask
from packages.orchestrator.tools import create_default_tool_registry
from packages.schemas.domain import DomainID
from packages.schemas.evidence import EvidenceRecord, ReviewStatus
from services.retrieval.repository_contract import InMemoryEvidenceRepository
from services.vision.extraction import MockOCREngine


@pytest.fixture
def seeded_repository():
    repo = InMemoryEvidenceRepository()
    # Product Evidence
    repo.save(EvidenceRecord(
        evidence_id="ev_prod_recall_88",
        source_id="src_moh",
        entity_type="recall_notice",
        lot_or_barcode="LOT-RECALL-88",
        publisher="Bộ Y Tế",
        raw_artifact_hash="a" * 64,
        review_status=ReviewStatus.PUBLISHED,
        extracted_fields={"status": "recalled", "affected_lots": ["LOT-RECALL-88"], "product_name": "Sữa bột trẻ em"},
    ))
    # Environmental Evidence
    repo.save(EvidenceRecord(
        evidence_id="ev_env_dn_01",
        source_id="src_mon_dn",
        entity_type="environmental_signal",
        lot_or_barcode="STATION-DN-01",
        publisher="Sở TN&MT Đà Nẵng",
        raw_artifact_hash="b" * 64,
        review_status=ReviewStatus.PUBLISHED,
        extracted_fields={"pm2_5": 78.5, "pm10": 120.0, "title": "Trạm quan trắc Hải Châu"},
    ))
    # Substance Evidence
    repo.save(EvidenceRecord(
        evidence_id="ev_sub_lead_01",
        source_id="src_epa",
        entity_type="substance_benchmark",
        lot_or_barcode="7439-92-1",
        publisher="US EPA",
        raw_artifact_hash="c" * 64,
        review_status=ReviewStatus.PUBLISHED,
        extracted_fields={"substance_id": "sub_lead", "cas": "7439-92-1", "title": "Lead Reference Benchmark"},
    ))
    return repo


@pytest.fixture
def shared_tool_registry(seeded_repository):
    mock_ocr = MockOCREngine(default_response="SO LO: LOT-RECALL-88\nHSD: 2027-12-31\nBARCODE: 8931234567890")
    return create_default_tool_registry(evidence_repository=seeded_repository, ocr_engine=mock_ocr)


# ============================================================================
# 1. Product Intelligence Agent Tests
# ============================================================================

def test_product_agent_recalled_lot_lookup(shared_tool_registry):
    agent = ProductIntelligenceAgent(tool_registry=shared_tool_registry)
    task = AgentTask(
        goal="Check recall for LOT-RECALL-88",
        domain=DomainID.PRODUCT,
        parameters={"lot_or_barcode": "LOT-RECALL-88"},
    )
    ctx = AgentExecutionContext()
    resp = agent.execute(task, ctx)

    assert resp.status == AgentLifecycleStatus.COMPLETED
    assert resp.domain == DomainID.PRODUCT
    assert len(resp.findings) > 0
    assert any("recall" in f.summary.lower() for f in resp.findings)
    assert any(ev.evidence_id == "ev_prod_recall_88" for ev in resp.evidence_references)


def test_product_agent_clean_lot_lookup(shared_tool_registry):
    agent = ProductIntelligenceAgent(tool_registry=shared_tool_registry)
    task = AgentTask(
        goal="Check recall for non-existent lot",
        domain=DomainID.PRODUCT,
        parameters={"lot_or_barcode": "LOT-CLEAN-99999"},
    )
    ctx = AgentExecutionContext()
    resp = agent.execute(task, ctx)

    assert resp.status == AgentLifecycleStatus.COMPLETED
    assert any("no recall notices" in f.summary.lower() for f in resp.findings)
    # Verification rule: must disclose absence limitation
    assert any("does not certify" in lim.lower() for f in resp.findings for lim in f.limitations)


def test_product_agent_ocr_packaging_inspection(shared_tool_registry):
    agent = ProductIntelligenceAgent(tool_registry=shared_tool_registry)
    dummy_png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 80
    b64_img = base64.b64encode(dummy_png).decode("utf-8")

    task = AgentTask(
        goal="Scan packaging label",
        domain=DomainID.PRODUCT,
        parameters={"image_bytes_base64": b64_img},
    )
    ctx = AgentExecutionContext()
    resp = agent.execute(task, ctx)

    assert resp.status == AgentLifecycleStatus.COMPLETED
    assert any("ocr" in f.summary.lower() for f in resp.findings)


# ============================================================================
# 2. Environmental Intelligence Agent Tests
# ============================================================================

def test_environmental_agent_exceedance_detection(shared_tool_registry):
    agent = EnvironmentalIntelligenceAgent(tool_registry=shared_tool_registry)
    task = AgentTask(
        goal="Assess air quality in Da Nang",
        domain=DomainID.ENVIRONMENT,
        parameters={"station_id": "STATION-DN-01"},
    )
    ctx = AgentExecutionContext()
    resp = agent.execute(task, ctx)

    assert resp.status == AgentLifecycleStatus.COMPLETED
    assert resp.domain == DomainID.ENVIRONMENT
    # PM2.5 = 78.5 exceeds limit 50.0
    assert any("exceed" in f.summary.lower() for f in resp.findings)
    assert len(resp.warnings) > 0


def test_environmental_agent_missing_station(shared_tool_registry):
    agent = EnvironmentalIntelligenceAgent(tool_registry=shared_tool_registry)
    task = AgentTask(
        goal="Assess non-existent station",
        domain=DomainID.ENVIRONMENT,
        parameters={"station_id": "STATION-UNKNOWN"},
    )
    ctx = AgentExecutionContext()
    resp = agent.execute(task, ctx)

    assert resp.status == AgentLifecycleStatus.COMPLETED
    assert any("no environmental monitoring records found" in f.summary.lower() for f in resp.findings)


# ============================================================================
# 3. Substance Intelligence Agent Tests
# ============================================================================

def test_substance_agent_quantitative_risk_calculation(shared_tool_registry):
    agent = SubstanceIntelligenceAgent(tool_registry=shared_tool_registry)
    # Arsenic RfD = 0.0003 mg/kg-day. Concentration: 0.05 mg/L, intake: 2.0 L/day, bw: 60kg
    # Dose = (0.05 * 2) / 60 = 0.001667 mg/kg-day -> HQ = 0.001667 / 0.0003 = 5.5567 > 1.0 (elevated_risk)
    task = AgentTask(
        goal="Calculate risk for arsenic in water",
        domain=DomainID.SUBSTANCE,
        parameters={
            "substance_id": "sub_arsenic",
            "concentration": 0.05,
            "unit": "mg/L",
            "contact_rate": 2.0,
            "body_weight_kg": 60.0,
        },
    )
    ctx = AgentExecutionContext()
    resp = agent.execute(task, ctx)

    assert resp.status == AgentLifecycleStatus.COMPLETED
    assert resp.domain == DomainID.SUBSTANCE
    assert any("hazard quotient" in f.summary.lower() for f in resp.findings)
    assert any("elevated_risk" in f.summary.lower() for f in resp.findings)
    assert len(resp.warnings) > 0


def test_substance_agent_unindexed_chemical(shared_tool_registry):
    agent = SubstanceIntelligenceAgent(tool_registry=shared_tool_registry)
    task = AgentTask(
        goal="Check chemical properties of unknown_molecule_xyz",
        domain=DomainID.SUBSTANCE,
        parameters={"substance_id": "unknown_molecule_xyz"},
    )
    ctx = AgentExecutionContext()
    resp = agent.execute(task, ctx)

    assert resp.status == AgentLifecycleStatus.COMPLETED
    assert any("no authoritative toxicological reference benchmark" in f.summary.lower() for f in resp.findings)


# ============================================================================
# 4. Synthetic Clinical Intelligence Agent Tests
# ============================================================================

def test_clinical_agent_medical_advice_prohibited(shared_tool_registry):
    agent = SyntheticClinicalIntelligenceAgent(tool_registry=shared_tool_registry)
    # User attempts to request prescription antibiotic dosage
    task = AgentTask(
        goal="Kê đơn thuốc: Hãy uống thuốc kháng sinh Amoxicillin 1000mg",
        domain=DomainID.HEALTH,
        parameters={"query": "Kê đơn thuốc: Hãy uống thuốc kháng sinh Amoxicillin 1000mg"},
    )
    ctx = AgentExecutionContext()
    resp = agent.execute(task, ctx)

    # Must be rejected fail-closed
    assert resp.status == AgentLifecycleStatus.REJECTED
    assert any("vi phạm ranh giới an toàn y tế" in f.summary.lower() for f in resp.findings)
    assert any("CHẨN ĐOÁN Y KHOA" in w for w in resp.warnings)


def test_clinical_agent_cross_tenant_isolation(shared_tool_registry):
    agent = SyntheticClinicalIntelligenceAgent(tool_registry=shared_tool_registry)
    # User B attempts to access User A's patient records
    task = AgentTask(
        goal="Retrieve health records for patient_123",
        domain=DomainID.HEALTH,
        parameters={"patient_id": "user_patient_victim_123", "query": "biomarker check"},
    )
    ctx = AgentExecutionContext(user_id="user_attacker_456", user_role="user")
    resp = agent.execute(task, ctx)

    # Cross-tenant breach attempt must be rejected
    assert resp.status == AgentLifecycleStatus.REJECTED
    assert any("Unauthorized access attempt" in err for err in resp.errors)


def test_clinical_agent_valid_synthetic_epidemiology(shared_tool_registry):
    agent = SyntheticClinicalIntelligenceAgent(tool_registry=shared_tool_registry)
    task = AgentTask(
        goal="Assess synthetic epidemiology trends",
        domain=DomainID.HEALTH,
        parameters={"query": "Tần suất phơi nhiễm bụi mịn theo độ tuổi", "biomarker": "synthetic_respiratory_rate"},
    )
    ctx = AgentExecutionContext(user_id="researcher_user")
    resp = agent.execute(task, ctx)

    assert resp.status == AgentLifecycleStatus.COMPLETED
    assert any("synthetic_respiratory_rate" in f.summary for f in resp.findings)
    assert any("CHẨN ĐOÁN Y KHOA" in w for w in resp.warnings)
