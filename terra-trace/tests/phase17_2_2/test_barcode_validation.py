"""Phase 17.2.2 Independent Adversarial Regression Suite: Barcode GTIN Checksum Validation.

Verifies GS1 Modulo-10 check digit verification for GTIN-8, GTIN-12 (UPC-A), GTIN-13 (EAN-13),
and GTIN-14, ensuring invalid check digits are rejected into invalid_identifiers.
Addresses FINDING-QN-05.
"""

import pytest
from packages.agents.query_normalizer import validate_gtin_checksum, normalize_query_parameters


# 1. Valid EAN-13 (Standard Vietnamese Barcode prefix 893)
def test_valid_ean13_vietnamese():
    assert validate_gtin_checksum("8935049500018") is True


# 2. Valid EAN-13 with calculated check digit 3
def test_valid_ean13_ones():
    assert validate_gtin_checksum("8931111111113") is True


# 3. Valid EAN-13 with calculated check digit 1
def test_valid_ean13_nines():
    assert validate_gtin_checksum("8939999999991") is True


# 4. Valid EAN-8 (8 digits)
def test_valid_ean8():
    assert validate_gtin_checksum("12345670") is True


# 5. Valid UPC-A / GTIN-12 (12 digits)
def test_valid_upc_a():
    assert validate_gtin_checksum("012345678905") is True


# 6. Valid GTIN-14 (14 digits)
def test_valid_gtin14():
    assert validate_gtin_checksum("10012345678902") is True


# 7. Invalid EAN-13 (wrong check digit 9 instead of 8)
def test_invalid_ean13_wrong_check_digit():
    assert validate_gtin_checksum("8935049500019") is False


# 8. Invalid EAN-13 (wrong check digit 1 instead of 3)
def test_invalid_ean13_wrong_ones():
    assert validate_gtin_checksum("8931111111111") is False


# 9. Invalid EAN-8 (wrong check digit 1 instead of 0)
def test_invalid_ean8_wrong_check_digit():
    assert validate_gtin_checksum("12345671") is False


# 10. Invalid UPC-A (wrong check digit 4 instead of 5)
def test_invalid_upc_wrong_check_digit():
    assert validate_gtin_checksum("012345678904") is False


# 11. Invalid Length: 7 digits, 10 digits, 15 digits
@pytest.mark.parametrize("invalid_len", [
    "1234567",         # 7 digits
    "123456789",       # 9 digits
    "1234567890",      # 10 digits
    "12345678901",     # 11 digits
    "123456789012345", # 15 digits
    "",                # empty
])
def test_invalid_gtin_lengths(invalid_len):
    assert validate_gtin_checksum(invalid_len) is False


# 12. Non-numeric characters in candidate
@pytest.mark.parametrize("non_numeric", [
    "893504950001A",
    "893-50495-00018",
    "ABCDEFGHIJKLM",
])
def test_non_numeric_barcode(non_numeric):
    assert validate_gtin_checksum(non_numeric) is False


# 13. Query Normalizer integration: valid barcode extracted into barcode field
def test_query_normalizer_extracts_valid_barcode():
    q = "Tra cứu nguồn gốc theo mã vạch 8935049500018 trên bao bì"
    res = normalize_query_parameters(q)
    assert res.barcode == "8935049500018"
    assert "8935049500018" in res.all_barcodes
    assert len(res.invalid_identifiers) == 0


# 14. Query Normalizer integration: invalid checksum barcode routed to invalid_identifiers
def test_query_normalizer_rejects_invalid_checksum_barcode():
    q = "Tra cứu nguồn gốc theo mã vạch 8935049500019 trên bao bì"
    res = normalize_query_parameters(q)
    assert res.barcode is None
    assert len(res.all_barcodes) == 0
    assert any(inv.get("type") == "barcode" and inv.get("value") == "8935049500019" for inv in res.invalid_identifiers)
