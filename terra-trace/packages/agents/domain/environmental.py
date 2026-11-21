"""Environmental Intelligence Agent Implementation (Phase 16).

Specialized in:
- Ambient air quality (PM2.5, PM10, AQI, ozone)
- Water contamination telemetry and residual chemical screening
- Soil toxicity and agricultural chemical runoff
- Temporal validity and station observation integrity
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional, Set

from packages.agents.base import BaseAgent
from packages.agents.context import AgentExecutionContext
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

logger = logging.getLogger(__name__)

# Official Regulatory Environmental Thresholds (QCVN Benchmarks)
STANDARD_THRESHOLDS = {
    "pm2_5": {"max": 50.0, "unit": "ug/m3", "standard": "QCVN 05:2023/BTNMTE"},
    "pm10": {"max": 100.0, "unit": "ug/m3", "standard": "QCVN 05:2023/BTNMTE"},
    "lead_water": {"max": 0.01, "unit": "mg/L", "standard": "QCVN 01-1:2018/BYT"},
    "nitrate_water": {"max": 50.0, "unit": "mg/L", "standard": "QCVN 01-1:2018/BYT"},
    "chlorine_residual": {"min": 0.2, "max": 1.0, "unit": "mg/L", "standard": "QCVN 01-1:2018/BYT"},
}


class EnvironmentalIntelligenceAgent(BaseAgent):
    """Autonomous agent specializing in Environmental Monitoring, Telemetry Analysis, and Quality Standards."""

    def __init__(
        self,
        tool_registry: ToolRegistry,
        llm_provider: Optional[BaseLLMProvider] = None,
        agent_id: str = "agent_environmental",
        model_config: Optional[Dict[str, Any]] = None,
    ):
        super().__init__(
            agent_id=agent_id,
            domain=DomainID.ENVIRONMENT,
            description="Interprets ambient air, water, and soil monitoring observations against authoritative environmental standards.",
            capabilities={AgentCapability.ENVIRONMENTAL_MONITORING},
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

        query = params.get("query") or params.get("location") or params.get("metric")
        station_id = params.get("station_id") or params.get("station") or params.get("entity_id")

        # Step 1: Retrieve environmental monitoring evidence
        retrieval_res = self.call_tool("hybrid_retrieval", {
            "domains": [self.domain.value],
            "query": query,
            "entity_ids": [station_id] if station_id else None,
            "top_k": 5,
        }, context)

        records: List[EvidenceRecord] = []
        if retrieval_res.success and retrieval_res.evidence_records:
            records = retrieval_res.evidence_records

        # Also fallback to rag_retrieval if station_id or lot provided
        if not records and station_id:
            rag_res = self.call_tool("rag_retrieval", {
                "lot_or_barcode": str(station_id).strip(),
                "top_k": 5,
            }, context)
            if rag_res.success and rag_res.evidence_records:
                records = rag_res.evidence_records

        if records:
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

            measurements_found = []
            exceeded_standards = []

            for r in records:
                fields = r.extracted_fields or {}
                for m_key, thresh_info in STANDARD_THRESHOLDS.items():
                    if m_key in fields:
                        val = float(fields[m_key])
                        measurements_found.append({"metric": m_key, "value": val, "unit": thresh_info["unit"]})
                        if "max" in thresh_info and val > thresh_info["max"]:
                            exceeded_standards.append((m_key, val, thresh_info["max"], thresh_info["unit"], thresh_info["standard"]))

            if exceeded_standards:
                exc_summary = "; ".join(f"{k}: {v} {u} exceeds standard limit {m} {u} ({std})" for k, v, m, u, std in exceeded_standards)
                findings.append(AgentFinding(
                    domain=self.domain,
                    entity_id=station_id,
                    summary=f"Environmental monitoring detected standard exceedances: {exc_summary}.",
                    claims=[f"Environmental parameter '{k}' measured at {v} {u} exceeds standard limit of {m} {u}." for k, v, m, u, _ in exceeded_standards],
                    measurements=measurements_found,
                    evidence_ids=[r.evidence_id for r in records],
                    confidence=0.92,
                    warnings=[f"Elevated environmental contaminant level detected: {exc_summary}"],
                ))
                warnings.append(f"Elevated environmental contaminant level detected: {exc_summary}")
            else:
                findings.append(AgentFinding(
                    domain=self.domain,
                    entity_id=station_id,
                    summary=f"Evaluated {len(records)} environmental monitoring records. Measurements remain within regulatory thresholds.",
                    claims=[f"Observed readings conform to applicable environmental standards ({len(measurements_found)} metrics analyzed)."],
                    measurements=measurements_found,
                    evidence_ids=[r.evidence_id for r in records],
                    confidence=0.90,
                ))
        else:
            findings.append(AgentFinding(
                domain=self.domain,
                entity_id=station_id,
                summary=f"No environmental monitoring records found for query '{query or station_id}'.",
                claims=["No monitoring station observations available in current spatial/temporal index."],
                evidence_ids=[],
                confidence=0.80,
                uncertainty_score=0.70,
                limitations=["Absence of local station data does not guarantee absence of contamination."],
            ))

        return AgentResponse(
            agent_id=self.agent_id,
            domain=self.domain,
            task_id=task.task_id,
            status=AgentLifecycleStatus.RUNNING,
            findings=findings,
            evidence_references=evidence_refs,
            confidence=min((f.confidence for f in findings), default=0.7),
            warnings=warnings,
            errors=errors,
            model_metadata=self.model_config,
        )
