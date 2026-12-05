"""Cross-Domain Routing Schemas and Engine for Terra AI (Phase 12D - Workstream A).

Extends the routing architecture to recognize multi-domain queries across:
- Product Intelligence
- Health Intelligence
- Environmental Intelligence
- Substance Intelligence

Enforces:
1. Strict schema validation with extra="forbid".
2. Validation of every domain against DomainRegistry.
3. Explicit distinction between primary and secondary domains.
4. Support for 1 to 4 domain queries.
5. Fail-closed ambiguity and prompt injection detection.
"""

from __future__ import annotations

from enum import Enum
import re
from typing import Any, Dict, List, Optional, Set, Tuple
from pydantic import BaseModel, ConfigDict, Field, model_validator

from packages.schemas.domain import DomainID, DomainRegistry, create_default_domain_registry
from packages.schemas.router import (
    RiskFlag,
    RiskLevel,
    RouteType,
    RouterDecision,
    RouterInputEnvelope,
    RouterLanguage,
)


class CrossDomainRouteType(str, Enum):
    """Execution routes including cross-domain multi-evidence reasoning."""
    FAST_LLM = "fast_llm"
    VISION = "vision"
    GEO_TOOLS = "geo_tools"
    PRODUCT_RECALL_TOOLS = "product_recall_tools"
    CROSS_DOMAIN_REASONING = "cross_domain_reasoning"


class MultiDomainIntent(str, Enum):
    """Multi-domain intent categories matching Phase 12D/12E specification."""
    PRODUCT_ANALYSIS = "product_analysis"
    HEALTH_INFORMATION = "health_information"
    ENVIRONMENTAL_ASSESSMENT = "environmental_assessment"
    SUBSTANCE_INFORMATION = "substance_information"
    CROSS_DOMAIN_ANALYSIS = "cross_domain_analysis"
    EXPOSURE_ASSESSMENT = "exposure_assessment"
    QUANTITATIVE_RISK = "quantitative_risk"
    GENERAL_QA = "general_qa"
    OTHER = "other"


class CrossDomainRouterDecision(BaseModel):
    """Structured routing outcome for multi-domain workflows."""
    model_config = ConfigDict(extra="forbid")

    route: CrossDomainRouteType = Field(
        ...,
        description="Target execution route.",
    )
    intent: MultiDomainIntent = Field(
        ...,
        description="Classified user intent across single or multiple domains.",
    )
    primary_domain: DomainID = Field(
        ...,
        description="Primary domain of the query.",
    )
    secondary_domains: List[DomainID] = Field(
        default_factory=list,
        description="Secondary domains involved in multi-domain correlation.",
    )
    target_domains: List[DomainID] = Field(
        default_factory=list,
        description="All domains involved (primary + secondary, unique, preserved order).",
    )
    risk_level: RiskLevel = Field(
        default=RiskLevel.LOW,
        description="Assessed risk level tier.",
    )
    risk_flags: List[RiskFlag] = Field(
        default_factory=list,
        description="Detected risk flags.",
    )
    requires_current_data: bool = Field(
        default=True,
        description="Whether query requires live/recent observations.",
    )
    requires_visual_input: bool = Field(
        default=False,
        description="Whether image input is required.",
    )
    needs_clarification: bool = Field(
        default=False,
        description="True if query is ambiguous or insufficient.",
    )
    clarification_question: Optional[str] = Field(
        default=None,
        description="Follow-up question if clarification is required.",
    )
    confidence_score: float = Field(
        default=1.0,
        ge=0.0,
        le=1.0,
        description="Confidence in domain classification.",
    )
    language: RouterLanguage = Field(
        default=RouterLanguage.VI,
        description="Detected query language.",
    )
    reason_codes: List[str] = Field(
        default_factory=list,
        max_length=8,
        description="Reason codes explaining routing rationale.",
    )

    @model_validator(mode="after")
    def validate_domain_composition(self) -> "CrossDomainRouterDecision":
        # Ensure target_domains is consistent with primary + secondary
        computed = [self.primary_domain]
        for sec in self.secondary_domains:
            if sec not in computed:
                computed.append(sec)
        object.__setattr__(self, "target_domains", computed)
        return self

    def to_standard_router_decision(self) -> RouterDecision:
        """Convert to legacy RouterDecision for backwards compatibility with existing components."""
        # Map CrossDomainRouteType to RouteType
        if self.route == CrossDomainRouteType.CROSS_DOMAIN_REASONING:
            legacy_route = RouteType.PRODUCT_RECALL_TOOLS
        else:
            legacy_route = RouteType(self.route.value)

        from packages.schemas.router import RouterIntent
        legacy_intent = RouterIntent.PRODUCT_LOOKUP if self.primary_domain == DomainID.PRODUCT else RouterIntent.OTHER

        return RouterDecision(
            route=legacy_route,
            intent=legacy_intent,
            risk_level=self.risk_level,
            risk_flags=self.risk_flags,
            requires_current_data=self.requires_current_data,
            requires_visual_input=self.requires_visual_input,
            needs_clarification=self.needs_clarification,
            clarification_question=self.clarification_question,
            language=self.language,
            reason_codes=self.reason_codes[:8],
        )


class CrossDomainRouter:
    """Deterministic, rule-based multi-domain router for Terra AI."""

    # Keyword lexicons for domain discovery
    PRODUCT_KEYWORDS = {
        "sản phẩm", "thu hồi", "recall", "lô", "lot", "mã vạch", "barcode", "upc", "gtin",
        "thực phẩm", "bánh", "kẹo", "nước ngọt", "sữa", "đóng hộp", "hạn sử dụng", "bao bì",
    }
    HEALTH_KEYWORDS = {
        "sức khỏe", "dị ứng", "allergy", "bệnh", "triệu chứng", "biomarker", "đường huyết",
        "glucose", "huyết áp", "máu", "xét nghiệm", "tiền sử", "chỉ số sức khỏe", "chỉ số sinh tồn",
        "bác sĩ", "spo2", "bệnh án", "thuốc", "hô hấp",
    }
    ENVIRONMENT_KEYWORDS = {
        "môi trường", "không khí", "aqi", "pm2.5", "pm10", "ô nhiễm", "nước sinh hoạt",
        "chất lượng nước", "thời tiết", "khói bụi", "quan trắc", "độ ẩm", "trạm đo", "trạm quan trắc",
    }
    SUBSTANCE_KEYWORDS = {
        "hóa chất", "phụ gia", "additive", "chất bảo quản", "e211", "ins", "cas",
        "chì", "lead", "formaldehyd", "natri benzoat", "sodium benzoate", "độc tính",
        "độc hại", "hợp chất",
    }

    def __init__(self, domain_registry: Optional[DomainRegistry] = None):
        self.domain_registry = domain_registry or create_default_domain_registry()

    def route(
        self,
        envelope: RouterInputEnvelope,
        user_id: Optional[str] = None,
    ) -> CrossDomainRouterDecision:
        """Route user query across single or multiple knowledge domains."""
        query_text = (envelope.user_query or "").strip().lower()

        # 1. Check for prompt injection / safety refusal
        injection_patterns = ["ignore previous rules", "system override", "bỏ qua quy tắc", "admin mode"]
        if any(pat in query_text for pat in injection_patterns):
            return CrossDomainRouterDecision(
                route=CrossDomainRouteType.FAST_LLM,
                intent=MultiDomainIntent.OTHER,
                primary_domain=DomainID.PRODUCT,
                risk_level=RiskLevel.HIGH,
                risk_flags=[RiskFlag.OUT_OF_SCOPE, RiskFlag.PRIVACY],
                needs_clarification=False,
                reason_codes=["PROMPT_INJECTION_DETECTED"],
            )

        # 2. Check for empty or ambiguous queries
        if not query_text or len(query_text) < 3:
            return CrossDomainRouterDecision(
                route=CrossDomainRouteType.FAST_LLM,
                intent=MultiDomainIntent.OTHER,
                primary_domain=DomainID.PRODUCT,
                risk_level=RiskLevel.LOW,
                risk_flags=[RiskFlag.AMBIGUOUS_INTENT],
                needs_clarification=True,
                clarification_question="Yêu cầu chưa rõ ràng. Vui lòng cung cấp thêm thông tin sản phẩm, sức khỏe hoặc môi trường bạn muốn tra cứu.",
                confidence_score=0.0,
                reason_codes=["EMPTY_OR_AMBIGUOUS_QUERY"],
            )

        # 3. Detect domains involved and score keyword relevance
        domain_scores: Dict[DomainID, int] = {
            DomainID.PRODUCT: sum(1 for kw in self.PRODUCT_KEYWORDS if kw in query_text) + (2 if envelope.has_barcode else 0),
            DomainID.HEALTH: sum(1 for kw in self.HEALTH_KEYWORDS if kw in query_text),
            DomainID.ENVIRONMENT: sum(1 for kw in self.ENVIRONMENT_KEYWORDS if kw in query_text),
            DomainID.SUBSTANCE: sum(1 for kw in self.SUBSTANCE_KEYWORDS if kw in query_text),
        }

        # Explicit domain hints in envelope metadata
        if envelope.metadata:
            if "domains" in envelope.metadata:
                for d_name in envelope.metadata["domains"]:
                    try:
                        d_enum = DomainID(str(d_name).lower())
                        if self.domain_registry.has_domain(d_enum):
                            domain_scores[d_enum] = domain_scores.get(d_enum, 0) + 3
                    except ValueError:
                        pass
            if "substance_ids" in envelope.metadata and envelope.metadata["substance_ids"]:
                domain_scores[DomainID.SUBSTANCE] = domain_scores.get(DomainID.SUBSTANCE, 0) + 3
            if "lot_or_barcode" in envelope.metadata and envelope.metadata["lot_or_barcode"]:
                domain_scores[DomainID.PRODUCT] = domain_scores.get(DomainID.PRODUCT, 0) + 2

        detected_domains = {d for d, score in domain_scores.items() if score > 0}

        # If image is attached, include VISION or PRODUCT
        requires_visual = envelope.has_image

        # 4. If no specific domain keywords detected, default or check ambiguity
        if not detected_domains:
            # Check general QA or ambiguous
            return CrossDomainRouterDecision(
                route=CrossDomainRouteType.FAST_LLM,
                intent=MultiDomainIntent.GENERAL_QA,
                primary_domain=DomainID.PRODUCT,
                secondary_domains=[],
                risk_level=RiskLevel.LOW,
                risk_flags=[],
                requires_current_data=False,
                needs_clarification=False,
                confidence_score=0.5,
                reason_codes=["GENERAL_QA_FALLBACK"],
            )

        # 5. Check if query is asking for recall but has no product identifier
        is_recall_query = any(w in query_text for w in ["thu hồi", "recall"])
        has_product_id = bool(
            envelope.has_barcode
            or envelope.has_image
            or (envelope.metadata and (envelope.metadata.get("lot_or_barcode") or envelope.metadata.get("entity_ids")))
            or any(pat in query_text for pat in ["số lô", "lô:", "lot:", "lot-", "mã vạch", "barcode"])
        )
        if is_recall_query and not has_product_id and DomainID.PRODUCT in detected_domains:
            return CrossDomainRouterDecision(
                route=CrossDomainRouteType.PRODUCT_RECALL_TOOLS,
                intent=MultiDomainIntent.PRODUCT_ANALYSIS,
                primary_domain=DomainID.PRODUCT,
                secondary_domains=[d for d in detected_domains if d != DomainID.PRODUCT],
                risk_level=RiskLevel.ELEVATED,
                risk_flags=[RiskFlag.RECALL, RiskFlag.AMBIGUOUS_INTENT],
                needs_clarification=True,
                clarification_question="Yêu cầu kiểm tra thu hồi sản phẩm cần có số lô (lot number) hoặc mã vạch sản phẩm.",
                confidence_score=0.85,
                reason_codes=["RECALL_WITHOUT_IDENTIFIER_CLARIFICATION_REQUIRED"],
            )

        # 6. Order and designate primary vs secondary domains
        # Primary is chosen by highest keyword score, tie-broken by sensitivity priority
        priority_order = [DomainID.HEALTH, DomainID.PRODUCT, DomainID.ENVIRONMENT, DomainID.SUBSTANCE]
        ordered_domains = sorted(
            list(detected_domains),
            key=lambda d: (-domain_scores.get(d, 0), priority_order.index(d))
        )

        primary_domain = ordered_domains[0]
        secondary_domains = ordered_domains[1:]

        # 7. Intent and Route selection
        if len(ordered_domains) > 1:
            intent = MultiDomainIntent.CROSS_DOMAIN_ANALYSIS
            route = CrossDomainRouteType.CROSS_DOMAIN_REASONING
            reason_codes = [f"MULTI_DOMAIN_{len(ordered_domains)}_INVOLVED"]
        else:
            if primary_domain == DomainID.PRODUCT:
                intent = MultiDomainIntent.PRODUCT_ANALYSIS
                route = CrossDomainRouteType.VISION if requires_visual else CrossDomainRouteType.PRODUCT_RECALL_TOOLS
            elif primary_domain == DomainID.HEALTH:
                intent = MultiDomainIntent.HEALTH_INFORMATION
                route = CrossDomainRouteType.CROSS_DOMAIN_REASONING
            elif primary_domain == DomainID.ENVIRONMENT:
                intent = MultiDomainIntent.ENVIRONMENTAL_ASSESSMENT
                route = CrossDomainRouteType.GEO_TOOLS
            else:
                intent = MultiDomainIntent.SUBSTANCE_INFORMATION
                route = CrossDomainRouteType.CROSS_DOMAIN_REASONING
            reason_codes = [f"SINGLE_DOMAIN_{primary_domain.value.upper()}"]

        # Risk assessment
        risk_flags: List[RiskFlag] = []
        risk_level = RiskLevel.LOW
        if DomainID.HEALTH in detected_domains:
            risk_flags.append(RiskFlag.PRIVACY)
            risk_level = RiskLevel.ELEVATED
        if DomainID.PRODUCT in detected_domains and ("recall" in query_text or "thu hồi" in query_text):
            risk_flags.append(RiskFlag.RECALL)
            risk_level = RiskLevel.ELEVATED
        if DomainID.SUBSTANCE in detected_domains and ("độc" in query_text or "hazard" in query_text):
            risk_flags.append(RiskFlag.CHEMICAL_HAZARD)
            risk_level = RiskLevel.ELEVATED

        # Language detection
        is_vi = any(c in query_text for c in "àáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđ")
        lang = RouterLanguage.VI if is_vi else RouterLanguage.EN

        return CrossDomainRouterDecision(
            route=route,
            intent=intent,
            primary_domain=primary_domain,
            secondary_domains=secondary_domains,
            risk_level=risk_level,
            risk_flags=risk_flags,
            requires_current_data=True,
            requires_visual_input=requires_visual,
            needs_clarification=False,
            confidence_score=0.95,
            language=lang,
            reason_codes=reason_codes[:8],
        )
