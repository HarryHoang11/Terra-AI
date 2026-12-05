"""Live Local Ollama Integration Tests for DeepSeek-R1 (Phase 19.10).

These tests target the REAL local Ollama daemon at `http://127.0.0.1:11434` with `deepseek-r1:8b`.
If local Ollama or `deepseek-r1:8b` is absent (e.g., inside a remote GitHub Actions CI runner
without an Ollama runtime), tests skip cleanly without fabricating local pass results.
On a provisioned Windows host with Ollama running, all integration tests execute live.
"""

from __future__ import annotations

import asyncio
import json

import pytest
from pydantic import BaseModel, ConfigDict
from starlette.testclient import TestClient

from apps.staging_app import app
from packages.orchestrator.adaptive_reasoning import AdaptiveReasoningEngine
from packages.orchestrator.language_controller import LanguageController
from packages.orchestrator.reasoning_engine import DeepSeekReasoningEngine
from packages.orchestrator.tools import PolicyCheckTool, RAGRetrievalTool, ToolRegistry
from packages.providers.ollama import (
    CentralModelManager,
    OllamaHealthChecker,
    OllamaModelManager,
    OllamaProvider,
)
from packages.schemas.answer import ClaimType, GroundedAnswer, GroundedCitation, MatchStatus, SynthesizedClaim
from packages.schemas.evidence import EvidenceRecord, ReviewStatus
from packages.schemas.llm import LLMGenerationParams, LLMMessage, LLMRequest, LLMRole
from services.retrieval.repository_contract import InMemoryEvidenceRepository
from services.verifier.policy_gate import PolicyGateEngine


class LiveSafetySummarySchema(BaseModel):
    model_config = ConfigDict(extra="forbid")
    product_code: str
    status: str


def _require_live_ollama() -> OllamaProvider:
    CentralModelManager.reset()
    checker = OllamaHealthChecker(base_url="http://127.0.0.1:11434", timeout_seconds=3.0)
    report = checker.check_health()
    if not report.reachable:
        pytest.skip(f"Local Ollama daemon not reachable at 127.0.0.1:11434: {report.error}")
    if "deepseek-r1:8b" not in report.local_models:
        pytest.skip(f"Local model 'deepseek-r1:8b' not installed (found: {report.local_models})")
    return OllamaProvider(
        base_url="http://127.0.0.1:11434",
        default_model="deepseek-r1:8b",
        num_ctx=4096,
        timeout_seconds=300.0,
        max_retries=1,
    )


def test_live_ollama_health_and_model_availability():
    provider = _require_live_ollama()
    report = provider.health_checker.check_health()
    assert report.reachable is True
    assert report.version
    assert "deepseek-r1:8b" in report.local_models
    assert all(not m.endswith(":cloud") for m in report.local_models)

    mgr = OllamaModelManager(base_url="http://127.0.0.1:11434")
    assert mgr.is_model_available("deepseek-r1:8b") is True


def test_live_ollama_model_load_4096_and_unload():
    provider = _require_live_ollama()
    # Explicitly verify loading with 4096-token context and checking `/api/ps` memory stats
    provider.model_manager.load_model("deepseek-r1:8b", num_ctx=4096, keep_alive="5m")
    loaded = provider.model_manager.get_loaded_memory_info()
    assert any("deepseek-r1:8b" in str(m.get("name", "")) for m in loaded)

    snap = provider.resource_manager.get_memory_snapshot("deepseek-r1:8b")
    assert snap.effective_num_ctx == 4096

    # Verify explicit unload API succeeds without error, then reload for subsequent tests
    provider.model_manager.unload_model("deepseek-r1:8b")
    provider.model_manager.load_model("deepseek-r1:8b", num_ctx=4096, keep_alive="5m")


def test_live_deepseek_vietnamese_default_and_cot_isolation():
    provider = _require_live_ollama()
    engine = DeepSeekReasoningEngine(llm_provider=provider, max_language_retries=2)
    res = engine.reason(
        query="Trả lời đúng 1 câu ngắn bằng tiếng Việt: Kiểm tra an toàn lô LOT-VN-01 nhằm mục đích gì?",
        max_tokens=512,
    )

    assert res.provider_id == "ollama"
    assert res.model_id == "deepseek-r1:8b"
    assert res.language == "vi"
    assert res.language_validated is True
    assert "<think>" not in res.answer_text.lower()
    assert not any("\u4e00" <= ch <= "\u9fff" for ch in res.answer_text)
    assert len(res.answer_text.strip()) > 10
    assert provider.accountant.total_cost_usd == 0.0


def test_live_deepseek_english_switching():
    provider = _require_live_ollama()
    engine = DeepSeekReasoningEngine(llm_provider=provider, max_language_retries=2)
    res = engine.reason(
        query="Kiểm tra lô LOT-EN-99, respond strictly in English in one short sentence.",
        max_tokens=512,
    )

    assert res.language == "en"
    assert res.language_validated is True
    assert "<think>" not in res.answer_text.lower()
    assert not any("\u4e00" <= ch <= "\u9fff" for ch in res.answer_text)
    assert len(res.answer_text.strip()) > 10


def test_live_deepseek_streaming_and_non_streaming():
    provider = _require_live_ollama()
    req = LLMRequest(
        request_id="live_stream_1",
        messages=[LLMMessage(role=LLMRole.USER, content="Trả lời đúng 1 câu ngắn bằng tiếng Việt: Lô TEST-01 đang được kiểm tra.")],
        system_instruction=LanguageController().build_system_prompt(
            LanguageController().resolve_target_language("Trả lời tiếng Việt")
        ),
        parameters=LLMGenerationParams(temperature=0.0, max_tokens=512),
        timeout_seconds=180.0,
    )
    chunks = list(provider.stream_generate(req))
    assert len(chunks) >= 2
    assert chunks[-1].done is True
    full_text = "".join(c.delta_content for c in chunks)
    assert len(full_text.strip()) > 5
    assert not any("\u4e00" <= ch <= "\u9fff" for ch in full_text)


def test_live_deepseek_async_inference():
    provider = _require_live_ollama()

    async def run():
        req = LLMRequest(
            request_id="live_async_1",
            messages=[LLMMessage(role=LLMRole.USER, content="Respond in one short English sentence: Batch A1 check ready.")],
            parameters=LLMGenerationParams(temperature=0.0, max_tokens=384),
            timeout_seconds=180.0,
        )
        return await provider.agenerate(req)

    resp = asyncio.run(run())
    assert resp.provider_id == "ollama"
    assert len(resp.content.strip()) > 3


def test_live_deepseek_structured_json_output():
    provider = _require_live_ollama()
    req = LLMRequest(
        request_id="live_json_1",
        messages=[LLMMessage(
            role=LLMRole.USER,
            content='Return ONLY this exact JSON object: {"product_code": "LOT-77", "status": "verified"}',
        )],
        parameters=LLMGenerationParams(temperature=0.0, max_tokens=512, response_format="json_object"),
        timeout_seconds=180.0,
    )
    resp = provider.generate(req)
    obj = json.loads(resp.content)
    validated = LiveSafetySummarySchema.model_validate(obj)
    assert validated.product_code == "LOT-77"


def test_live_deepseek_tool_execution_and_policy_gate_preservation():
    provider = _require_live_ollama()
    repo = InMemoryEvidenceRepository()
    repo.save(EvidenceRecord(
        evidence_id="ev_live_recall_77",
        source_id="src_gov_vn",
        publisher="Cục An toàn thực phẩm",
        entity_type="recall_notice",
        lot_or_barcode="LOT-LIVE-77",
        raw_artifact_hash="d" * 64,
        review_status=ReviewStatus.PUBLISHED,
        extracted_fields={"status": "recalled", "affected_lots": ["LOT-LIVE-77"]},
    ))
    tool_reg = ToolRegistry()
    tool_reg.register(RAGRetrievalTool(evidence_repository=repo))
    engine = DeepSeekReasoningEngine(
        llm_provider=provider,
        tool_registry=tool_reg,
        policy_gate=PolicyGateEngine(),
        max_steps=2,
    )
    res = engine.reason(
        query="Hãy gọi công cụ rag_retrieval để tra cứu lot_or_barcode='LOT-LIVE-77' rồi tóm tắt kết quả bằng tiếng Việt.",
        enable_tools=True,
        tenant_id="tenant_live_test",
        max_tokens=384,
    )
    assert res.tool_calls_executed >= 1
    assert res.tool_results[0]["tool_name"] == "rag_retrieval"
    assert res.tool_results[0]["success"] is True
    assert res.language == "vi"
    assert not any("\u4e00" <= ch <= "\u9fff" for ch in res.answer_text)

    # Even alongside live Ollama, PolicyGate blocks fabricated citations fail-closed
    gate = PolicyGateEngine()
    blocked = gate.evaluate(
        candidate_answer=GroundedAnswer(
            answer_id="ans_live_ungrounded",
            summary="Lô LOT-FAKE an toàn 100%.",
            claims=[
                SynthesizedClaim(
                    claim_id="c1",
                    claim_type=ClaimType.FACT,
                    text="Lô LOT-FAKE đạt chuẩn an toàn.",
                    evidence_ids=["ev_phantom_deepseek"],
                )
            ],
            citations=[
                GroundedCitation(
                    evidence_id="ev_phantom_deepseek",
                    source_id="src_fake",
                    publisher="Unknown",
                    excerpt="Fabricated citation",
                )
            ],
            match_status=MatchStatus.EXACT_MATCH,
            confidence_score=0.95,
            abstention=False,
            language="vi",
        ),
        evidence_registry=[],
        user_query_context={"user_query": "LOT-FAKE", "user_lot": "LOT-FAKE"},
    )
    assert blocked.publication_recommendation.value == "block"


def test_live_staging_app_health_llm_local_mode():
    _require_live_ollama()
    CentralModelManager.reset()
    with TestClient(app) as client:
        resp = client.get("/health/llm")
        assert resp.status_code == 200
        data = resp.json()
        assert data["provider_id"] == "ollama"
        assert data["model_id"] == "deepseek-r1:8b"
        assert data["local_only"] is True
        assert data["ollama_reachable"] is True
        assert data["model_available"] is True
        assert data["active_mode"] == "LOCAL_OLLAMA"
        assert data["router"] == "ModelTaskRouter"
        assert data["circuit_breaker"] == "CLOSED"
