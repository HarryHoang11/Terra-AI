"""Typed Safe Tool Registry for Compound AI Task Execution (Phase 6).

Implements:
1. Strict ToolRegistry enforcing allowlist-only execution (zero arbitrary shell or exec).
2. Input argument schema validation using Pydantic.
3. Structured ToolResult with transient error detection for resilient retry logic.
4. Dedicated safe tools:
   - RAGRetrievalTool: Queries evidence repository by lot, barcode, entity ID, or vector.
   - OCRInspectionTool: Runs SafeImageValidator + VisionExtractionService to create EvidenceRecord.
   - WebSearchFetcherTool: Outbound HTTP fetcher with SSRF prevention and size bounding.
   - PolicyCheckTool: Standalone policy gate verification against candidate claims and citations.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
import base64
import inspect
import logging
import os
from pathlib import Path
import time
from typing import Any, Dict, List, Optional, Type
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from packages.orchestrator.publisher import DatabaseConnectionError
from packages.schemas.answer import GroundedAnswer
from packages.schemas.evidence import EvidenceRecord, ReviewStatus
from packages.schemas.extraction import ExtractionLanguage
from packages.schemas.reasoning import RiskTier, ToolMetadata
from packages.schemas.verification import VerificationResult
from packages.security.http_fetcher import (
    FetchResult,
    FetchTimeoutError,
    HTTPFetchError,
    ResponseTooLargeError,
    SSRFSecurityViolation,
    SafeHTTPFetcher,
)
from services.verifier.policy_gate import PolicyGateEngine
from services.vision.extraction import (
    BaseOCREngine,
    ImageValidationError,
    MockOCREngine,
    OCREngineUnavailableError,
    SafeImageValidator,
    VisionExtractionService,
)

logger = logging.getLogger(__name__)


class ToolResult(BaseModel):
    """Normalized structured outcome returned by any tool execution."""
    model_config = ConfigDict(extra="forbid")

    tool_name: str = Field(..., description="Name of the executed tool.")
    success: bool = Field(..., description="Whether tool execution completed successfully.")
    data: Optional[Dict[str, Any]] = Field(default=None, description="Structured verified output payload.")
    error: Optional[str] = Field(default=None, description="Diagnostic error message if failed.")
    is_transient_error: bool = Field(
        default=False,
        description="True if the error was transient (timeout, network hiccup) and eligible for retry.",
    )
    latency_ms: float = Field(default=0.0, description="Execution time in milliseconds.")
    evidence_records: List[EvidenceRecord] = Field(
        default_factory=list,
        description="Evidence records produced or retrieved by this tool.",
    )


class BaseTool(ABC):
    """Abstract base contract for all registered agent tools."""

    name: str
    description: str
    input_model: Optional[Type[BaseModel]] = None
    output_model: Optional[Type[BaseModel]] = None
    is_idempotent: bool = True
    required_permissions: tuple[str, ...] = ("read",)
    risk_classification: str = "low"
    default_timeout_seconds: float = 10.0
    expected_output_type: str = "json"
    cost_tier: str = "low"
    capabilities: tuple[str, ...] = ()

    def check_availability(self) -> tuple[bool, Optional[str]]:
        """Report runtime readiness status for tool selection."""
        return True, None

    def get_metadata(self) -> ToolMetadata:
        """Expose structured tool descriptor for decomposition, selection, and validation."""
        in_schema = (
            self.input_model.model_json_schema()
            if (self.input_model is not None and self.input_model is not BaseModel)
            else {}
        )
        out_schema = (
            self.output_model.model_json_schema()
            if (self.output_model is not None and self.output_model is not BaseModel)
            else {}
        )
        avail, reason = self.check_availability()
        return ToolMetadata(
            tool_name=self.name,
            description=self.description,
            input_schema=in_schema,
            output_schema=out_schema,
            required_permissions=list(self.required_permissions),
            risk_classification=RiskTier(self.risk_classification),
            timeout_seconds=float(self.default_timeout_seconds),
            available=bool(avail),
            availability_reason=reason,
            expected_output_type=self.expected_output_type,
            cost_tier=self.cost_tier if self.cost_tier in ("low", "medium", "high") else "low",
            is_idempotent=bool(self.is_idempotent),
            capabilities=list(self.capabilities),
        )

    def validate_output(self, data: Optional[Dict[str, Any]]) -> tuple[bool, Optional[str]]:
        """Validate executed tool data against declared `output_model` when configured."""
        if self.output_model is None or data is None:
            return True, None
        try:
            self.output_model.model_validate(data)
            return True, None
        except ValidationError as exc:
            return False, f"Tool '{self.name}' output schema validation failed: {exc}"

    @abstractmethod
    def run(self, tool_input: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ToolResult:
        """Execute the tool logic safely."""
        pass


# ============================================================================
# 1. RAG Retrieval Tool
# ============================================================================

class RAGRetrievalInput(BaseModel):
    """Input parameters for evidence retrieval."""
    model_config = ConfigDict(extra="forbid")

    lot_or_barcode: Optional[str] = Field(default=None, description="Lot number or barcode to look up.")
    evidence_ids: Optional[List[str]] = Field(default=None, description="List of explicit evidence IDs to retrieve.")
    entity_id: Optional[str] = Field(default=None, description="Entity identifier (product SKU, manufacturer ID).")
    embedding: Optional[List[float]] = Field(default=None, description="Vector embedding for semantic nearest-neighbor search.")
    query_text: Optional[str] = Field(default=None, description="Semantic text query to embed and search.")
    top_k: int = Field(default=5, ge=1, le=50, description="Maximum number of records to return.")


class RAGRetrievalTool(BaseTool):
    """Safe tool for querying the evidence database or in-memory repository."""

    name = "rag_retrieval"
    description = "Retrieves authoritative evidence records by lot number, barcode, entity ID, or vector similarity."
    input_model = RAGRetrievalInput
    required_permissions = ("read", "evidence:read")
    risk_classification = "low"
    default_timeout_seconds = 10.0
    expected_output_type = "evidence_list"
    cost_tier = "low"
    capabilities = ("recall_lookup", "lot_traceability", "barcode_lookup", "evidence_retrieval")

    def check_availability(self) -> tuple[bool, Optional[str]]:
        if self.repository is None:
            return False, "Evidence repository not configured."
        return True, None

    def __init__(
        self,
        evidence_repository: Optional[Any] = None,
        embedding_provider: Optional[Any] = None,
    ):
        if evidence_repository is None:
            from services.retrieval.repository_contract import InMemoryEvidenceRepository
            evidence_repository = InMemoryEvidenceRepository()
        self.repository = evidence_repository
        self.embedding_provider = embedding_provider

    def run(self, tool_input: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ToolResult:
        t0 = time.perf_counter()
        try:
            validated = self.input_model.model_validate(tool_input)
        except ValidationError as val_err:
            return ToolResult(
                tool_name=self.name,
                success=False,
                error=f"Invalid tool arguments: {val_err}",
                is_transient_error=False,
                latency_ms=(time.perf_counter() - t0) * 1000,
            )

        req_tenant = (context or {}).get("tenant_id") if isinstance(context, dict) else None

        def _call_repo(fn: Any, *args: Any, **kwargs: Any) -> Any:
            if req_tenant is not None:
                try:
                    sig = inspect.signature(fn)
                    if "tenant_id" in sig.parameters or any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()):
                        kwargs["tenant_id"] = req_tenant
                except (TypeError, ValueError):
                    pass
            return fn(*args, **kwargs)

        records: List[EvidenceRecord] = []
        try:
            if validated.evidence_ids:
                if hasattr(self.repository, "get_records_by_ids"):
                    records.extend(_call_repo(self.repository.get_records_by_ids, validated.evidence_ids))
            elif validated.lot_or_barcode:
                if hasattr(self.repository, "find_by_lot_or_barcode"):
                    records.extend(_call_repo(self.repository.find_by_lot_or_barcode, validated.lot_or_barcode))
                elif hasattr(self.repository, "_store"):
                    for r in self.repository._store.values():
                        r_ten = getattr(r, "tenant_id", None)
                        if req_tenant and r_ten and r_ten != req_tenant:
                            continue
                        if r.lot_or_barcode == validated.lot_or_barcode:
                            records.append(r)
            elif validated.entity_id:
                if hasattr(self.repository, "find_by_entity_id"):
                    records.extend(_call_repo(self.repository.find_by_entity_id, validated.entity_id))
            elif validated.embedding and hasattr(self.repository, "search_by_vector"):
                vector_matches = _call_repo(self.repository.search_by_vector, validated.embedding, top_k=validated.top_k)
                records.extend([rec for rec, _ in vector_matches])
            elif validated.query_text:
                if self.embedding_provider is not None:
                    emb_vec = self.embedding_provider.embed_text(validated.query_text)
                    if hasattr(self.repository, "search_by_vector"):
                        vector_matches = _call_repo(self.repository.search_by_vector, emb_vec.values, top_k=validated.top_k)
                        records.extend([rec for rec, _ in vector_matches])

            latency = (time.perf_counter() - t0) * 1000
            return ToolResult(
                tool_name=self.name,
                success=True,
                data={
                    "count": len(records),
                    "evidence_ids": [r.evidence_id for r in records],
                },
                latency_ms=latency,
                evidence_records=records,
            )
        except DatabaseConnectionError as db_err:
            return ToolResult(
                tool_name=self.name,
                success=False,
                error=f"Database connection error: {db_err}",
                is_transient_error=True,
                latency_ms=(time.perf_counter() - t0) * 1000,
            )
        except Exception as exc:
            return ToolResult(
                tool_name=self.name,
                success=False,
                error=f"Retrieval error: {exc}",
                is_transient_error=False,
                latency_ms=(time.perf_counter() - t0) * 1000,
            )


# ============================================================================
# 2. OCR Inspection Tool
# ============================================================================

class OCRInspectionInput(BaseModel):
    """Input parameters for OCR image inspection."""
    model_config = ConfigDict(extra="forbid")

    image_path: Optional[str] = Field(default=None, description="Absolute or relative path to image file.")
    image_bytes_base64: Optional[str] = Field(default=None, description="Base64-encoded raw image bytes.")
    language: str = Field(default="vi", description="OCR language hint: 'vi' or 'en'.")
    source_id: str = Field(default="src_ocr_inspection", description="Source reference identifier.")
    publisher: str = Field(default="Terra AI Vision Service", description="Entity that produced this observation.")


class OCRInspectionTool(BaseTool):
    """Safe tool for running computer vision and OCR extraction on packaging images."""

    name = "ocr_inspection"
    description = "Safely inspects packaging images to extract lot numbers, barcodes, expiration dates, and ingredients."
    input_model = OCRInspectionInput
    required_permissions = ("read", "vision:ocr")
    risk_classification = "elevated"
    default_timeout_seconds = 15.0
    expected_output_type = "ocr_extraction"
    cost_tier = "medium"
    capabilities = ("packaging_ocr", "image_inspection", "identifier_extraction")

    def check_availability(self) -> tuple[bool, Optional[str]]:
        if self.ocr_engine is None:
            return False, "OCR engine unavailable."
        return True, None

    def __init__(self, ocr_engine: Optional[BaseOCREngine] = None):
        self.ocr_engine = ocr_engine or MockOCREngine()

    def run(self, tool_input: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ToolResult:
        t0 = time.perf_counter()
        try:
            validated = self.input_model.model_validate(tool_input)
        except ValidationError as val_err:
            return ToolResult(
                tool_name=self.name,
                success=False,
                error=f"Invalid OCR tool arguments: {val_err}",
                is_transient_error=False,
                latency_ms=(time.perf_counter() - t0) * 1000,
            )

        raw_bytes: bytes = b""
        if validated.image_bytes_base64:
            try:
                raw_bytes = base64.b64decode(validated.image_bytes_base64)
            except Exception as dec_err:
                return ToolResult(
                    tool_name=self.name,
                    success=False,
                    error=f"Invalid base64 payload: {dec_err}",
                    is_transient_error=False,
                    latency_ms=(time.perf_counter() - t0) * 1000,
                )
        elif validated.image_path:
            p = Path(validated.image_path)
            if not p.exists() or not p.is_file():
                return ToolResult(
                    tool_name=self.name,
                    success=False,
                    error=f"Image file not found: {validated.image_path}",
                    is_transient_error=False,
                    latency_ms=(time.perf_counter() - t0) * 1000,
                )
            try:
                raw_bytes = SafeImageValidator.validate_file(p)
            except ImageValidationError as img_err:
                return ToolResult(
                    tool_name=self.name,
                    success=False,
                    error=f"Image security validation failed: {img_err}",
                    is_transient_error=False,
                    latency_ms=(time.perf_counter() - t0) * 1000,
                )
        else:
            return ToolResult(
                tool_name=self.name,
                success=False,
                error="Must provide either image_path or image_bytes_base64.",
                is_transient_error=False,
                latency_ms=(time.perf_counter() - t0) * 1000,
            )

        try:
            lang_enum = ExtractionLanguage.VI if validated.language.lower() == "vi" else ExtractionLanguage.EN
            extraction, engine_res = VisionExtractionService.extract_from_image(
                image_bytes=raw_bytes,
                engine=self.ocr_engine,
                language=lang_enum,
            )
            evidence_rec = VisionExtractionService.build_evidence_record(
                extraction=extraction,
                source_id=validated.source_id,
                publisher=validated.publisher,
                raw_image_bytes=raw_bytes,
            )

            latency = (time.perf_counter() - t0) * 1000
            return ToolResult(
                tool_name=self.name,
                success=True,
                data={
                    "raw_ocr_text": extraction.raw_ocr_text,
                    "extracted_fields": extraction.extracted_fields.model_dump(),
                    "needs_human_review": extraction.needs_human_review,
                    "warnings": extraction.warnings,
                    "evidence_id": evidence_rec.evidence_id,
                },
                latency_ms=latency,
                evidence_records=[evidence_rec],
            )
        except OCREngineUnavailableError as unavail_err:
            return ToolResult(
                tool_name=self.name,
                success=False,
                error=f"OCR engine temporarily unavailable: {unavail_err}",
                is_transient_error=True,
                latency_ms=(time.perf_counter() - t0) * 1000,
            )
        except Exception as exc:
            return ToolResult(
                tool_name=self.name,
                success=False,
                error=f"OCR extraction failed: {exc}",
                is_transient_error=False,
                latency_ms=(time.perf_counter() - t0) * 1000,
            )


# ============================================================================
# 3. Web Search & Outbound Fetcher Tool (SSRF Hardened)
# ============================================================================

class WebFetcherInput(BaseModel):
    """Input parameters for outbound HTTP fetching."""
    model_config = ConfigDict(extra="forbid")

    url: str = Field(..., description="Target HTTPS or HTTP URL to fetch.")
    timeout_seconds: float = Field(default=10.0, ge=0.5, le=30.0, description="Socket connect/read timeout.")
    max_bytes: int = Field(default=5 * 1024 * 1024, ge=1024, le=10 * 1024 * 1024, description="Response byte ceiling.")


class WebSearchFetcherTool(BaseTool):
    """Safe outbound HTTP fetcher strictly blocking private, loopback, and cloud metadata targets."""

    name = "web_fetcher"
    description = "Fetches external web resources with mandatory SSRF protection, redirect auditing, and byte caps."
    input_model = WebFetcherInput
    required_permissions = ("read", "network:egress")
    risk_classification = "high"
    default_timeout_seconds = 15.0
    expected_output_type = "untrusted_web_text"
    cost_tier = "medium"
    capabilities = ("external_web_retrieval", "regulatory_notice_fetch")

    def check_availability(self) -> tuple[bool, Optional[str]]:
        if self.fetcher is None:
            return False, "HTTP fetcher not configured."
        return True, None

    def __init__(self, http_fetcher: Optional[SafeHTTPFetcher] = None):
        self.fetcher = http_fetcher or SafeHTTPFetcher()

    def run(self, tool_input: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ToolResult:
        t0 = time.perf_counter()
        try:
            validated = self.input_model.model_validate(tool_input)
        except ValidationError as val_err:
            return ToolResult(
                tool_name=self.name,
                success=False,
                error=f"Invalid web fetcher arguments: {val_err}",
                is_transient_error=False,
                latency_ms=(time.perf_counter() - t0) * 1000,
            )

        try:
            fetch_res: FetchResult = self.fetcher.fetch(
                url=validated.url,
                timeout=validated.timeout_seconds,
                max_bytes=validated.max_bytes,
            )

            # Convert response body safely to text and isolate against prompt injection
            text_content = ""
            try:
                text_content = fetch_res.body.decode("utf-8", errors="replace")
            except Exception:
                text_content = f"<Binary data of size {fetch_res.content_length} bytes>"

            from packages.orchestrator.reasoning_engine import sanitize_untrusted_tool_output

            safe_preview = sanitize_untrusted_tool_output("web_fetcher", text_content, max_chars=2000)
            if "[UNTRUSTED_DIRECTIVE_STRIPPED]" in safe_preview:
                logger.warning("SECURITY_AUDIT: Stripped untrusted instruction pattern from fetched URL %s", fetch_res.final_url)

            latency = (time.perf_counter() - t0) * 1000
            return ToolResult(
                tool_name=self.name,
                success=True,
                data={
                    "status_code": fetch_res.status_code,
                    "final_url": fetch_res.final_url,
                    "content_length": fetch_res.content_length,
                    "text_preview": safe_preview,
                },
                latency_ms=latency,
            )
        except SSRFSecurityViolation as ssrf_err:
            # P0 Security: Permanent violation
            return ToolResult(
                tool_name=self.name,
                success=False,
                error=f"SSRF violation blocked: {ssrf_err}",
                is_transient_error=False,
                latency_ms=(time.perf_counter() - t0) * 1000,
            )
        except ResponseTooLargeError as size_err:
            return ToolResult(
                tool_name=self.name,
                success=False,
                error=f"Response exceeded size limit: {size_err}",
                is_transient_error=False,
                latency_ms=(time.perf_counter() - t0) * 1000,
            )
        except FetchTimeoutError as timeout_err:
            # Transient error: can retry
            return ToolResult(
                tool_name=self.name,
                success=False,
                error=f"Fetch timeout: {timeout_err}",
                is_transient_error=True,
                latency_ms=(time.perf_counter() - t0) * 1000,
            )
        except HTTPFetchError as http_err:
            # General network errors might be transient
            return ToolResult(
                tool_name=self.name,
                success=False,
                error=f"HTTP communication error: {http_err}",
                is_transient_error=True,
                latency_ms=(time.perf_counter() - t0) * 1000,
            )
        except Exception as exc:
            return ToolResult(
                tool_name=self.name,
                success=False,
                error=f"Unexpected fetch error: {exc}",
                is_transient_error=False,
                latency_ms=(time.perf_counter() - t0) * 1000,
            )


# ============================================================================
# 4. Policy Check Tool
# ============================================================================

class PolicyCheckInput(BaseModel):
    """Input parameters for policy gate evaluation."""
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    candidate_answer: Optional[GroundedAnswer] = Field(default=None, description="Grounded answer candidate to verify.")
    evidence_records: List[EvidenceRecord] = Field(default_factory=list, description="Evidence records cited or provided.")
    user_query_context: Dict[str, Any] = Field(
        default_factory=dict,
        alias="query_context",
        description="Context such as user lot or barcode.",
    )
    target_domains: Optional[List[str]] = Field(default=None, description="Target domains being validated.")


class PolicyCheckTool(BaseTool):
    """Safe tool that runs deterministic code-level verification via PolicyGateEngine."""

    name = "policy_check"
    description = "Evaluates candidate answer claims and citations against independent deterministic policy gates."
    input_model = PolicyCheckInput
    required_permissions = ("read", "policy:verify")
    risk_classification = "low"
    default_timeout_seconds = 5.0
    expected_output_type = "verification_result"
    cost_tier = "low"
    capabilities = ("policy_verification", "citation_audit", "publication_gate")

    def __init__(self, policy_gate: Optional[PolicyGateEngine] = None):
        self.policy_gate = policy_gate or PolicyGateEngine()

    def run(self, tool_input: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ToolResult:
        t0 = time.perf_counter()
        try:
            validated = self.input_model.model_validate(tool_input)
        except ValidationError as val_err:
            return ToolResult(
                tool_name=self.name,
                success=False,
                error=f"Invalid policy check arguments: {val_err}",
                is_transient_error=False,
                latency_ms=(time.perf_counter() - t0) * 1000,
            )

        try:
            if validated.candidate_answer is None:
                # Pre-execution / auth check mode
                return ToolResult(
                    tool_name=self.name,
                    success=True,
                    data={
                        "can_publish": False,
                        "action": "pre_check_approved",
                        "verdict": "approved",
                        "target_domains": validated.target_domains or [],
                    },
                    latency_ms=(time.perf_counter() - t0) * 1000,
                )

            # Run code-level policy check
            code_result = self.policy_gate.evaluate(
                candidate_answer=validated.candidate_answer,
                evidence_registry=validated.evidence_records,
                user_query_context=validated.user_query_context,
            )
            can_pub = (code_result.publication_recommendation.value == "publish")

            latency = (time.perf_counter() - t0) * 1000
            return ToolResult(
                tool_name=self.name,
                success=True,
                data={
                    "can_publish": can_pub,
                    "action": code_result.publication_recommendation.value,
                    "verdict": code_result.decision.value,
                    "issues": [i.model_dump() for i in code_result.issues],
                    "checks": code_result.checks.model_dump(),
                },
                latency_ms=latency,
            )
        except Exception as exc:
            return ToolResult(
                tool_name=self.name,
                success=False,
                error=f"Policy gate evaluation error: {exc}",
                is_transient_error=False,
                latency_ms=(time.perf_counter() - t0) * 1000,
            )


# ============================================================================
# 5. Cross-Domain Multi-Evidence Reasoning Tool (Phase 12C)
# ============================================================================

class CrossDomainReasoningInput(BaseModel):
    """Input parameters for cross-domain evidence reasoning."""
    model_config = ConfigDict(extra="forbid")

    query_id: str = Field(..., description="Query correlation ID.")
    target_domains: List[str] = Field(..., min_length=1, description="Domains to evaluate.")
    evidence_ids: Optional[List[str]] = Field(default=None, description="Explicit evidence IDs to evaluate.")
    evidence_records: Optional[List[Any]] = Field(default=None, description="Directly provided evidence records.")
    requester_user_id: Optional[str] = Field(default=None, description="User ID for health privacy isolation.")
    requester_role: str = Field(default="user", description="Requester role for access control.")
    candidate_claims: Optional[List[str]] = Field(default=None, description="Candidate assertions to test.")


class CrossDomainReasoningTool(BaseTool):
    """Correlates evidence across Product, Health, Environment, and Substance domains."""

    name = "cross_domain_reasoning"
    description = "Correlates multi-domain evidence, detects conflicts, and evaluates uncertainties safely."
    input_model = CrossDomainReasoningInput
    required_permissions = ("read", "evidence:correlate")
    risk_classification = "elevated"
    default_timeout_seconds = 15.0
    expected_output_type = "cross_domain_assessment"
    cost_tier = "medium"
    capabilities = ("conflict_detection", "cross_domain_correlation", "uncertainty_evaluation")

    def __init__(
        self,
        reasoning_engine: Optional[Any] = None,
        evidence_repository: Optional[Any] = None,
    ):
        self.reasoning_engine = reasoning_engine
        self.evidence_repository = evidence_repository

    def run(self, tool_input: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ToolResult:
        t0 = time.perf_counter()
        try:
            params = self.input_model.model_validate(tool_input)
        except ValidationError as val_err:
            return ToolResult(
                tool_name=self.name,
                success=False,
                error=f"Invalid arguments for {self.name}: {val_err}",
                is_transient_error=False,
                latency_ms=(time.perf_counter() - t0) * 1000,
            )

        try:
            from packages.schemas.domain import DomainID
            from packages.schemas.unified_evidence import UnifiedEvidenceRecord
            from services.reasoning.engine import CrossDomainReasoningEngine

            engine = self.reasoning_engine or CrossDomainReasoningEngine()
            _ENV_TYPES = {"air_quality", "water_quality", "soil_quality", "ambient_monitoring", "pollutant_reading"}

            def _coerce_unified(item: Any) -> UnifiedEvidenceRecord:
                """Convert legacy or dict evidence safely into UnifiedEvidenceRecord."""
                if isinstance(item, UnifiedEvidenceRecord):
                    return item
                if isinstance(item, EvidenceRecord):
                    normalized = (
                        item.model_copy(update={"entity_type": "recall_notice"})
                        if item.entity_type == "product_recall"
                        else item
                    )
                    if normalized.entity_type in _ENV_TYPES:
                        obs = normalized.published_at or normalized.fetched_at
                        return UnifiedEvidenceRecord.from_legacy(
                            normalized, domain=DomainID.ENVIRONMENT, observed_at=obs
                        )
                    return UnifiedEvidenceRecord.from_legacy(normalized)
                if isinstance(item, dict):
                    raw = dict(item)
                    if raw.get("entity_type") == "product_recall":
                        raw["entity_type"] = "recall_notice"
                    return UnifiedEvidenceRecord.model_validate(raw)
                return UnifiedEvidenceRecord.from_legacy(item)

            # Resolve records: either directly provided, fetched from repository, or from context
            records: List[UnifiedEvidenceRecord] = []
            raw_source: Optional[List[Any]] = None
            if params.evidence_records:
                raw_source = list(params.evidence_records)
            elif params.evidence_ids and self.evidence_repository:
                raw_source = list(self.evidence_repository.get_records_by_ids(params.evidence_ids))
            elif context and "evidence_records" in context:
                raw_source = list(context["evidence_records"])

            if raw_source:
                records = [_coerce_unified(item) for item in raw_source]

            assessment = engine.assess(
                query_id=params.query_id,
                target_domains=params.target_domains,
                evidence_records=records,
                requester_user_id=params.requester_user_id or (context.get("user_id") if context else None),
                requester_role=params.requester_role or (context.get("user_role") if context else "user"),
                candidate_claims=params.candidate_claims,
            )

            latency = (time.perf_counter() - t0) * 1000
            return ToolResult(
                tool_name=self.name,
                success=True,
                data=assessment.model_dump(),
                evidence_records=records,
                latency_ms=latency,
            )
        except Exception as exc:
            return ToolResult(
                tool_name=self.name,
                success=False,
                error=f"Cross-domain reasoning error: {exc}",
                is_transient_error=False,
                latency_ms=(time.perf_counter() - t0) * 1000,
            )


# ============================================================================
# 6. Multi-Domain Hybrid Retrieval Tool (Phase 12D)
# ============================================================================

class HybridRetrievalInput(BaseModel):
    """Input parameters for multi-domain hybrid evidence retrieval."""
    model_config = ConfigDict(extra="forbid")

    domains: List[str] = Field(..., min_length=1, description="Target domain IDs to query.")
    query: Optional[str] = Field(default=None, description="Free-text query or keyword search.")
    lot_or_barcodes: Optional[List[str]] = Field(default=None, description="Product batch lots or barcodes.")
    entity_ids: Optional[List[str]] = Field(default=None, description="Explicit entity IDs.")
    substance_ids: Optional[List[str]] = Field(default=None, description="Substance identifiers or CAS/INS.")
    user_id: Optional[str] = Field(default=None, description="Target user ID for personalized/health retrieval.")
    requester_user_id: Optional[str] = Field(default=None, description="Authenticated requester user ID.")
    requester_role: str = Field(default="user", description="Requester role (user, auditor, system).")
    top_k: int = Field(default=10, ge=1, le=100, description="Maximum total records to return.")
    filter_expired_data: bool = Field(default=True, description="Filter out expired observations.")


class HybridRetrievalTool(BaseTool):
    """Retrieves evidence across Product, Health, Environment, and Substance domains."""

    name = "hybrid_retrieval"
    description = "Executes multi-domain hybrid retrieval respecting tenant isolation and temporal freshness."
    input_model = HybridRetrievalInput
    required_permissions = ("read", "evidence:read")
    risk_classification = "low"
    default_timeout_seconds = 15.0
    expected_output_type = "hybrid_evidence_list"
    cost_tier = "medium"
    capabilities = ("multi_domain_retrieval", "environmental_lookup", "substance_lookup", "recall_lookup")

    def __init__(
        self,
        pipeline: Optional[Any] = None,
        evidence_repository: Optional[Any] = None,
    ):
        self.pipeline = pipeline
        self.evidence_repository = evidence_repository

    def run(self, tool_input: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ToolResult:
        t0 = time.perf_counter()
        try:
            params = self.input_model.model_validate(tool_input)
        except ValidationError as val_err:
            return ToolResult(
                tool_name=self.name,
                success=False,
                error=f"Invalid arguments for {self.name}: {val_err}",
                is_transient_error=False,
                latency_ms=(time.perf_counter() - t0) * 1000,
            )

        try:
            from packages.schemas.domain import DomainID
            from services.retrieval.hybrid_retrieval import (
                HybridRetrievalPipeline,
                HybridRetrievalRequest,
                RetrievalMode,
            )

            pipeline = self.pipeline
            if pipeline is None:
                pipeline = HybridRetrievalPipeline(repository=self.evidence_repository)

            domain_enums: List[DomainID] = []
            for d in params.domains:
                try:
                    domain_enums.append(DomainID(d.lower()))
                except ValueError:
                    return ToolResult(
                        tool_name=self.name,
                        success=False,
                        error=f"Unrecognized domain '{d}'.",
                        is_transient_error=False,
                        latency_ms=(time.perf_counter() - t0) * 1000,
                    )

            # Resolve requester user ID from params or context
            req_uid = params.requester_user_id or (context.get("user_id") if context else None)
            target_uid = params.user_id or req_uid

            req = HybridRetrievalRequest(
                query=params.query,
                domains=domain_enums,
                entity_ids=params.entity_ids,
                substance_ids=params.substance_ids,
                lot_or_barcodes=params.lot_or_barcodes,
                user_id=target_uid,
                requester_user_id=req_uid,
                requester_role=params.requester_role or (context.get("user_role") if context else "user"),
                top_k=params.top_k,
                filter_expired_data=params.filter_expired_data,
                retrieval_modes=[RetrievalMode.EXACT_IDENTIFIER, RetrievalMode.METADATA_FILTER],
            )

            result = pipeline.retrieve(req)
            latency = (time.perf_counter() - t0) * 1000

            return ToolResult(
                tool_name=self.name,
                success=True,
                data=result.model_dump(),
                evidence_records=result.evidence_records,
                latency_ms=latency,
            )
        except Exception as exc:
            return ToolResult(
                tool_name=self.name,
                success=False,
                error=f"Hybrid retrieval error: {exc}",
                is_transient_error=False,
                latency_ms=(time.perf_counter() - t0) * 1000,
            )


# ============================================================================
# 7. Exposure Assessment Tool (Phase 12E)
# ============================================================================

class ExposureAssessmentInput(BaseModel):
    """Input parameters for exposure assessment."""
    model_config = ConfigDict(extra="forbid")

    scenario: Any = Field(..., description="Exposure scenario containing pathways and parameters.")
    reference_value: Optional[Any] = Field(default=None, description="Authoritative reference value.")


class ExposureAssessmentTool(BaseTool):
    """Safe tool that calculates standards-based human and environmental exposure."""

    name = "exposure_assessment"
    description = "Calculates human and environmental exposure doses and concentrations with uncertainty preservation."
    input_model = ExposureAssessmentInput
    required_permissions = ("read", "exposure:compute")
    risk_classification = "low"
    default_timeout_seconds = 10.0
    expected_output_type = "exposure_assessment"
    cost_tier = "low"
    capabilities = ("exposure_calculation", "dose_modeling", "environmental_threshold")

    def __init__(self, exposure_engine: Optional[Any] = None):
        self.exposure_engine = exposure_engine

    def run(self, tool_input: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ToolResult:
        t0 = time.perf_counter()
        try:
            params = self.input_model.model_validate(tool_input)
        except ValidationError as val_err:
            return ToolResult(
                tool_name=self.name,
                success=False,
                error=f"Invalid arguments for {self.name}: {val_err}",
                is_transient_error=False,
                latency_ms=(time.perf_counter() - t0) * 1000,
            )

        try:
            from packages.schemas.exposure import ExposureScenario, ToxicologicalReferenceValue
            from services.exposure.engine import ExposureAssessmentEngine

            engine = self.exposure_engine or ExposureAssessmentEngine()
            sc = params.scenario if isinstance(params.scenario, ExposureScenario) else ExposureScenario.model_validate(params.scenario)
            ref = None
            if params.reference_value:
                ref = params.reference_value if isinstance(params.reference_value, ToxicologicalReferenceValue) else ToxicologicalReferenceValue.model_validate(params.reference_value)

            assessment = engine.assess(
                scenario=sc,
                reference_value=ref,
            )

            latency = (time.perf_counter() - t0) * 1000
            return ToolResult(
                tool_name=self.name,
                success=True,
                data=assessment.model_dump(),
                evidence_records=[],
                latency_ms=latency,
            )
        except Exception as exc:
            return ToolResult(
                tool_name=self.name,
                success=False,
                error=f"Exposure assessment calculation error: {exc}",
                is_transient_error=False,
                latency_ms=(time.perf_counter() - t0) * 1000,
            )


# ============================================================================
# 8. Quantitative Risk Assessment Tool (Phase 12E)
# ============================================================================

class RiskAssessmentInput(BaseModel):
    """Input parameters for quantitative risk characterization."""
    model_config = ConfigDict(extra="forbid")

    assessment: Any = Field(..., description="Backing exposure assessment.")
    reference_value: Optional[Any] = Field(default=None, description="Authoritative reference threshold.")
    slope_factor: Optional[float] = Field(default=None, description="Cancer slope factor if evaluating carcinogenic risk.")


class RiskAssessmentTool(BaseTool):
    """Safe tool that derives Hazard Quotients and toxicological risk characterizations."""

    name = "risk_assessment"
    description = "Characterizes non-cancer and cancer toxicological risks relative to authoritative health guidance values."
    input_model = RiskAssessmentInput
    required_permissions = ("read", "risk:compute")
    risk_classification = "low"
    default_timeout_seconds = 10.0
    expected_output_type = "risk_characterization"
    cost_tier = "low"
    capabilities = ("toxicology_risk", "hazard_quotient", "chemical_safety")

    def __init__(self, risk_engine: Optional[Any] = None):
        self.risk_engine = risk_engine

    def run(self, tool_input: Dict[str, Any], context: Optional[Dict[str, Any]] = None) -> ToolResult:
        t0 = time.perf_counter()
        try:
            params = self.input_model.model_validate(tool_input)
        except ValidationError as val_err:
            return ToolResult(
                tool_name=self.name,
                success=False,
                error=f"Invalid arguments for {self.name}: {val_err}",
                is_transient_error=False,
                latency_ms=(time.perf_counter() - t0) * 1000,
            )

        try:
            from packages.schemas.exposure import ExposureAssessment, ToxicologicalReferenceValue
            from services.exposure.risk_engine import RiskAssessmentEngine

            engine = self.risk_engine or RiskAssessmentEngine()
            ass = params.assessment if isinstance(params.assessment, ExposureAssessment) else ExposureAssessment.model_validate(params.assessment)
            ref = None
            if params.reference_value:
                ref = params.reference_value if isinstance(params.reference_value, ToxicologicalReferenceValue) else ToxicologicalReferenceValue.model_validate(params.reference_value)

            characterization = engine.characterize_risk(
                assessment=ass,
                reference_value=ref,
                slope_factor=params.slope_factor,
            )

            latency = (time.perf_counter() - t0) * 1000
            return ToolResult(
                tool_name=self.name,
                success=True,
                data=characterization.model_dump(),
                evidence_records=[],
                latency_ms=latency,
            )
        except Exception as exc:
            return ToolResult(
                tool_name=self.name,
                success=False,
                error=f"Risk characterization calculation error: {exc}",
                is_transient_error=False,
                latency_ms=(time.perf_counter() - t0) * 1000,
            )


# ============================================================================
# Tool Registry (Strict Allowlist Enforcement)
# ============================================================================

class ToolRegistry:
    """Hardened registry containing registered tools.
    
    Fail-Closed Guarantees:
    1. Only tools explicitly registered can ever be executed.
    2. Zero dynamic imports, shell calls, eval, or OS filesystem navigation.
    3. All tool executions are timed and have typed arguments validated.
    """

    def __init__(self):
        self._tools: Dict[str, BaseTool] = {}

    def register(self, tool: BaseTool) -> None:
        """Register a safe tool under its declared unique name."""
        if not tool.name or not tool.name.strip():
            raise ValueError("Tool must define a non-empty name.")
        self._tools[tool.name] = tool

    def get(self, name: str) -> Optional[BaseTool]:
        """Look up tool by name."""
        return self._tools.get(name)

    def has_tool(self, name: str) -> bool:
        """Check if tool name is registered."""
        return name in self._tools

    def list_tools(self) -> List[str]:
        """Return list of all registered tool names."""
        return sorted(list(self._tools.keys()))

    def get_metadata(self, name: str) -> Optional[ToolMetadata]:
        """Return structured metadata for a registered tool."""
        tool = self._tools.get(name)
        return tool.get_metadata() if tool is not None else None

    def list_tool_metadata(self) -> List[ToolMetadata]:
        """Return structured metadata descriptors for all registered tools."""
        return [self._tools[name].get_metadata() for name in self.list_tools()]

    def execute(
        self,
        name: str,
        tool_input: Dict[str, Any],
        context: Optional[Dict[str, Any]] = None,
    ) -> ToolResult:
        """Safely execute a tool by name with strict allowlist and output validation."""
        t0 = time.perf_counter()
        tool = self._tools.get(name)
        if not tool:
            return ToolResult(
                tool_name=name,
                success=False,
                error=f"Tool '{name}' is not in allowed tool registry. Execution blocked.",
                is_transient_error=False,
                latency_ms=(time.perf_counter() - t0) * 1000,
            )

        res = tool.run(tool_input, context=context)
        if res.success:
            out_ok, out_err = tool.validate_output(res.data)
            if not out_ok:
                return ToolResult(
                    tool_name=name,
                    success=False,
                    data=None,
                    error=out_err,
                    is_transient_error=False,
                    latency_ms=res.latency_ms,
                )
        return res


def create_default_tool_registry(
    evidence_repository: Optional[Any] = None,
    ocr_engine: Optional[BaseOCREngine] = None,
    http_fetcher: Optional[SafeHTTPFetcher] = None,
    policy_gate: Optional[PolicyGateEngine] = None,
    embedding_provider: Optional[Any] = None,
    cross_domain_engine: Optional[Any] = None,
) -> ToolRegistry:
    """Convenience factory creating a ToolRegistry pre-populated with standard safe tools."""
    registry = ToolRegistry()
    registry.register(RAGRetrievalTool(evidence_repository=evidence_repository, embedding_provider=embedding_provider))
    registry.register(OCRInspectionTool(ocr_engine=ocr_engine))
    registry.register(WebSearchFetcherTool(http_fetcher=http_fetcher))
    registry.register(PolicyCheckTool(policy_gate=policy_gate))
    registry.register(CrossDomainReasoningTool(reasoning_engine=cross_domain_engine, evidence_repository=evidence_repository))
    registry.register(HybridRetrievalTool(evidence_repository=evidence_repository))
    registry.register(ExposureAssessmentTool())
    registry.register(RiskAssessmentTool())
    return registry
