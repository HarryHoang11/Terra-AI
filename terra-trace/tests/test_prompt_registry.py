"""Tests for Prompt Registry, Versioning, and Cryptographic Management."""

from pathlib import Path
from packages.prompts.registry import PROMPT_CATALOG, PromptRegistry


def test_all_four_prompts_configured():
    """Verify all four operational prompts exist in the catalog."""
    expected_prompts = {"router", "ocr_extractor", "grounded_synthesizer", "verifier"}
    assert set(PROMPT_CATALOG.keys()) == expected_prompts

    for name, info in PROMPT_CATALOG.items():
        assert info["version"] == "1.0.0"
        assert info["prompt_id"].endswith(".v1")
        assert info["relative_path"].endswith(".txt")


def test_registry_loads_prompt_files():
    """Verify registry resolves and loads prompt files with valid non-empty text."""
    registry = PromptRegistry()
    for name in PROMPT_CATALOG:
        path = registry.get_prompt_path(name)
        assert path.exists(), f"Missing prompt file at {path}"
        text = registry.load_prompt_text(name)
        assert len(text) > 100, f"Prompt {name} text too short"


def test_registry_computes_sha256_checksums():
    """Verify registry computes deterministic SHA-256 hashes for all prompts."""
    registry = PromptRegistry()
    all_metadata = registry.list_all_metadata()
    assert len(all_metadata) == 4

    for meta in all_metadata:
        assert len(meta.checksum_sha256) == 64
        assert meta.version == "1.0.0"
        assert meta.output_schema_name in [
            "RouterDecision",
            "OCRExtractionResult",
            "GroundedAnswer",
            "VerificationResult",
        ]

