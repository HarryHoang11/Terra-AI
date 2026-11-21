"""Adversarial Verification Suite for Audit Ledger Integrity.

Simulates adversarial attacks against the immutable hash-chained audit ledger:
1. Middle-entry deletion (breaking linkage).
2. Event reordering.
3. In-place content mutation (with and without single-hash repair).
4. Tail-truncation (dropping recent events to conceal unauthorized activity).
5. Downstream chain reconstruction (defeated via external checkpoint anchoring).
"""

import copy
import hashlib
import pytest

from packages.audit.privacy_logger import (
    AuditLedgerCheckpoint,
    PrivacyAuditLogger,
    GENESIS_HASH,
)


@pytest.fixture
def populated_logger():
    """Populate an audit logger with 5 sequential events."""
    logger = PrivacyAuditLogger()
    for i in range(1, 6):
        logger.record_event(
            request_id=f"req-00{i}",
            component="verifier" if i % 2 == 0 else "router",
            raw_text=f"Execution step {i} without sensitive data.",
            metadata={"step": i},
        )
    return logger


def test_clean_ledger_passes_chain_and_checkpoint(populated_logger):
    """Clean un-tampered ledger passes internal and external verification."""
    assert populated_logger.verify_chain_integrity()
    checkpoint = populated_logger.create_checkpoint()
    valid, reason = populated_logger.verify_checkpoint(checkpoint)
    assert valid
    assert "successfully" in reason


def test_adversarial_middle_entry_deletion_detected(populated_logger):
    """Deleting an audit entry from the middle breaks hash linkage."""
    assert len(populated_logger.log_sink) == 5
    # Attacker drops entry index 2 (the 3rd entry)
    del populated_logger.log_sink[2]
    assert len(populated_logger.log_sink) == 4

    # Internal chain integrity immediately fails
    assert not populated_logger.verify_chain_integrity()


def test_adversarial_event_reordering_detected(populated_logger):
    """Swapping adjacent entries to confuse timeline breaks hash linkage."""
    # Swap entries 1 and 2
    populated_logger.log_sink[1], populated_logger.log_sink[2] = (
        populated_logger.log_sink[2],
        populated_logger.log_sink[1],
    )
    assert not populated_logger.verify_chain_integrity()


def test_adversarial_content_mutation_without_hash_update(populated_logger):
    """Mutating sanitized_text without recalculating hash breaks integrity."""
    original_entry = populated_logger.log_sink[2]
    tampered_entry = original_entry.model_copy(update={"sanitized_text": "Tampered verdict: PASS instead of BLOCK"})
    populated_logger.log_sink[2] = tampered_entry

    assert not populated_logger.verify_chain_integrity()


def test_adversarial_content_mutation_with_isolated_hash_update(populated_logger):
    """Mutating text and updating ONLY that entry's payload hash breaks next entry's prev_hash."""
    target = populated_logger.log_sink[2]
    tampered_text = "Adversarial override: publication granted."
    tampered_hash = hashlib.sha256(
        f"{target.prev_hash}:{target.request_id}:{target.component}:{tampered_text}".encode("utf-8")
    ).hexdigest()

    tampered_entry = target.model_copy(
        update={"sanitized_text": tampered_text, "payload_sha256": tampered_hash}
    )
    populated_logger.log_sink[2] = tampered_entry

    # Entry 3 still points to the old hash of entry 2, causing prev_hash mismatch
    assert not populated_logger.verify_chain_integrity()


def test_adversarial_tail_truncation_detected_by_checkpoint(populated_logger):
    """Dropping trailing entries passes internal chain check, but is CAUGHT by external checkpoint."""
    # Establish external checkpoint representing 5 committed entries
    checkpoint = populated_logger.create_checkpoint()
    assert checkpoint.entry_count == 5

    # Attacker truncates the last 2 entries from local storage
    populated_logger.log_sink = populated_logger.log_sink[:3]
    assert len(populated_logger.log_sink) == 3

    # VULNERABILITY DEMONSTRATION: Internal chain check alone CANNOT detect tail truncation!
    assert populated_logger.verify_chain_integrity() is True

    # SECURITY DEFENSE: External anchor / checkpoint catches tail-truncation
    valid, reason = populated_logger.verify_checkpoint(checkpoint)
    assert not valid
    assert "Tail-truncation detected" in reason
    assert "ledger has 3 entries, but checkpoint requires 5" in reason


def test_adversarial_tail_rewrite_and_rechain_detected_by_checkpoint(populated_logger):
    """Rewriting an entry and recalculating all downstream hashes is defeated by checkpoint anchor."""
    # Checkpoint captured before attack
    checkpoint = populated_logger.create_checkpoint()

    # Attacker mutates entry 2 and recalculates entries 2, 3, 4 to create a mathematically valid chain
    curr_prev = populated_logger.log_sink[1].payload_sha256
    new_sink = populated_logger.log_sink[:2]

    for i in range(2, 5):
        orig = populated_logger.log_sink[i]
        text = f"Falsified history entry {i}"
        h_in = f"{curr_prev}:{orig.request_id}:{orig.component}:{text}"
        new_hash = hashlib.sha256(h_in.encode("utf-8")).hexdigest()
        new_entry = orig.model_copy(
            update={"sanitized_text": text, "prev_hash": curr_prev, "payload_sha256": new_hash}
        )
        new_sink.append(new_entry)
        curr_prev = new_hash

    populated_logger.log_sink = new_sink

    # Internal chain is mathematically valid
    assert populated_logger.verify_chain_integrity() is True

    # But checkpoint rejects the falsified tip hash and merkle root
    valid, reason = populated_logger.verify_checkpoint(checkpoint)
    assert not valid
    assert "Checkpoint tip hash mismatch" in reason or "Checkpoint root digest mismatch" in reason


def test_adversarial_checkpoint_forgery_prevented_by_signature(populated_logger):
    """HMAC-authenticated checkpoints prevent attackers from forging new anchors."""
    secret_key = "secure-anchor-kms-key-42"
    signed_checkpoint = populated_logger.create_checkpoint(signing_key=secret_key)
    assert signed_checkpoint.signature is not None

    # Valid signature passes
    valid, reason = populated_logger.verify_checkpoint(signed_checkpoint, signing_key=secret_key)
    assert valid is True

    # Attacker attempts to forge signature or mutate checkpoint fields
    tampered_checkpoint = signed_checkpoint.model_copy(update={"tip_hash": "deadbeef" * 8})
    valid, reason = populated_logger.verify_checkpoint(tampered_checkpoint, signing_key=secret_key)
    assert valid is False
    assert "forged or altered" in reason.lower()

    # Wrong secret key rejected
    valid, reason = populated_logger.verify_checkpoint(signed_checkpoint, signing_key="wrong-key")
    assert valid is False
    assert "signature verification failed" in reason.lower()


def test_adversarial_checkpoint_rollback_detected(populated_logger):
    """Replaying an older checkpoint with fewer entries is flagged as a rollback attack."""
    # Checkpoint captured at height 5
    latest_checkpoint = populated_logger.create_checkpoint()
    assert latest_checkpoint.entry_count == 5

    # Checkpoint from past (height 2)
    past_checkpoint = populated_logger.create_checkpoint()
    past_checkpoint = past_checkpoint.model_copy(update={"entry_count": 2})

    # Verifying against last known committed height 5 must detect rollback
    valid, reason = populated_logger.verify_checkpoint(
        past_checkpoint,
        last_known_entry_count=5,
    )
    assert valid is False
    assert "Rollback attack detected" in reason
    assert "less than last known height 5" in reason


