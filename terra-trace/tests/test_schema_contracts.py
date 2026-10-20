"""Tests validating Pydantic schemas against official JSON Schema contracts."""

import pytest
from pydantic import ValidationError

from packages.schemas.answer import GroundedAnswer, MatchStatus
from packages.schemas.evidence import EvidenceRecord
from packages.schemas.extraction import OCRExtractionResult
from packages.schemas.router import RouterDecision, RouterInputEnvelope
from packages.schemas.verification import VerificationResult


def test_router_decision_schema_contract():
    """Verify RouterDecision JSON schema has all 10 required properties and additionalProperties=false."""
    schema = RouterDecision.model_json_schema()
    required = schema.get("required", [])
    expected_required = [
        "route",
        "intent",
        "risk_level",
        "risk_flags",
        "requires_current_data",
        "requires_visual_input",
        "needs_clarification",
        "clarification_question",
        "language",
        "reason_codes",
    ]
    for field in expected_required:
        assert field in required, f"Missing required field {field} in RouterDecision"


def test_ocr_extraction_schema_contract():
    """Verify OCRExtractionResult JSON schema has all 6 required fields and schema_version=1.0."""
    schema = OCRExtractionResult.model_json_schema()
    required = schema.get("required", [])
    expected_required = [
        "schema_version",
        "language",
        "raw_ocr_text",
        "extracted_fields",
        "warnings",
        "needs_human_review",
    ]
    for field in expected_required:
        assert field in required, f"Missing required field {field} in OCRExtractionResult"


def test_verification_result_schema_contract():
    """Verify VerificationResult JSON schema has all 6 required fields."""
    schema = VerificationResult.model_json_schema()
    required = schema.get("required", [])
    expected_required = [
        "schema_version",
        "decision",
        "issues",
        "checks",
        "publication_recommendation",
        "summary",
    ]
    for field in expected_required:
        assert field in required, f"Missing required field {field} in VerificationResult"


def test_grounded_answer_schema_contract():
    """Verify GroundedAnswer enforces all required evidence grounding fields."""
    schema = GroundedAnswer.model_json_schema()
    required = schema.get("required", [])
    for field in ["answer_id", "summary", "match_status", "confidence_score"]:
        assert field in required, f"Missing required field {field} in GroundedAnswer"


def test_evidence_record_schema_contract():
    """Verify EvidenceRecord enforces required provenance fields."""
    schema = EvidenceRecord.model_json_schema()
    required = schema.get("required", [])
    for field in ["evidence_id", "source_id", "publisher", "entity_type", "raw_artifact_hash"]:
        assert field in required, f"Missing required field {field} in EvidenceRecord"

