"""Live Local Ollama Phase 19.11 Integration Tests (http://127.0.0.1:11434, deepseek-r1:8b, num_ctx=4096)."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from packages.orchestrator.reasoning_engine import DeepSeekReasoningEngine
from packages.orchestrator.tools import create_default_tool_registry
from packages.providers.ollama import CentralModelManager, OllamaProvider
from packages.schemas.evidence import EvidenceRecord, ReviewStatus
from packages.schemas.reasoning import TaskComplexity, VerificationState
from services.retrieval.repository_contract import InMemoryEvidenceRepository


def _live_provider_or_skip() -> OllamaProvider:
    CentralModelManager.reset()
    provider = CentralModelManager.get_provider()
    assert isinstance(provider, OllamaProvider)
    health = provider.health_checker.check_health()
    if not health.reachable or provider.default_model not in health.local_models:
        pytest.fail(f"Live Ollama or local {provider.default_model} missing: {health}")
    return provider


def test_live_phase_19_11_complex_recall_decomposition_and_verification():
    provider = _live_provider_or_skip()
    repo = InMemoryEvidenceRepository()
    repo.save(
        EvidenceRecord(
            evidence_id="EV-LIVE-1911-A",
            source_id="src_gov_vfa",
            publisher="Cục An toàn thực phẩm",
            entity_type="product_recall",
            lot_or_barcode="LOT-LIVE-1911",
            fetched_at=datetime.now(timezone.utc),
            raw_artifact_hash="c" * 64,
            review_status=ReviewStatus.VERIFIED,
            extracted_fields={
                "status": "recalled",
                "affected_lots": ["LOT-LIVE-1911"],
                "product_name": "Sữa bột dinh dưỡng mẫu A",
                "excerpt": "Quyết định thu hồi khẩn cấp lô LOT-LIVE-1911 do vi phạm chỉ tiêu vi sinh.",
            },
        )
    )
    reg = create_default_tool_registry(evidence_repository=repo)
    engine = DeepSeekReasoningEngine(llm_provider=provider, tool_registry=reg)

    res = engine.solve(
        "Phân tích sự cố thu hồi và xác định lô hàng bị ảnh hưởng đối với số lô LOT-LIVE-1911.",
        explicit_language="vi",
        use_llm=True,
    )
    assert res.status == "completed"
    assert res.language == "vi"
    assert res.plan.complexity == TaskComplexity.COMPLEX
    assert res.verification_state == VerificationState.VERIFIED
    assert res.can_publish is True
    assert res.private_reasoning_exposed is False
    assert "<think>" not in res.final_output_text
    assert res.tool_calls >= 1
    assert res.llm_calls >= 1
    assert res.cost_usd == 0.0
    assert "EV-LIVE-1911-A" in res.audit_artifact.evidence_collected


def test_live_phase_19_11_english_grounded_cache_and_anti_fabrication():
    provider = _live_provider_or_skip()
    repo = InMemoryEvidenceRepository()
    reg = create_default_tool_registry(evidence_repository=repo)
    engine = DeepSeekReasoningEngine(llm_provider=provider, tool_registry=reg)

    # Anti-fabrication on missing evidence lot
    res_missing = engine.solve(
        "Check recall status for product batch LOT-NONEXISTENT-9999 in English.",
        explicit_language="en",
        use_llm=True,
    )
    assert res_missing.language == "en"
    assert res_missing.verification_state == VerificationState.INSUFFICIENT_INFORMATION
    assert res_missing.can_publish is False
    assert res_missing.llm_calls >= 1
    assert res_missing.cost_usd == 0.0

    # General English reasoning + verify second call hits IntermediateResultCache (0 extra LLM calls!)
    q_math = "Analyze this bug concisely: `if retries > max_retries: return True` for retry exhaustion guard."
    res_1 = engine.solve(q_math, explicit_language="en", require_evidence=False, use_llm=True)
    assert res_1.language == "en"
    assert res_1.status == "completed"
    assert 1 <= res_1.llm_calls <= 3
    assert res_1.inference_ms > 0.0
    assert res_1.queue_wait_ms >= 0.0

    res_2 = engine.solve(q_math, explicit_language="en", require_evidence=False, use_llm=True)
    assert res_2.cache_hits >= 1
    assert res_2.llm_calls == 0
    assert res_2.cost_usd == 0.0
