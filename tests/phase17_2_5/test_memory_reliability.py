"""Unit and Integration Tests for Grounded Knowledge Memory Architecture (Phase 17.2.5).

Verifies:
1. Working memory isolation and session clearing.
2. Quarantine write-gate enforcement: unverified status (RAW/NORMALIZED) cannot enter long-term ledger.
3. Absence of evidence IDs blocks promotion with MemoryQuarantineViolationError.
4. Successful promotion to long-term verified memory under valid tokens.
5. Chronological audit logging.
"""

import pytest
from packages.memory.grounded_memory import (
    GroundedKnowledgeMemory,
    MemoryQuarantineViolationError,
    MemoryScope,
)
from packages.schemas.evidence import ReviewStatus


def test_working_memory_lifecycle():
    """Verify transient hypotheses stay in working scope and can be wiped."""
    mem = GroundedKnowledgeMemory()
    mem.write_working_memory("temp_hypothesis_1", {"assertion": "Possible batch contamination"})

    item = mem.get("temp_hypothesis_1")
    assert item is not None
    assert item.scope == MemoryScope.WORKING
    assert item.review_status == ReviewStatus.RAW

    # Session end: clear working memory
    cleared = mem.clear_working_memory()
    assert cleared == 1
    assert mem.get("temp_hypothesis_1") is None


def test_quarantine_write_gate_rejects_unverified():
    """CRITICAL TEST: Promotion with ReviewStatus.RAW or NORMALIZED must raise MemoryQuarantineViolationError."""
    mem = GroundedKnowledgeMemory()
    mem.quarantine_candidate(
        key="candidate_fact_1",
        content="Nước sinh hoạt khu vực A nhiễm asen.",
        source_evidence_ids=["ev_water_101"],
        review_status=ReviewStatus.RAW,
    )

    # Attempting to promote with RAW status fails
    with pytest.raises(MemoryQuarantineViolationError) as exc_info:
        mem.promote_to_verified("candidate_fact_1", review_status=ReviewStatus.RAW)
    assert "Cannot promote item" in str(exc_info.value)

    # Attempting to promote with NORMALIZED status fails
    with pytest.raises(MemoryQuarantineViolationError):
        mem.promote_to_verified("candidate_fact_1", review_status=ReviewStatus.NORMALIZED)


def test_quarantine_rejects_missing_evidence():
    """CRITICAL TEST: Items without backing evidence IDs cannot be promoted."""
    mem = GroundedKnowledgeMemory()
    mem.quarantine_candidate(
        key="hallucinated_fact",
        content="Phát hiện chất cấm mới.",
        source_evidence_ids=[],  # Zero evidence!
        review_status=ReviewStatus.RAW,
    )

    with pytest.raises(MemoryQuarantineViolationError) as exc_info:
        mem.promote_to_verified("hallucinated_fact", review_status=ReviewStatus.VERIFIED)
    assert "missing backing evidence IDs" in str(exc_info.value)


def test_successful_promotion_to_long_term_ledger():
    """Verify promotion with ReviewStatus.VERIFIED succeeds and enters long-term ledger."""
    mem = GroundedKnowledgeMemory()
    mem.quarantine_candidate(
        key="verified_recall_lot_99",
        content="Quyết định thu hồi lô sữa 99 từ Bộ Y tế.",
        source_evidence_ids=["ev_moh_99"],
        review_status=ReviewStatus.RAW,
    )

    promoted = mem.promote_to_verified(
        key="verified_recall_lot_99",
        review_status=ReviewStatus.VERIFIED,
        verification_token="token_audit_pass_xyz",
    )

    assert promoted.scope == MemoryScope.VERIFIED_LONG_TERM
    assert promoted.review_status == ReviewStatus.VERIFIED
    assert promoted.verified_at is not None
    assert promoted.metadata["verification_token"] == "token_audit_pass_xyz"

    # Verify query
    retrieved = mem.get("verified_recall_lot_99", scope=MemoryScope.VERIFIED_LONG_TERM)
    assert retrieved is not None
    assert retrieved.item_id == promoted.item_id

    # Verify audit log recorded all actions
    audit_log = mem.get_audit_log()
    actions = [entry["action"] for entry in audit_log]
    assert "quarantine_candidate" in actions
    assert "promote_verified" in actions
