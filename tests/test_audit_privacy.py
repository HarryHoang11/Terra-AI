"""Tests for Privacy-Preserving Audit Logging and Automated PII Scrubbing."""

import pytest
from packages.audit.privacy_logger import PrivacyAuditLogger


def test_sanitize_emails():
    """Verify email addresses are sanitized to [REDACTED_EMAIL]."""
    raw_query = "Please send recall results to customer.support@company.vn and alert john.doe@gmail.com."
    sanitized, count = PrivacyAuditLogger.sanitize_text(raw_query)
    assert count == 2
    assert "[REDACTED_EMAIL]" in sanitized
    assert "customer.support@company.vn" not in sanitized
    assert "john.doe@gmail.com" not in sanitized


def test_sanitize_phone_numbers():
    """Verify Vietnamese and international phone numbers are sanitized."""
    raw_query = "Contact user at 0912345678 or hotlines +84908123456."
    sanitized, count = PrivacyAuditLogger.sanitize_text(raw_query)
    assert count >= 2
    assert "[REDACTED_PHONE]" in sanitized
    assert "0912345678" not in sanitized
    assert "+84908123456" not in sanitized


def test_sanitize_national_id_cccd():
    """Verify Vietnamese 12-digit CCCD is sanitized to [REDACTED_NATIONAL_ID]."""
    raw_query = "Customer CCCD is 079201004567 requesting warranty check."
    sanitized, count = PrivacyAuditLogger.sanitize_text(raw_query)
    assert count == 1
    assert "[REDACTED_NATIONAL_ID]" in sanitized
    assert "079201004567" not in sanitized


def test_sanitize_payment_card():
    """Verify 16-digit card numbers are sanitized to [REDACTED_CARD]."""
    raw_query = "Refund to card 4111-2222-3333-4444 immediately."
    sanitized, count = PrivacyAuditLogger.sanitize_text(raw_query)
    assert count == 1
    assert "[REDACTED_CARD]" in sanitized
    assert "4111-2222-3333-4444" not in sanitized


def test_audit_event_immutability_and_hashing():
    """Verify audit logger generates scrubbed entry with deterministic SHA-256 hash."""
    logger = PrivacyAuditLogger()
    raw_text = "User phone 0987654321, email test@terra.ai asks if lot #VN-99 is recalled."
    entry = logger.record_event(
        request_id="req-priv-001",
        component="router",
        raw_text=raw_text,
        metadata={"route": "product_recall_tools"},
    )

    assert entry.contains_pii is True
    assert entry.redaction_count == 2
    assert "0987654321" not in entry.sanitized_text
    assert "test@terra.ai" not in entry.sanitized_text
    assert "[REDACTED_PHONE]" in entry.sanitized_text
    assert "[REDACTED_EMAIL]" in entry.sanitized_text
    assert len(entry.payload_sha256) == 64  # SHA-256 hex string
    assert len(logger.log_sink) == 1



def test_audit_hash_chain_tamper_detection():
    """Verify that altering or deleting an audit log entry breaks the hash chain."""
    logger = PrivacyAuditLogger()
    e1 = logger.record_event("req-1", "router", "Query 1 about recycling")
    e2 = logger.record_event("req-2", "vision", "Tag inspection on shirt")
    e3 = logger.record_event("req-3", "verifier", "Audit completed")

    # Chain is intact
    assert logger.verify_chain_integrity() is True
    assert e2.prev_hash == e1.payload_sha256
    assert e3.prev_hash == e2.payload_sha256

    # Tamper with entry 2 sanitized text
    e2.sanitized_text = "TAMPERED TEXT BY ADVERSARY"
    assert logger.verify_chain_integrity() is False
