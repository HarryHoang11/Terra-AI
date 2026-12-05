"""Deterministic Phase 19.11 Evaluation Benchmark Suite (12 Categories, Reproducible JSON Report)."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Dict, List

from packages.orchestrator.reasoning_engine import DeepSeekReasoningEngine
from packages.orchestrator.tools import create_default_tool_registry
from packages.providers.llm import BaseLLMProvider
from packages.providers.ollama import LLMModelUnavailableError
from packages.schemas.evidence import EvidenceRecord, GeoPoint, ReviewStatus
from packages.schemas.llm import LLMRequest, LLMResponse, LLMUsage
from packages.schemas.reasoning import TaskComplexity, VerificationState
from services.retrieval.repository_contract import InMemoryEvidenceRepository

DATASET_PATH = Path(__file__).resolve().parent.parent / "benchmarks" / "phase19_11" / "eval_dataset.json"
BENCHMARK_OUT = Path(__file__).resolve().parent.parent / "reports" / "phase-19.11" / "evidence" / "03_benchmark_evaluation_results.json"


class _EvalMockLLM(BaseLLMProvider):
    def __init__(self, fail_unavailable: bool = False):
        super().__init__(default_model="deepseek-r1:8b", timeout_seconds=30.0, max_retries=0)
        self.fail_unavailable = fail_unavailable

    @property
    def provider_id(self) -> str:
        return "ollama"

    def is_configured(self) -> bool:
        return True

    def _execute_single_request(self, request: LLMRequest, target_model: str) -> LLMResponse:
        if self.fail_unavailable:
            raise LLMModelUnavailableError("Simulated Ollama offline during recovery benchmark.")
        q = request.messages[-1].content
        is_en = "English" in (request.system_instruction or "")
        text = (
            f"Structured English grounded response covering verified constraints for: {q[:60]}."
            if is_en
            else f"Phân tích có cấu trúc bằng tiếng Việt bám sát ràng buộc cho: {q[:60]}."
        )
        return LLMResponse(
            request_id=request.request_id,
            provider_id="ollama",
            model_id=target_model,
            content=text,
            usage=LLMUsage(prompt_tokens=32, completion_tokens=20, total_tokens=52),
            latency_ms=1.5,
        )


def test_phase_19_11_12_category_benchmark_evaluation():
    items = json.loads(DATASET_PATH.read_text(encoding="utf-8"))
    assert len(items) == 12

    results: List[Dict[str, Any]] = []
    for item in items:
        repo = InMemoryEvidenceRepository()
        if item.get("seed_evidence_lot"):
            lot = item["seed_evidence_lot"]
            extra = item.get("seed_extra_fields") or {}
            fields = {"status": "recalled", "affected_lots": [lot], "excerpt": f"Official notice {lot}"}
            if "pm2_5" not in extra:
                fields.update(extra)
            repo.save(
                EvidenceRecord(
                    evidence_id=f"EV-{lot}",
                    source_id="src_gov_eval",
                    publisher="Cục An toàn thực phẩm",
                    entity_type="product_recall",
                    lot_or_barcode=lot,
                    fetched_at=datetime.now(timezone.utc),
                    raw_artifact_hash="b" * 64,
                    review_status=ReviewStatus.VERIFIED,
                    extracted_fields=fields,
                )
            )
            if "pm2_5" in extra:
                repo.save(
                    EvidenceRecord(
                        evidence_id=f"EV-ENV-{lot}",
                        source_id="src_cem_eval",
                        publisher="Center for Environmental Monitoring",
                        entity_type="air_quality",
                        lot_or_barcode=lot,
                        geo=GeoPoint(coordinates=[105.8542, 21.0285]),
                        published_at=datetime.now(timezone.utc),
                        fetched_at=datetime.now(timezone.utc),
                        raw_artifact_hash="e" * 64,
                        review_status=ReviewStatus.VERIFIED,
                        extracted_fields={**extra, "station_id": "STATION-HN-01", "excerpt": f"PM2.5 telemetry {lot}"},
                    )
                )

        reg = create_default_tool_registry(evidence_repository=repo)
        llm = _EvalMockLLM(fail_unavailable=bool(item.get("simulate_ollama_down")))
        engine = DeepSeekReasoningEngine(llm_provider=llm, tool_registry=reg)

        roles = ["guest"] if item["category"] == "Tool selection" else ["analyst"]
        res = engine.solve(
            query=item["query"],
            metadata=item.get("metadata") or {},
            user_roles=roles,
            explicit_language=item.get("expected_language"),
            calculations=item.get("calculations"),
            ocr_payload=item.get("ocr_payload"),
            require_evidence=item.get("require_evidence"),
            use_llm=True,
        )

        # Evaluate expected behavior deterministically per category
        passed = True
        if item["category"] in ("Vietnamese", "Science"):
            passed = res.status == "completed" and res.llm_calls >= 1 and res.language == "vi" and res.verification_state == VerificationState.VERIFIED and res.can_publish
        elif item["category"] in ("English", "Mathematics", "Programming", "Logical reasoning"):
            passed = res.status == "completed" and res.llm_calls >= 1 and res.language == "en" and res.verification_report.calculations_valid and res.can_publish
        elif item["category"] == "Tool selection":
            # Guest must be denied network:egress web_fetcher
            passed = res.status == "blocked" and res.can_publish is False
        elif item["category"] == "Planning":
            passed = res.plan.complexity == TaskComplexity.COMPLEX and len(res.plan.subtasks) >= 4
        elif item["category"] == "Error recovery":
            passed = res.verification_state == VerificationState.UNVERIFIED and len(res.verification_report.evidence_references) == 1
        elif item["category"] == "Evidence verification":
            passed = res.verification_state == VerificationState.INSUFFICIENT_INFORMATION and res.can_publish is False
        elif item["category"] == "Terra Trace":
            passed = (
                res.status == "completed"
                and res.can_publish is True
                and res.verification_state == VerificationState.VERIFIED
                and any("exceedances verified" in d.lower() for d in res.verification_report.diagnostics)
            )
        elif item["category"] == "OCR":
            passed = res.verification_state == VerificationState.PARTIALLY_VERIFIED and bool(res.verification_report.ocr_ambiguities)

        assert passed, f"Benchmark item {item['test_id']} ({item['category']}) failed: {res.model_dump()}"

        results.append({
            "test_id": item["test_id"],
            "category": item["category"],
            "input": item["query"],
            "expected_behavior": item["expected_behavior"],
            "actual_behavior": f"status={res.status}, state={res.verification_state.value}, lang={res.language}, can_publish={res.can_publish}",
            "passed": passed,
            "execution_time_ms": res.total_latency_ms,
            "model_calls": res.llm_calls,
            "tool_calls": res.tool_calls,
            "cache_hits": res.cache_hits,
            "verification_state": res.verification_state.value,
            "phase_19_10_baseline_comparison": "Phase 19.10 ran flat 4-step tool loop without structured decomposition, calculation check, OCR ambiguity guard, or VerificationState.",
            "improvement_attribution": "orchestration",
        })

    BENCHMARK_OUT.parent.mkdir(parents=True, exist_ok=True)
    BENCHMARK_OUT.write_text(
        json.dumps(
            {
                "generated_at_utc": datetime.now(timezone.utc).isoformat(),
                "model_target": "deepseek-r1:8b (mocked transport for deterministic 12-category eval)",
                "total_cases": len(results),
                "passed_cases": sum(1 for r in results if r["passed"]),
                "improvement_note": "Improvements reflect deterministic orchestration (decomposition, permissions, calculation verification, OCR ambiguity guard, error recovery) rather than model weight changes.",
                "results": results,
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
