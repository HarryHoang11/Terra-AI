"""Standard LLM Provider Schemas and Data Contracts for Terra AI (terra-trace).

Defines strict Pydantic v2 data models for input requests, generation parameters,
output responses, usage telemetry, and typed error payloads.
Enforces extra='forbid' to eliminate schema drift and unrecognized fields.
"""

from __future__ import annotations

from enum import Enum
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator


class LLMRole(str, Enum):
    """Permitted conversational roles for LLM interactions."""
    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"


class LLMMessage(BaseModel):
    """Individual conversational message in an LLM dialog context."""
    model_config = ConfigDict(extra="forbid")

    role: LLMRole = Field(..., description="Conversational role of the message author.")
    content: str = Field(..., min_length=1, max_length=128000, description="Text payload of the message.")
    name: Optional[str] = Field(default=None, max_length=64, description="Optional entity or tool identifier.")


class LLMUsage(BaseModel):
    """Token consumption telemetry reported by provider or estimated locally."""
    model_config = ConfigDict(extra="forbid")

    prompt_tokens: int = Field(default=0, ge=0, description="Tokens consumed in prompt context.")
    completion_tokens: int = Field(default=0, ge=0, description="Tokens generated in response.")
    total_tokens: int = Field(default=0, ge=0, description="Total tokens consumed in the invocation.")


class LLMGenerationParams(BaseModel):
    """Safe, bounded parameters for model sampling and output generation."""
    model_config = ConfigDict(extra="forbid")

    temperature: float = Field(
        default=0.0,
        ge=0.0,
        le=2.0,
        description="Sampling temperature (0.0 for deterministic output).",
    )
    top_p: Optional[float] = Field(
        default=1.0,
        ge=0.0,
        le=1.0,
        description="Nucleus sampling probability threshold.",
    )
    max_tokens: int = Field(
        default=1024,
        ge=1,
        le=8192,
        description="Maximum tokens allowed in generation output.",
    )
    stop_sequences: Optional[List[str]] = Field(
        default=None,
        max_length=8,
        description="Optional list of stop sequences terminating generation.",
    )
    response_format: Optional[Literal["text", "json_object"]] = Field(
        default="text",
        description="Requested output format structure.",
    )


class LLMRequest(BaseModel):
    """Complete, self-contained invocation envelope sent to an LLM provider."""
    model_config = ConfigDict(extra="forbid")

    request_id: str = Field(..., min_length=1, max_length=128, description="Unique correlation request identifier.")
    messages: List[LLMMessage] = Field(..., min_length=1, description="Sequential dialogue message context.")
    system_instruction: Optional[str] = Field(
        default=None,
        max_length=32000,
        description="Top-level system persona and non-overridable constraints.",
    )
    parameters: LLMGenerationParams = Field(
        default_factory=LLMGenerationParams,
        description="Sampling and generation constraints.",
    )
    timeout_seconds: float = Field(
        default=15.0,
        ge=0.5,
        le=600.0,
        description="Per-request execution timeout limit.",
    )
    model_override: Optional[str] = Field(
        default=None,
        max_length=128,
        description="Optional provider-specific model override identifier.",
    )
    task_type: Optional[str] = Field(
        default=None,
        max_length=64,
        description="Optional high-level task category for dynamic model routing.",
    )


class LLMResponse(BaseModel):
    """Validated, normalized response envelope returned by an LLM provider."""
    model_config = ConfigDict(extra="forbid")

    request_id: str = Field(..., description="Correlation request identifier matching input.")
    provider_id: str = Field(..., description="Normalized provider identifier (e.g., 'mock', 'gemini').")
    model_id: str = Field(..., description="Target model identifier (e.g., 'gemini-2.0-flash').")
    content: str = Field(..., description="Generated text content from the model.")
    finish_reason: Optional[str] = Field(default=None, description="Completion reason ('stop', 'length', 'refusal').")
    usage: LLMUsage = Field(default_factory=LLMUsage, description="Token usage telemetry.")
    latency_ms: float = Field(ge=0.0, description="Round-trip invocation latency in milliseconds.")
    fallback_applied: bool = Field(default=False, description="Flag indicating if a deterministic fallback was used.")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Safe, sanitized operational metadata.")


class LLMProviderStatus(BaseModel):
    """Health and configuration status of an LLM provider adapter."""
    model_config = ConfigDict(extra="forbid")

    provider_id: str
    is_configured: bool
    is_live: bool
    model_id: str
    rate_limit_per_minute: Optional[int] = None
    last_error: Optional[str] = None

