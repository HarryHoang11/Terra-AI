"""Phase 17.2.2 Independent Adversarial Regression Suite: CAS Registry Number Validation.

Verifies official CAS checksum verification (sum(di * i) % 10 == R) and prefix normalization
(stripping 'CAS ', 'cas:', 'cas-') so downstream chemical tools match database keys.
Addresses FINDING-QN-04 and FINDING-QN-05.
"""

import pytest
from packages.agents.query_normalizer import validate_cas_checksum, normalize_query_parameters


# 1. Valid CAS: Formaldehyde (50-00-0)
def test_valid_cas_formaldehyde():
    is_valid, canonical = validate_cas_checksum("50-00-0")
    assert is_valid is True
    assert canonical == "50-00-0"


# 2. Valid CAS: Arsenic (7440-38-2)
def test_valid_cas_arsenic():
    is_valid, canonical = validate_cas_checksum("7440-38-2")
    assert is_valid is True
    assert canonical == "7440-38-2"


# 3. Valid CAS: Water (7732-18-5)
def test_valid_cas_water():
    is_valid, canonical = validate_cas_checksum("7732-18-5")
    assert is_valid is True
    assert canonical == "7732-18-5"


# 4. Valid CAS: Ethanol (64-17-5)
def test_valid_cas_ethanol():
    is_valid, canonical = validate_cas_checksum("64-17-5")
    assert is_valid is True
    assert canonical == "64-17-5"


# 5. Valid CAS: Caffeine (58-08-2)
def test_valid_cas_caffeine():
    is_valid, canonical = validate_cas_checksum("58-08-2")
    assert is_valid is True
    assert canonical == "58-08-2"


# 6. Invalid CAS: Checksum mismatch (50-00-9 instead of 50-00-0)
def test_invalid_cas_checksum_formaldehyde():
    is_valid, canonical = validate_cas_checksum("50-00-9")
    assert is_valid is False
    assert canonical is None


# 7. Invalid CAS: Checksum mismatch (7440-38-9 instead of 7440-38-2)
def test_invalid_cas_checksum_arsenic():
    is_valid, canonical = validate_cas_checksum("7440-38-9")
    assert is_valid is False
    assert canonical is None


# 8. Prefix stripping: 'CAS 50-00-0' -> '50-00-0' (FINDING-QN-04)
def test_prefix_stripping_space():
    is_valid, canonical = validate_cas_checksum("CAS 50-00-0")
    assert is_valid is True
    assert canonical == "50-00-0"


# 9. Prefix stripping: 'cas: 7440-38-2' -> '7440-38-2'
def test_prefix_stripping_colon():
    is_valid, canonical = validate_cas_checksum("cas: 7440-38-2")
    assert is_valid is True
    assert canonical == "7440-38-2"


# 10. Prefix stripping: 'CAS-64-17-5' -> '64-17-5'
def test_prefix_stripping_hyphen():
    is_valid, canonical = validate_cas_checksum("CAS-64-17-5")
    assert is_valid is True
    assert canonical == "64-17-5"


# 11. Malformed CAS syntax
@pytest.mark.parametrize("malformed", [
    "50000",          # Missing hyphens
    "50-0-0",          # Middle group must be 2 digits
    "123-4567-8",      # Middle group > 2 digits
    "1-23-4",          # First group must be >= 2 digits
    "12345678-23-4",   # First group > 7 digits
    "abc-de-f",        # Non-digits
])
def test_malformed_cas_syntax(malformed):
    is_valid, canonical = validate_cas_checksum(malformed)
    assert is_valid is False
    assert canonical is None


# 12. Query Normalizer extracts clean canonical CAS without prefix
def test_query_normalizer_clean_cas_extraction():
    q = "Đánh giá độc tính hóa chất sub_arsenic cas 7440-38-2"
    res = normalize_query_parameters(q)
    assert res.substance_id == "7440-38-2"
    assert "cas" not in res.substance_id.lower()


# 13. Query with invalid CAS checksum is tracked in invalid_identifiers
def test_query_normalizer_invalid_cas_checksum():
    q = "Kiểm tra chất Formaldehyde CAS 50-00-9 độc hại thế nào"
    res = normalize_query_parameters(q)
    assert res.substance_id is None
    assert any(inv.get("type") == "cas" for inv in res.invalid_identifiers)
