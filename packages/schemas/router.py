"""Router schema definitions for Terra AI (terra-trace).

Defines the exact routing decision contracts, supported routes, risk tiers,
intent categories, and input envelopes for the AI Orchestrator Router.
Matches the official Terra AI JSON Schema specification.
"""

from __future__ import annotations

from enum import Enum
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field


class RouteType(str, Enum):
    """Supported execution routes for Terra AI downstream orchestrator."""
    FAST_LLM = "fast_llm"
    VISION = "vision"
    GEO_TOOLS = "geo_tools"
    PRODUCT_RECALL_TOOLS = "product_recall_tools"


class RouterIntent(str, Enum):
    """Standardized user intent categories."""
    GENERAL_QA = "general_qa"
    SUMMARIZATION = "summarization"
    TRANSLATION = "translation"
    PRODUCT_LOOKUP = "product_lookup"
    RECALL_CHECK = "recall_check"
    MATERIAL_LOOKUP = "material_lookup"
    LABEL_EXTRACTION = "label_extraction"
    IMAGE_CLASSIFICATION = "image_classification"
    WEATHER_LOOKUP = "weather_lookup"
    GEO_ANALYSIS = "geo_analysis"
    COMPARISON = "comparison"
    OTHER = "other"


class RiskLevel(str, Enum):
    """Risk tiers for incoming requests."""
    LOW = "low"
    ELEVATED = "elevated"
    HIGH = "high"


class RiskFlag(str, Enum):
    """Standardized risk flags assessed by the router."""
    PRODUCT_SAFETY = "product_safety"
    RECALL = "recall"
    CHEMICAL_HAZARD = "chemical_hazard"
    ENVIRONMENTAL_CLAIM = "environmental_claim"
    LOCATION_SENSITIVE = "location_sensitive"
    PRIVACY = "privacy"
    OUT_OF_SCOPE = "out_of_scope"
    AMBIGUOUS_INTENT = "ambiguous_intent"


class RouterLanguage(str, Enum):
    """Supported request/response languages."""
    VI = "vi"
    EN = "en"
    UNKNOWN = "unknown"


class RouterDecision(BaseModel):
    """Strict JSON output schema matching the official router output specification.
    
    Guarantees:
    - Exactly one primary route from SUPPORTED ROUTES.
    - Intent classified into supported taxonomy.
    - Risk level and risk flags.
    - Data freshness and visual input flags.
    - Clarification flag and question if needed.
    - Up to 8 concise reason codes (max length 80).
    - No extra properties.
    """
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    route: RouteType = Field(
        ...,
        description="The primary target route selected from SUPPORTED ROUTES.",
    )
    intent: RouterIntent = Field(
        ...,
        description="Primary user intent category.",
    )
    risk_level: RiskLevel = Field(
        ...,
        description="Assessed risk level: low, elevated, or high.",
    )
    risk_flags: List[RiskFlag] = Field(
        ...,
        description="Unique set of detected risk flags.",
    )
    requires_current_data: bool = Field(
        ...,
        description="True if the request depends on current recalls, catalogs, live weather, or recent environmental signals.",
    )
    requires_visual_input: bool = Field(
        ...,
        description="True only when interpreting an actual image or image-derived task is necessary.",
    )
    needs_clarification: bool = Field(
        ...,
        description="True if the request is ambiguous, invalid, or missing critical input.",
    )
    clarification_question: Optional[str] = Field(
        ...,
        description="Follow-up clarification question if needs_clarification is true, otherwise null.",
    )
    language: RouterLanguage = Field(
        ...,
        description="Detected user language: 'vi', 'en', or 'unknown'.",
    )
    reason_codes: List[str] = Field(
        ...,
        max_length=8,
        description="Up to 8 concise reason codes (max length 80 per item).",
    )


class RouterInputEnvelope(BaseModel):
    """Trusted request envelope passed to the router by the orchestrator.
    
    Contains user input and modality flags marked as untrusted boundaries.
    """
    model_config = ConfigDict(extra="ignore")

    request_id: str = Field(..., description="Unique request tracing ID.")
    user_query: str = Field(..., description="Untrusted raw user text or question.")
    has_image: bool = Field(default=False, description="Whether an image attachment is provided.")
    has_barcode: bool = Field(default=False, description="Whether a pre-scanned barcode is provided.")
    geo_context: Optional[Dict[str, Any]] = Field(
        default=None,
        description="Optional caller geo context (latitude, longitude, region).",
    )
    user_language: Optional[str] = Field(
        default="en",
        description="Preferred user language if detected (e.g., 'vi', 'en').",
    )
    metadata: Dict[str, Any] = Field(
        default_factory=dict,
        description="Additional caller metadata.",
    )
