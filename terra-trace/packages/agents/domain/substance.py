"""Substance Intelligence Agent Implementation (Phase 16).

Specialized in:
- Chemical substance identification (CAS, INS, IUPAC)
- Toxicological reference thresholds (ADI, TDI, RfD, RfC) from WHO, EPA, EFSA
- Intake dose modeling across oral, inhalation, and dermal pathways
- Quantitative Hazard Quotient (HQ) derivation and discordance analysis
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

# Canonical Toxicological Reference Database (WHO/EPA Benchmarks)
TOXICOLOGICAL_BENCHMARKS = {
    "sub_arsenic": {"cas": "7440-38-2", "name": "Arsenic", "rfd": 0.0003, "unit": "mg/kg_bw/day", "source": "US_EPA_IRIS", "endpoint": "skin_hyperkeratosis"},
    "sub_lead": {"cas": "7439-92-1", "name": "Lead", "rfd": 0.0005, "unit": "mg/kg_bw/day", "source": "WHO_JECFA", "endpoint": "neurodevelopmental"},
    "sub_cadmium": {"cas": "7440-43-9", "name": "Cadmium", "rfd": 0.001, "unit": "mg/kg_bw/day", "source": "WHO_JECFA", "endpoint": "renal_tubular_dysfunction"},
    "sub_e211": {"cas": "532-32-1", "name": "Sodium Benzoate (E211)", "rfd": 5.0, "unit": "mg/kg_bw/day", "source": "WHO_JECFA", "endpoint": "systemic_toxicity"},
    "sub_glyphosate": {"cas": "1071-83-6", "name": "Glyphosate", "rfd": 0.5, "unit": "mg/kg_bw/day", "source": "EFSA", "endpoint": "maternal_toxicity"},
    "sub_bpa": {"cas": "80-05-7", "name": "Bisphenol A", "rfd": 0.0002, "unit": "mg/kg_bw/day", "source": "EFSA", "endpoint": "immune_system"},
}


class SubstanceIntelligenceAgent(BaseAgent):
    """Autonomous agent specializing in Chemical Toxicology, Benchmark Indexing, and Quantitative Exposure Risk."""

    def __init__(
        self,
        tool_registry: ToolRegistry,
        llm_provider: Optional[BaseLLMProvider] = None,
        agent_id: str = "agent_substance",
        model_config: Optional[Dict[str, Any]] = None,
    ):
        super().__init__(
            agent_id=agent_id,
            domain=DomainID.SUBSTANCE,
            description="Evaluates chemical substances, toxicological benchmarks, intake doses, and quantitative risk quotients.",
            capabilities={AgentCapability.CHEMICAL_TOXICOLOGY, AgentCapability.EXPOSURE_CALCULATION},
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

        substance_id = params.get("substance_id") or params.get("cas") or params.get("chemical_name") or params.get("lot_or_barcode")
        concentration = params.get("concentration")
        unit = params.get("unit", "mg/L")
        intake_rate = params.get("contact_rate", 2.0)
        body_weight = params.get("body_weight_kg", 60.0)

        # Step 1: Retrieve Substance Evidence Record
        if substance_id:
            retrieval_res = self.call_tool("rag_retrieval", {
                "lot_or_barcode": str(substance_id).strip(),
                "top_k": 5,
            }, context)

            if retrieval_res.success and retrieval_res.evidence_records:
                for r in retrieval_res.evidence_records:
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

        # Step 2: Resolve canonical toxicological reference benchmark
        bench = None
        clean_sub = str(substance_id or "").lower()
        for k, v in TOXICOLOGICAL_BENCHMARKS.items():
            if k in clean_sub or v["cas"] in clean_sub or v["name"].lower() in clean_sub:
                bench = v
                break

        # Step 3: Quantitative Exposure & Risk Characterization
        if bench and concentration is not None:
            c_val = float(concentration)
            dose = (c_val * float(intake_rate)) / float(body_weight)
            hq = dose / bench["rfd"]

            verdict = "elevated_risk" if hq > 1.0 else "acceptable_risk"
            if hq <= 0.1:
                verdict = "negligible_risk"

            findings.append(AgentFinding(
                domain=self.domain,
                entity_id=bench["cas"],
                summary=f"Quantitative risk characterization for {bench['name']}: Daily Dose = {dose:.6f} mg/kg-day, Hazard Quotient (HQ) = {hq:.4f} ({verdict}).",
                claims=[
                    f"Substance identified as {bench['name']} (CAS {bench['cas']}).",
                    f"Estimated daily intake dose is {dose:.6f} mg/kg-day based on concentration {c_val} {unit}.",
                    f"Hazard Quotient (HQ) = {hq:.4f} relative to {bench['source']} reference value of {bench['rfd']} {bench['unit']}.",
                    f"Deterministic Risk Classification: {verdict.upper()}.",
                ],
                measurements=[
                    {"metric": "daily_intake_dose", "value": dose, "unit": "mg/kg_bw/day"},
                    {"metric": "hazard_quotient", "value": hq, "unit": "scalar"},
                ],
                evidence_ids=[ev.evidence_id for ev in evidence_refs],
                confidence=0.95,
                warnings=[f"Potential toxicological risk: Hazard Quotient exceeds safe unity threshold (HQ={hq:.2f})"] if hq > 1.0 else [],
            ))
            if hq > 1.0:
                warnings.append(f"Potential toxicological risk: Hazard Quotient exceeds safe unity threshold (HQ={hq:.2f})")

        elif bench:
            findings.append(AgentFinding(
                domain=self.domain,
                entity_id=bench["cas"],
                summary=f"Substance identified: {bench['name']} (CAS {bench['cas']}). Reference limit: {bench['rfd']} {bench['unit']} ({bench['source']}).",
                claims=[
                    f"Canonical chemical identity: {bench['name']} (CAS {bench['cas']}).",
                    f"Authoritative health guidance benchmark: {bench['rfd']} {bench['unit']} published by {bench['source']} for endpoint {bench['endpoint']}.",
                ],
                evidence_ids=[ev.evidence_id for ev in evidence_refs],
                confidence=0.92,
            ))
        else:
            findings.append(AgentFinding(
                domain=self.domain,
                entity_id=str(substance_id),
                summary=f"No authoritative toxicological reference benchmark indexed for '{substance_id}'.",
                claims=["Chemical substance reference values could not be resolved from local index."],
                evidence_ids=[],
                confidence=0.60,
                uncertainty_score=0.80,
                limitations=["Absence of toxicological benchmark prevents quantitative Hazard Quotient calculation."],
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
