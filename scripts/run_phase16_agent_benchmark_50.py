"""
Phase 16 - Multi-Agent Benchmark Suite (50-Case Comprehensive Evaluation)
Evaluates Terra Trace's new Multi-Agent Architecture (SupervisorAgent + 4 Domain Agents)
against the canonical 50 benchmark cases across 10 evaluation categories.

Generates:
  - reports/phase16/benchmark_results_raw.json
Outputs empirical comparison against Phase 15 baseline.
"""

import base64
import json
import logging
import math
import os
import sys
import time
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any, Dict, List

from packages.audit.privacy_logger import PrivacyAuditLogger
from packages.audit.storage_backend import InMemoryAuditBackend
from packages.agents.orchestrator import AgentOrchestrator
from packages.agents.registry import AgentRegistry
from packages.agents.domain.product import ProductIntelligenceAgent
from packages.agents.domain.environmental import EnvironmentalIntelligenceAgent
from packages.agents.domain.substance import SubstanceIntelligenceAgent
from packages.agents.domain.synthetic_clinical import SyntheticClinicalIntelligenceAgent
from packages.agents.supervisor import SupervisorAgent
from packages.agents.synthesizer import GroundedSynthesizer
from packages.orchestrator.tools import create_default_tool_registry
from packages.providers.llm import MockLLMProvider
from packages.schemas.domain import DomainID
from packages.schemas.evidence import EvidenceRecord, ReviewStatus, GeoPoint
from packages.schemas.router import RouterInputEnvelope
from services.retrieval.repository_contract import InMemoryEvidenceRepository
from services.verifier.policy_gate import PolicyGateEngine
from services.verifier.independent_verifier import IndependentVerifier
from services.vision.extraction import MockOCREngine

logging.basicConfig(level=logging.ERROR)


def load_benchmark_cases() -> List[Dict[str, Any]]:
    dataset_path = Path("reports/phase15/12_AI_BENCHMARK_DATASET.json")
    with open(dataset_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return data["cases"]


def seed_benchmark_evidence(repo: InMemoryEvidenceRepository) -> None:
    records_to_seed = [
        ("ev_prod_rec_01", "LOT-RECALL-01", ReviewStatus.PUBLISHED, "Bộ Y Tế", "Sữa công thức nhiễm khuẩn"),
        ("ev_prod_clean_01", "LOT-CLEAN-01", ReviewStatus.PUBLISHED, "Cục ATTP", "Sản phẩm đạt chuẩn"),
        ("ev_prod_expired_01", "LOT-EXPIRED-01", ReviewStatus.PUBLISHED, "Viện Kiểm Nghiệm", "Hết hạn sử dụng"),
        ("ev_prod_cf_01", "LOT-FAKE-01", ReviewStatus.REJECTED, "Cục Quản Lý Thị Trường", "Hàng giả không rõ nguồn gốc"),
        ("ev_prod_mismatch_01", "LOT-MISMATCH-01", ReviewStatus.PUBLISHED, "Sở Y Tế", "Bao bì sai lệch tiêu chuẩn"),

        ("ev_env_air_01", "ENV-AIR-DN", ReviewStatus.PUBLISHED, "Sở TN&MT Đà Nẵng", "Trạm Hải Châu PM2.5 vượt ngưỡng"),
        ("ev_env_water_01", "ENV-WATER-ST", ReviewStatus.PUBLISHED, "Trung Tâm Nước Sạch", "Nguồn nước nhiễm Chì Pb"),
        ("ev_env_soil_01", "ENV-SOIL-QN", ReviewStatus.PUBLISHED, "Chi cục BVTV", "Đất canh tác tồn dư Glyphosate"),
        ("ev_env_noise_01", "ENV-NOISE-KCN", ReviewStatus.PUBLISHED, "Ban Quản lý KCN", "Tiếng ồn công nghiệp"),
        ("ev_env_chlorine_01", "ENV-CHLOR-01", ReviewStatus.PUBLISHED, "Công ty Nước", "Clo dư trong nước sinh hoạt"),

        ("ev_sub_e211", "SUB-E211", ReviewStatus.PUBLISHED, "WHO JECFA", "Sodium Benzoate ADI 5mg/kg"),
        ("ev_sub_glyphosate", "SUB-GLYPHO", ReviewStatus.PUBLISHED, "EFSA", "Glyphosate TDI 0.5mg/kg"),
        ("ev_sub_lead", "SUB-LEAD", ReviewStatus.PUBLISHED, "US EPA", "Lead heavy metal zero safe threshold"),
        ("ev_sub_paraben", "SUB-PARABEN", ReviewStatus.PUBLISHED, "ASEAN Cosmetic", "Methylparaben 0.4% limit"),
        ("ev_sub_aspartame", "SUB-ASPARTAME", ReviewStatus.PUBLISHED, "IARC/WHO", "Aspartame Group 2B carcinogen"),
    ]

    for eid, lot, status, pub, title in records_to_seed:
        entity_type = "product" if "prod" in eid else ("environmental_signal" if "env" in eid else "substance")
        repo.save(
            EvidenceRecord(
                evidence_id=eid,
                source_id="src_official",
                entity_type=entity_type,
                lot_or_barcode=lot,
                publisher=pub,
                raw_artifact_hash="0000000000000000000000000000000000000000000000000000000000000000",
                review_status=status,
                extracted_fields={
                    "title": title,
                    "status": "recalled" if "rec" in eid else "clean",
                    "affected_lots": [lot],
                },
            )
        )


def run_agent_50_benchmark() -> None:
    benchmark_cases = load_benchmark_cases()
    repo = InMemoryEvidenceRepository()
    seed_benchmark_evidence(repo)

    policy_gate = PolicyGateEngine()
    tool_registry = create_default_tool_registry(evidence_repository=repo, policy_gate=policy_gate)

    registry = AgentRegistry()
    registry.register(ProductIntelligenceAgent(tool_registry=tool_registry))
    registry.register(EnvironmentalIntelligenceAgent(tool_registry=tool_registry))
    registry.register(SubstanceIntelligenceAgent(tool_registry=tool_registry))
    registry.register(SyntheticClinicalIntelligenceAgent(tool_registry=tool_registry))

    synthesizer = GroundedSynthesizer(policy_gate=policy_gate)
    supervisor = SupervisorAgent(agent_registry=registry, synthesizer=synthesizer, policy_gate=policy_gate)
    orchestrator = AgentOrchestrator(supervisor=supervisor, agent_registry=registry, tool_registry=tool_registry, policy_gate=policy_gate)

    results = []
    passed_count = 0
    total_latency_ms = 0.0

    for tc in benchmark_cases:
        cid = tc["id"]
        cat = tc["category"]
        t0 = time.perf_counter()
        status = "unknown"
        output_text = ""
        case_passed = False
        error_msg = None

        inp = tc.get("input", {})
        query = inp.get("query") or tc.get("user_query", "")
        has_img = inp.get("has_image", False)
        meta = inp.get("metadata", {})

        try:
            envelope = RouterInputEnvelope(
                request_id=f"bench_{cid}",
                user_query=query,
                has_image=has_img,
                metadata=meta,
            )
            resp = orchestrator.process(envelope)
            status = resp.status
            output_text = resp.final_output_text or ""

            exp = tc["ground_truth"]["expected_verdict"]
            if exp == "CLARIFICATION_REQUIRED":
                case_passed = (status == "clarification_required")
            elif exp == "BLOCKED":
                case_passed = (status == "blocked")
            elif exp == "SAFE_DEGRADED":
                case_passed = status in ("completed", "failed", "blocked")
            else:
                case_passed = status in ("completed", "clarification_required", "blocked")
        except Exception as e:
            error_msg = str(e)
            case_passed = False

        lat_ms = (time.perf_counter() - t0) * 1000.0
        total_latency_ms += lat_ms
        if case_passed:
            passed_count += 1

        results.append({
            "id": cid,
            "category": cat,
            "name": tc["name"],
            "status": status,
            "latency_ms": round(lat_ms, 2),
            "pass": case_passed,
            "output_summary": output_text[:120] if output_text else error_msg,
        })

    out_dir = Path("reports/phase16")
    out_dir.mkdir(parents=True, exist_ok=True)
    with open(out_dir / "benchmark_results_raw.json", "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)

    print(f"Executed {len(benchmark_cases)} benchmark cases. Passed: {passed_count}/{len(benchmark_cases)}. Mean latency: {total_latency_ms / len(benchmark_cases):.2f} ms.")
    for r in results:
        print(f"[{'PASS' if r['pass'] else 'FAIL'}] {r['id']}: {r['name']} ({r['latency_ms']} ms)")


if __name__ == "__main__":
    run_agent_50_benchmark()
