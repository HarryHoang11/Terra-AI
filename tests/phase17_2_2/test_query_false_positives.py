"""Phase 17.2.2 Independent Adversarial Regression Suite: False-Positive Filtering.

Verifies that QueryNormalizer does not mistake Vietnamese common nouns (accented and unaccented),
ISO standards, government decrees, dates, phone numbers, or currency amounts for lots or barcodes.
Addresses FINDING-QN-02.
"""

import pytest
from packages.agents.query_normalizer import normalize_query_parameters


# 1. Unaccented noun 'sua' does not collide as 'LOT-SUA' (FINDING-QN-02)
def test_unaccented_noun_sua_no_collision():
    q = "Kiem tra lo sua LOT-TH-2026-088 chat luong the nao"
    res = normalize_query_parameters(q)
    assert res.lot == "LOT-TH-2026-088"
    assert "LOT-SUA" not in res.all_lots
    assert len(res.all_lots) == 1


# 2. Unaccented noun 'hang' does not collide as 'LOT-HANG'
def test_unaccented_noun_hang_no_collision():
    q = "Kiem tra lo hang LOT-EXP-2026 xem co phai hang thu hoi khong"
    res = normalize_query_parameters(q)
    assert res.lot == "LOT-EXP-2026"
    assert "LOT-HANG" not in res.all_lots
    assert len(res.all_lots) == 1


# 3. Unaccented noun 'san pham' does not collide
def test_unaccented_noun_san_pham_no_collision():
    q = "Kiem tra lo san pham LOT-PROD-99 co dat tieu chuan khong"
    res = normalize_query_parameters(q)
    assert res.lot == "LOT-PROD-99"
    assert "LOT-SAN" not in res.all_lots
    assert "LOT-PHAM" not in res.all_lots
    assert len(res.all_lots) == 1


# 4. Packaging nouns 'hop', 'chai', 'lo' do not collide
def test_packaging_nouns_no_collision():
    q = "Kiem tra lo hop sua chua va chai nuoc ngot thuoc lo LOT-BEV-44"
    res = normalize_query_parameters(q)
    assert res.lot == "LOT-BEV-44"
    assert "LOT-HOP" not in res.all_lots
    assert "LOT-CHAI" not in res.all_lots
    assert "LOT-LO" not in res.all_lots
    assert len(res.all_lots) == 1


# 5. ISO standards are not extracted as barcodes or lots
def test_iso_standards_filtered():
    q = "San pham dat chung nhan ISO 9001:2015 va ISO 22000:2018 thuoc lo LOT-QUAL-11"
    res = normalize_query_parameters(q)
    assert res.lot == "LOT-QUAL-11"
    assert res.barcode is None
    assert len(res.all_barcodes) == 0


# 6. Government decrees and legal documents filtered
def test_legal_decrees_filtered():
    q = "Kiem tra theo Nghi dinh 15/2018/ND-CP va Thong tu 24/2019/TT-BYT doi voi lo LOT-REG-22"
    res = normalize_query_parameters(q)
    assert res.lot == "LOT-REG-22"
    assert res.barcode is None
    assert len(res.all_barcodes) == 0


# 7. Dates (DD/MM/YYYY and YYYY-MM-DD) are not extracted as barcodes
def test_dates_filtered():
    q = "San pham san xuat ngay 20/11/2026 han su dung 2027-11-20 lo LOT-DATE-33"
    res = normalize_query_parameters(q)
    assert res.lot == "LOT-DATE-33"
    assert res.barcode is None
    assert len(res.all_barcodes) == 0


# 8. Hotline phone numbers are not extracted as barcodes
def test_phone_numbers_filtered():
    q = "Lien he hotline 0901234567 hoac tong dai 19001234 de hoi ve lo LOT-CALL-55"
    res = normalize_query_parameters(q)
    assert res.lot == "LOT-CALL-55"
    assert res.barcode is None
    assert len(res.all_barcodes) == 0


# 9. Currency amounts and prices filtered
def test_currency_prices_filtered():
    q = "Gia ban 150000 d hoac 500.000 VND mot hop thuoc lo LOT-PRICE-66"
    res = normalize_query_parameters(q)
    assert res.lot == "LOT-PRICE-66"
    assert res.barcode is None
    assert len(res.all_barcodes) == 0


# 10. Technical environmental and quality standards (QCVN) filtered
def test_qcvn_standards_filtered():
    q = "Quy chuan ky thuat quoc gia QCVN 01-1:2018/BYT ap dung cho lo nuoc LOT-AQUA-88"
    res = normalize_query_parameters(q)
    assert res.lot == "LOT-AQUA-88"
    assert res.barcode is None


# 11. Conversational small talk yields clean empty identifiers
def test_conversational_query_clean():
    q = "Chuc ban mot ngay lam viec hieu qua va vui ve"
    res = normalize_query_parameters(q)
    assert res.lot is None
    assert res.barcode is None
    assert res.substance_id is None
    assert res.station_id is None
    assert len(res.all_lots) == 0
    assert len(res.all_barcodes) == 0
    assert len(res.invalid_identifiers) == 0
