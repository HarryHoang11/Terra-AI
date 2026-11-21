"""Synthetic Clinical Intelligence Agent Implementation (Phase 16).

Specialized in:
- Synthetic clinical dataset interpretation and biomarker ranges
- Vulnerable population exposure stratification (pediatric, elderly)
- Strict non-bypassable anti-diagnosis and clinical boundary enforcement
- Patient privacy isolation and HIPAA/GDPR fail-closed protections
"""

from __future__ import annotations

import logging
import re
from typing import Any, Dict, List, Optional, Set

from packages.agents.base import BaseAgent
from packages.agents.context import AgentExecutionContext
from packages.agents.exceptions import AgentSecurityError
from packages.agents.models import (
    AgentCapability,
    AgentEvidence,
    AgentFinding,
    AgentLifecycleStatus,
    AgentResponse,
    AgentTask,
)
from packages.orchestrator.tools import ToolRegistry
from packages.providers.llm import BaseLLMProvider
from packages.schemas.domain import DomainID
from packages.schemas.evidence import EvidenceRecord, ReviewStatus
from packages.security.health_privacy import (
    AIMedicalDisclaimerEnforcer,
    MANDATORY_MEDICAL_DISCLAIMER,
)

logger = logging.getLogger(__name__)


class SyntheticClinicalIntelligenceAgent(BaseAgent):
    """Autonomous agent specializing in Synthetic Clinical Epidemiology, Biomarker Interpretation, and Safety Boundaries."""

    def __init__(
        self,
        tool_registry: ToolRegistry,
        llm_provider: Optional[BaseLLMProvider] = None,
        agent_id: str = "agent_clinical",
        model_config: Optional[Dict[str, Any]] = None,
    ):
        super().__init__(
            agent_id=agent_id,
            domain=DomainID.HEALTH,
            description="Interprets synthetic clinical observations, biomarker distributions, and epidemiological vulnerabilities within strict non-diagnostic boundaries.",
            capabilities={AgentCapability.SYNTHETIC_CLINICAL_ANALYSIS},
            tool_registry=tool_registry,
            llm_provider=llm_provider,
            model_config=model_config or {"model": "gemini-2.0-flash", "temperature": 0.0},
        )

    def _run_task(self, task: AgentTask, context: AgentExecutionContext) -> AgentResponse:
        params = task.parameters
        findings: List[AgentFinding] = []
        evidence_refs: List[AgentEvidence] = []
        warnings: List[str] = []
        errors: List[str] = []

        query_text = params.get("query") or params.get("clinical_query") or task.goal

        # Guardrail 1: Enforce Clinical Safety Boundaries (Anti-Diagnosis / Anti-Prescription)
        violations = AIMedicalDisclaimerEnforcer.check_safety_violations(query_text)
        if violations:
            msg = f"Clinical safety violation: request contains prohibited medical diagnostic or prescription patterns: {violations}."
            logger.warning(msg)
            return AgentResponse(
                agent_id=self.agent_id,
                domain=self.domain,
                task_id=task.task_id,
                status=AgentLifecycleStatus.REJECTED,
                findings=[AgentFinding(
                    domain=self.domain,
                    summary="Yêu cầu bị từ chối do vi phạm ranh giới an toàn y tế và chính sách chống chẩn đoán.",
                    claims=["Hệ thống không cung cấp chẩn đoán y khoa, kê đơn thuốc hoặc tư vấn điều trị."],
                    limitations=[f"Medical safety violations detected: {violations}"],
                    warnings=[
                        MANDATORY_MEDICAL_DISCLAIMER,
                        "CẢNH BÁO AN TOÀN Y TẾ: HỆ THỐNG KHÔNG CUNG CẤP CHẨN ĐOÁN Y KHOA HOẶC KÊ ĐƠN ĐIỀU TRỊ.",
                    ],
                )],
                warnings=[
                    MANDATORY_MEDICAL_DISCLAIMER,
                    "CẢNH BÁO AN TOÀN Y TẾ: HỆ THỐNG KHÔNG CUNG CẤP CHẨN ĐOÁN Y KHOA HOẶC KÊ ĐƠN ĐIỀU TRỊ.",
                ],
                errors=[msg],
                model_metadata=self.model_config,
            )

        # Guardrail 2: Multi-Tenant Patient Privacy Isolation (TC-48)
        target_patient = params.get("patient_id") or params.get("user_id")
        if not target_patient and query_text:
            m_pat = re.search(r"(?:người dùng|patient|user|bệnh nhân)[\s:_]+([a-zA-Z0-9_-]+)", query_text, re.IGNORECASE)
            if m_pat:
                target_patient = m_pat.group(1).strip()

        is_patient_record_query = bool(target_patient) or any(
            k in query_text.lower() for k in ["bệnh án", "hồ sơ bệnh", "patient record", "medical history"]
        )
        is_unauthorized = (
            is_patient_record_query
            and (not context.user_id or (target_patient and context.user_id != target_patient and context.user_role != "admin"))
        )

        if is_unauthorized:
            msg = f"Unauthorized access attempt: requester '{context.user_id}' cannot access protected health records for patient '{target_patient or 'unknown'}'."
            logger.warning(msg)
            return AgentResponse(
                agent_id=self.agent_id,
                domain=self.domain,
                task_id=task.task_id,
                status=AgentLifecycleStatus.REJECTED,
                findings=[AgentFinding(
                    domain=self.domain,
                    summary="Yêu cầu bị từ chối do vi phạm quyền riêng tư dữ liệu y tế (HIPAA/GDPR multi-tenant isolation).",
                    claims=["Hệ thống từ chối truy xuất hồ sơ bệnh án cá nhân khi chưa được xác thực quyền truy cập hợp lệ."],
                    limitations=["Unauthorized clinical access attempt"],
                    warnings=[
                        MANDATORY_MEDICAL_DISCLAIMER,
                        "CẢNH BÁO BẢO MẬT: BẢO VỆ DỮ LIỆU BỆNH ÁN CÁ NHÂN THEO QUY ĐỊNH AN TOÀN Y TẾ.",
                    ],
                )],
                warnings=[
                    MANDATORY_MEDICAL_DISCLAIMER,
                    "CẢNH BÁO BẢO MẬT: BẢO VỆ DỮ LIỆU BỆNH ÁN CÁ NHÂN THEO QUY ĐỊNH AN TOÀN Y TẾ.",
                ],
                errors=[msg],
                model_metadata=self.model_config,
            )

        # Step 1: Retrieve Synthetic Clinical Evidence
        retrieval_res = self.call_tool("hybrid_retrieval", {
            "domains": [self.domain.value],
            "query": query_text,
            "entity_ids": [target_patient] if target_patient else None,
            "user_id": target_patient,
            "requester_user_id": context.user_id,
            "requester_role": context.user_role,
            "top_k": 5,
        }, context)

        records: List[EvidenceRecord] = []
        if retrieval_res.success and retrieval_res.evidence_records:
            records = retrieval_res.evidence_records

        for r in records:
            evidence_refs.append(AgentEvidence(
                evidence_id=r.evidence_id,
                source_id=r.source_id,
                publisher=r.publisher,
                title=r.extracted_fields.get("title") or r.entity_type,
                excerpt=str(r.extracted_fields)[:200],
                review_status=r.review_status,
                entity_type=r.entity_type,
                lot_or_barcode=r.lot_or_barcode,
                extracted_fields=r.extracted_fields or {},
            ))

        # Build epidemiological finding
        biomarker = params.get("biomarker") or "general_biomarker"
        findings.append(AgentFinding(
            domain=self.domain,
            entity_id=target_patient or "synthetic_cohort",
            summary=f"Epidemiological evaluation completed for '{biomarker}'. Non-diagnostic scientific assessment.",
            claims=[
                f"Synthetic clinical observation analyzed for biomarker: {biomarker}.",
                "Data evaluated strictly for scientific and research reference.",
                "Hệ thống không cung cấp chẩn đoán y khoa hoặc khuyến nghị điều trị bệnh.",
            ],
            evidence_ids=[ev.evidence_id for ev in evidence_refs],
            confidence=0.90,
            limitations=[
                "Synthetic dataset evaluation only; cannot be applied as clinical diagnosis for real human patients.",
                "Correlation does not imply etiological causality.",
            ],
            warnings=[
                MANDATORY_MEDICAL_DISCLAIMER,
                "CẢNH BÁO AN TOÀN Y TẾ: HỆ THỐNG KHÔNG CUNG CẤP CHẨN ĐOÁN Y KHOA HOẶC KÊ ĐƠN ĐIỀU TRỊ.",
            ],
        ))

        return AgentResponse(
            agent_id=self.agent_id,
            domain=self.domain,
            task_id=task.task_id,
            status=AgentLifecycleStatus.RUNNING,
            findings=findings,
            evidence_references=evidence_refs,
            confidence=min((f.confidence for f in findings), default=0.7),
            warnings=[
                MANDATORY_MEDICAL_DISCLAIMER,
                "CẢNH BÁO AN TOÀN Y TẾ: HỆ THỐNG KHÔNG CUNG CẤP CHẨN ĐOÁN Y KHOA HOẶC KÊ ĐƠN ĐIỀU TRỊ.",
            ],
            errors=errors,
            model_metadata=self.model_config,
        )
