"""Unit Tests for Multilingual (Vietnamese & English) Normalizer & Synonym Expansion (Phase 17.2.7)."""

import pytest

from packages.agents.query_normalizer import (
    QueryNormalizer,
    VIETNAMESE_DOMAIN_SYNONYMS,
    expand_domain_synonyms,
)
from packages.schemas.domain import DomainID


def test_vietnamese_domain_synonyms_expansion():
    """Verify domain synonym expansion for Vietnamese food safety and chemical terms."""
    syns_msg = expand_domain_synonyms("Mì chính có chứa chất độc không?")
    assert any("bột ngọt" in s for s in syns_msg)
    
    syns_borax = expand_domain_synonyms("Kiểm tra hàn the trong chả lụa")
    assert any("borax" in s for s in syns_borax)
    assert any("giò lụa" in s for s in syns_borax)
    
    syns_vang_o = expand_domain_synonyms("Pha vang o vao thit ga")
    assert any("vàng ô" in s or "auramine" in s for s in syns_vang_o)


def test_non_destructive_alphanumeric_lot_preservation():
    """Verify that Vietnamese stop-word cleaning never strips alphanumeric lot identifiers."""
    normalizer = QueryNormalizer()
    
    q1 = "Kiểm tra hàng hóa sản phẩm sữa hộp số lô LOT-VN-2026-99"
    res1 = normalizer.normalize(q1)
    assert res1.lot == "LOT-VN-2026-99"
    assert res1.is_ambiguous is False
    
    q2 = "Lô LÔ-AB-1234 có an toàn không?"
    res2 = normalizer.normalize(q2)
    assert res2.lot == "LOT-AB-1234"
    assert res2.is_ambiguous is False


def test_unaccented_vietnamese_substance_recognition():
    """Verify that unaccented Vietnamese queries detect domain substance without ambiguity."""
    normalizer = QueryNormalizer()
    
    q = "kiem tra doc chat han the trong thuc pham"
    res = normalizer.normalize(q)
    assert DomainID.SUBSTANCE in res.detected_domains
    assert res.is_ambiguous is False


def test_negated_lot_extraction_multilingual():
    """Verify that negated lot codes in both Vietnamese and English are properly excluded."""
    normalizer = QueryNormalizer()
    
    q_vi = "Kiểm tra lô LOT-VALID-10 nhưng không phải lô LOT-EXCLUDED-20"
    res_vi = normalizer.normalize(q_vi)
    assert res_vi.lot == "LOT-VALID-10"
    assert "LOT-EXCLUDED-20" in res_vi.negated_lots
    
    q_en = "Check lot LOT-VALID-30 and exclude LOT-IGNORE-40"
    res_en = normalizer.normalize(q_en)
    assert res_en.lot == "LOT-VALID-30"
    assert "LOT-IGNORE-40" in res_en.negated_lots
