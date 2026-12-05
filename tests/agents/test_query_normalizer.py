"""Unit Tests for Query Parameter Normalization Engine (Phase 17.2 Task 2).

Covers all 12 mandated test scenarios:
1. Valid lot identification and normalization.
2. Valid barcode identification (EAN-13, EAN-8, UPC).
3. Missing identifiers in query.
4. Multiple identifiers in a single query.
5. Conflicting metadata vs query extraction.
6. Invalid identifier format rejection.
7. Identifiers enclosed in quotes.
8. Identifiers embedded in unrelated technical text (ISO, dates, decrees, phones).
9. Vietnamese natural-language queries.
10. English natural-language queries.
11. Explicitly negated identifiers (e.g. 'không phải lô X', 'not lot Y').
12. Ambiguous query scenarios.
"""

from __future__ import annotations

import pytest

from packages.agents.query_normalizer import (
    NormalizedQueryParams,
    normalize_query_parameters,
)


class TestQueryParameterNormalization:
    """Test suite covering the 12 query parameter normalization invariants."""

    # 1. Valid lot
    def test_valid_lot_normalization(self):
        q = "Kiểm tra chất lượng sản phẩm có số lô LOT-VALID-2026"
        res = normalize_query_parameters(q)
        assert res.lot == "LOT-VALID-2026"
        assert "LOT-VALID-2026" in res.all_lots
        assert not res.has_conflict

        q2 = "Check recall for batch no 9988-ABC"
        res2 = normalize_query_parameters(q2)
        assert res2.lot == "LOT-9988-ABC"
        assert "LOT-9988-ABC" in res2.all_lots

    # 2. Valid barcode
    def test_valid_barcode_normalization(self):
        q = "Tra cứu thông tin theo mã vạch 8935049500018 trên bao bì"
        res = normalize_query_parameters(q)
        assert res.barcode == "8935049500018"
        assert "8935049500018" in res.all_barcodes

        q_ean8 = "Scan EAN code 12345670 please"
        res_ean8 = normalize_query_parameters(q_ean8)
        assert res_ean8.barcode == "12345670"

    # 3. Missing identifiers
    def test_missing_identifiers(self):
        q = "Sản phẩm sữa chua này uống có an toàn không?"
        res = normalize_query_parameters(q)
        assert res.lot is None
        assert res.barcode is None
        assert len(res.all_lots) == 0
        assert len(res.all_barcodes) == 0

    # 4. Multiple identifiers
    def test_multiple_identifiers(self):
        q = "Kiểm tra lô hàng LOT-ALPHA-01 và lô LOT-BETA-02 cùng mã vạch 8931111111113"
        res = normalize_query_parameters(q)
        assert res.lot == "LOT-ALPHA-01"
        assert len(res.all_lots) == 2
        assert "LOT-ALPHA-01" in res.all_lots
        assert "LOT-BETA-02" in res.all_lots
        assert res.barcode == "8931111111113"

    # 5. Conflicting metadata and query
    def test_conflicting_metadata_and_query(self):
        q = "Kiểm tra sản phẩm số lô LOT-QUERY-999"
        meta = {"lot": "LOT-META-111"}
        res = normalize_query_parameters(q, metadata=meta)
        assert res.has_conflict is True
        assert len(res.conflict_details) == 1
        # Authoritative metadata preserved
        assert res.lot == "LOT-META-111"
        assert "LOT-META-111" in res.all_lots
        assert "LOT-QUERY-999" in res.all_lots

    # 6. Invalid identifier format
    def test_invalid_identifier_format(self):
        q = "Kiểm tra mã vạch 123 (quá ngắn) hoặc @@##$$ (ký tự rác)"
        res = normalize_query_parameters(q)
        assert res.barcode is None
        assert res.lot is None

    # 7. Identifier inside quoted text
    def test_identifier_inside_quoted_text(self):
        q = "Sản phẩm có in chữ 'LOT-QUOTED-44' và mã \"8939999999991\""
        res = normalize_query_parameters(q)
        assert res.lot == "LOT-QUOTED-44"
        assert res.barcode == "8939999999991"

    # 8. Identifier inside unrelated text (ISO, decrees, dates, phones)
    def test_unrelated_text_filtering(self):
        q = (
            "Sản phẩm đạt chuẩn ISO 9001:2015 theo Nghị định 15/2018/NĐ-CP, "
            "sản xuất ngày 20/11/2026, liên hệ hotline 0901234567, "
            "thuộc lô kiểm tra LOT-REAL-77"
        )
        res = normalize_query_parameters(q)
        assert res.lot == "LOT-REAL-77"
        assert len(res.all_lots) == 1
        # None of the decree numbers, phones, dates, or ISO standards should be extracted as barcode
        assert res.barcode is None

    # 9. Vietnamese natural-language queries
    def test_vietnamese_natural_language(self):
        q = "Cục an toàn thực phẩm có cảnh báo thu hồi đối với sữa bột số lô VN-2026-M không?"
        res = normalize_query_parameters(q)
        assert res.lot == "LOT-VN-2026-M"
        assert res.has_conflict is False

    # 10. English natural-language queries
    def test_english_natural_language(self):
        q = "Please verify whether infant formula under batch number LOT-US-8821 has any active FDA recall notice"
        res = normalize_query_parameters(q)
        assert res.lot == "LOT-US-8821"
        assert not res.has_conflict

    # 11. Negated identifiers
    def test_negated_identifiers(self):
        q = "Kiểm tra sản phẩm sữa tươi nhưng không phải lô LOT-EXCLUDED-01, hãy kiểm tra lô LOT-TARGET-02"
        res = normalize_query_parameters(q)
        assert "LOT-EXCLUDED-01" in res.negated_lots
        assert "LOT-EXCLUDED-01" not in res.all_lots
        assert res.lot == "LOT-TARGET-02"
        assert "LOT-TARGET-02" in res.all_lots

        q_en = "Analyze batch LOT-GOOD-01, not lot LOT-BAD-02"
        res_en = normalize_query_parameters(q_en)
        assert "LOT-BAD-02" in res_en.negated_lots
        assert res_en.lot == "LOT-GOOD-01"

    # 12. Ambiguous identifiers
    def test_ambiguous_identifiers(self):
        # Multiple lots without clear primary
        q_multi = "Kiểm tra các lô LOT-A1, LOT-B2, LOT-C3, LOT-D4"
        res_multi = normalize_query_parameters(q_multi)
        assert res_multi.is_ambiguous is True
        assert len(res_multi.all_lots) == 4

        # Safety query with zero identifiers
        q_vague = "Sản phẩm thực phẩm chức năng này có bị thu hồi không vậy kiểm tra giúp"
        res_vague = normalize_query_parameters(q_vague)
        assert res_vague.is_ambiguous is True
        assert res_vague.lot is None
        assert res_vague.barcode is None
