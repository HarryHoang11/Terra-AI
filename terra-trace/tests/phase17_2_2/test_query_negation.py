"""Phase 17.2.2 Independent Adversarial Regression Suite: Query Negation Handling.

Verifies that QueryNormalizer correctly detects both accented and unaccented Vietnamese
and English negation prefixes, preventing negated identifiers from polluting the target search.
Addresses FINDING-QN-01.
"""

import pytest
from packages.agents.query_normalizer import normalize_query_parameters, extract_negated_identifiers


# 1. Standard accented Vietnamese negation
def test_accented_negation_lot():
    q = "Không kiểm tra lô LOT-OLD-111, hãy kiểm tra lô LOT-NEW-222"
    res = normalize_query_parameters(q)
    assert res.lot == "LOT-NEW-222"
    assert "LOT-OLD-111" in res.negated_lots
    assert "LOT-OLD-111" not in res.all_lots


# 2. Unaccented Vietnamese negation: 'khong kiem tra' (FINDING-QN-01)
def test_unaccented_khong_kiem_tra():
    q = "Khong kiem tra lo LOT-OLD-999, hay kiem tra lo LOT-NEW-111"
    res = normalize_query_parameters(q)
    assert res.lot == "LOT-NEW-111"
    assert "LOT-OLD-999" in res.negated_lots
    assert "LOT-OLD-999" not in res.all_lots


# 3. Unaccented Vietnamese negation: 'dung kiem tra'
def test_unaccented_dung_kiem_tra():
    q = "Dung kiem tra lo LOT-DUNG-001, chi xem lo LOT-REAL-002"
    res = normalize_query_parameters(q)
    assert res.lot == "LOT-REAL-002"
    assert "LOT-DUNG-001" in res.negated_lots


# 4. Unaccented Vietnamese negation: 'loai tru'
def test_unaccented_loai_tru():
    q = "Loai tru lo LOT-EXCLUDE-10, can xem xet lo LOT-INCLUDE-20"
    res = normalize_query_parameters(q)
    assert res.lot == "LOT-INCLUDE-20"
    assert "LOT-EXCLUDE-10" in res.negated_lots


# 5. Unaccented Vietnamese negation: 'bo qua'
def test_unaccented_bo_qua():
    q = "Bo qua lo LOT-SKIP-888, hay kiem tra lo LOT-TARGET-777"
    res = normalize_query_parameters(q)
    assert res.lot == "LOT-TARGET-777"
    assert "LOT-SKIP-888" in res.negated_lots


# 6. English negation: 'do not check'
def test_english_do_not_check():
    q = "Do not check batch LOT-IGNORE-01, please inspect batch LOT-ACTIVE-02"
    res = normalize_query_parameters(q)
    assert res.lot == "LOT-ACTIVE-02"
    assert "LOT-IGNORE-01" in res.negated_lots


# 7. English negation: 'exclude'
def test_english_exclude():
    q = "Exclude batch LOT-BAD-55, instead review batch LOT-GOOD-66"
    res = normalize_query_parameters(q)
    assert res.lot == "LOT-GOOD-66"
    assert "LOT-BAD-55" in res.negated_lots


# 8. Negated barcode: accented
def test_accented_negated_barcode():
    # 8935049500018 is valid GS1 EAN-13
    q = "Không kiểm tra mã vạch 8935049500018, chỉ kiểm tra mã vạch 8931111111113"
    res = normalize_query_parameters(q)
    assert res.barcode == "8931111111113"
    assert "8935049500018" in res.negated_barcodes
    assert "8935049500018" not in res.all_barcodes


# 9. Negated barcode: unaccented
def test_unaccented_negated_barcode():
    q = "khong kiem tra ma vach 8935049500018, hay kiem tra 8931111111113"
    res = normalize_query_parameters(q)
    assert res.barcode == "8931111111113"
    assert "8935049500018" in res.negated_barcodes
    assert "8935049500018" not in res.all_barcodes


# 10. Query containing only a negated identifier
def test_only_negated_lot():
    q = "Không kiểm tra lô hàng LOT-REJECT-999"
    res = normalize_query_parameters(q)
    assert res.lot is None
    assert len(res.all_lots) == 0
    assert "LOT-REJECT-999" in res.negated_lots


# 11. Multiple negated lots in single sentence
def test_multiple_negated_lots():
    q = "Loại trừ lô LOT-SKIP-1 và bỏ qua lô LOT-SKIP-2, chỉ kiểm tra lô LOT-RUN-3"
    res = normalize_query_parameters(q)
    assert res.lot == "LOT-RUN-3"
    assert "LOT-SKIP-1" in res.negated_lots
    assert "LOT-SKIP-2" in res.negated_lots
    assert "LOT-RUN-3" not in res.negated_lots


# 12. Direct extract_negated_identifiers test
def test_extract_negated_identifiers_direct():
    text = "Dung truy van lo LOT-NOPE-1 hoac bo qua ma vach 8935049500018"
    neg_lots, neg_barcodes = extract_negated_identifiers(text)
    assert "LOT-NOPE-1" in neg_lots
    assert "8935049500018" in neg_barcodes
