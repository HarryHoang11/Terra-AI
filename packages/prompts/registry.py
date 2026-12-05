"""Prompt Registry and Version Manager for Terra AI (terra-trace).

Manages the four core operational prompts, their versions, filesystem locations,
and cryptographic checksums for auditability and reproducible evaluation.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Dict, List, Optional
from pydantic import BaseModel, Field

# Root directory of terra-trace package
PACKAGE_ROOT = Path(__file__).resolve().parent.parent.parent


class PromptMetadata(BaseModel):
    """Metadata record for a version-controlled operational prompt."""
    prompt_id: str = Field(..., description="Unique prompt identifier (e.g. 'router.v1').")
    version: str = Field(..., description="Semantic version string (e.g. '1.0.0').")
    component: str = Field(..., description="Owning service / component name.")
    relative_path: str = Field(..., description="Relative path within the repository.")
    checksum_sha256: str = Field(..., description="Cryptographic SHA-256 hash of the prompt text.")
    role_description: str = Field(..., description="Functional role of the prompt.")
    output_schema_name: str = Field(..., description="Target JSON output schema class.")


PROMPT_CATALOG: Dict[str, Dict[str, str]] = {
    "router": {
        "prompt_id": "router.v1",
        "version": "1.0.0",
        "component": "ai-orchestrator",
        "relative_path": "services/ai-orchestrator/prompts/router.v1.txt",
        "role_description": "Classify user intent, risk tier, time sensitivity, and assign primary route.",
        "output_schema_name": "RouterDecision",
    },
    "ocr_extractor": {
        "prompt_id": "ocr_extractor.v1",
        "version": "1.0.0",
        "component": "vision",
        "relative_path": "services/vision/prompts/ocr_extractor.v1.txt",
        "role_description": "Convert raw OCR text into schema-conforming extraction proposal.",
        "output_schema_name": "OCRExtractionResult",
    },
    "grounded_synthesizer": {
        "prompt_id": "grounded_synthesizer.v1",
        "version": "1.0.0",
        "component": "retrieval",
        "relative_path": "services/retrieval/prompts/grounded_synthesizer.v1.txt",
        "role_description": "Synthesize evidence-backed answers tied to ledger EvidenceRecord IDs.",
        "output_schema_name": "GroundedAnswer",
    },
    "verifier": {
        "prompt_id": "verifier.v1",
        "version": "1.0.0",
        "component": "verifier",
        "relative_path": "services/verifier/prompts/verifier.v1.txt",
        "role_description": "Audit candidate answers against evidence registry and domain safety rules.",
        "output_schema_name": "VerificationResult",
    },
}


class PromptRegistry:
    """Central registry and loader for versioned prompts."""

    def __init__(self, base_dir: Optional[Path] = None):
        self.base_dir = base_dir or PACKAGE_ROOT

    def get_prompt_path(self, name: str) -> Path:
        """Resolve the absolute path to a prompt file."""
        if name not in PROMPT_CATALOG:
            raise KeyError(f"Unknown prompt '{name}'. Available: {list(PROMPT_CATALOG.keys())}")
        return self.base_dir / PROMPT_CATALOG[name]["relative_path"]

    def load_prompt_text(self, name: str) -> str:
        """Load prompt content from disk."""
        path = self.get_prompt_path(name)
        if not path.exists():
            raise FileNotFoundError(f"Prompt file missing at {path}")
        return path.read_text(encoding="utf-8")

    def get_metadata(self, name: str) -> PromptMetadata:
        """Compute live metadata and SHA-256 hash for a prompt."""
        text = self.load_prompt_text(name)
        checksum = hashlib.sha256(text.encode("utf-8")).hexdigest()
        info = PROMPT_CATALOG[name]
        return PromptMetadata(
            prompt_id=info["prompt_id"],
            version=info["version"],
            component=info["component"],
            relative_path=info["relative_path"],
            checksum_sha256=checksum,
            role_description=info["role_description"],
            output_schema_name=info["output_schema_name"],
        )

    def list_all_metadata(self) -> List[PromptMetadata]:
        """List metadata for all managed prompts."""
        return [self.get_metadata(name) for name in PROMPT_CATALOG]

