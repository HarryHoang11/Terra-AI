"""Deterministic verification and hand-calculated test suite for CER and WER metrics (Phase 9H).

Validates:
1. Symmetrical Unicode NFC normalization (including precomposed vs decomposed NFD).
2. Preservation of Vietnamese diacritics (vowels, tone marks, đ/Đ) without destructive stripping.
3. Whitespace normalization (tabs, newlines, multiple spaces collapsed to single space).
4. Word tokenization semantics (whitespace-based splitting).
5. Exact Levenshtein distance operations (insertions, deletions, substitutions).
6. Edge case handling:
   - Empty reference and empty hypothesis (0.0).
   - Empty reference and non-empty hypothesis (1.0).
   - Non-empty reference and empty hypothesis (1.0).
   - Reference with only whitespace (normalized to empty -> handles gracefully).
7. Hand-calculated mathematical test cases with exact expected CER and WER.
8. Aggregation math: Macro-average (unweighted) vs Micro-average (corpus-level weighted).
"""

import math
from typing import List
import unicodedata
import pytest

from services.vision.ocr_harness import PhysicalOCREvaluationHarness


# ============================================================================
# 1. Unicode Normalization & Vietnamese Diacritics
# ============================================================================

def test_unicode_nfc_normalization_symmetry():
    """Reference in NFD (decomposed) and Hypothesis in NFC (precomposed) must match identically (CER=0.0)."""
    # Text: "Sữa rửa mặt dịu nhẹ"
    text_nfc = "Sữa rửa mặt dịu nhẹ"
    text_nfd = unicodedata.normalize("NFD", text_nfc)

    assert text_nfc != text_nfd, "NFC and NFD byte representations must differ initially."
    assert len(text_nfd) > len(text_nfc), "NFD contains separate combining diacritical marks."

    # Normalized versions must be identical
    assert PhysicalOCREvaluationHarness.normalize_text(text_nfc) == PhysicalOCREvaluationHarness.normalize_text(text_nfd)

    # CER and WER must be exactly 0.0
    cer = PhysicalOCREvaluationHarness.compute_cer(text_nfd, text_nfc)
    wer = PhysicalOCREvaluationHarness.compute_wer(text_nfd, text_nfc)
    assert cer == 0.0
    assert wer == 0.0


def test_vietnamese_diacritic_preservation_not_stripped():
    """Normalization must preserve Vietnamese diacritics; stripping them would invalidate ground truth."""
    sample = "ĐẬP HỘP SẢN PHẨM DƯỢC LIỆU TERRA"
    normalized = PhysicalOCREvaluationHarness.normalize_text(sample)
    
    # Must preserve 'Đ', 'Ậ', 'Ộ', 'Ả', 'Ẩ', 'Ư', 'Ợ', 'Ệ'
    assert "Đ" in normalized
    assert "Ậ" in normalized
    assert "Ộ" in normalized
    assert "Ư" in normalized
    assert normalized == sample


def test_vietnamese_diacritic_substitution_penalized_correctly():
    """Substituting accented characters with unaccented ASCII must incur exact edit distance.
    
    Hand-calculated:
    Ref: "DƯỢC PHẨM"
    Hyp: "DUOC PHAM"
    Normalized Ref length = 9 chars ('D', 'Ư', 'Ợ', 'C', ' ', 'P', 'H', 'Ẩ', 'M')
    Substitutions:
      'Ư' -> 'U' (1)
      'Ợ' -> 'O' (1)
      'Ẩ' -> 'A' (1)
    Total char edit distance = 3
    CER = 3 / 9 = 0.333333...
    
    Words:
    Ref: ["DƯỢC", "PHẨM"] (2 words)
    Hyp: ["DUOC", "PHAM"] (2 words)
    Word substitutions = 2
    WER = 2 / 2 = 1.0
    """
    ref = "DƯỢC PHẨM"
    hyp = "DUOC PHAM"

    dist = PhysicalOCREvaluationHarness.calculate_levenshtein(
        PhysicalOCREvaluationHarness.normalize_text(ref),
        PhysicalOCREvaluationHarness.normalize_text(hyp),
    )
    assert dist == 3

    cer = PhysicalOCREvaluationHarness.compute_cer(ref, hyp)
    assert pytest.approx(cer, 1e-4) == 3.0 / 9.0

    wer = PhysicalOCREvaluationHarness.compute_wer(ref, hyp)
    assert wer == 1.0


# ============================================================================
# 2. Whitespace & Word Tokenization
# ============================================================================

def test_whitespace_collapse_and_stripping():
    """Tabs, newlines, and multiple consecutive spaces must collapse into a single space."""
    ref = "CÔNG TY   DƯỢC PHẨM\n\n\tTERRA\r\nVIỆT NAM  "
    expected = "CÔNG TY DƯỢC PHẨM TERRA VIỆT NAM"

    assert PhysicalOCREvaluationHarness.normalize_text(ref) == expected
    assert PhysicalOCREvaluationHarness.compute_cer(ref, expected) == 0.0
    assert PhysicalOCREvaluationHarness.compute_wer(ref, expected) == 0.0


def test_word_tokenization_whitespace_splitting():
    """Word error rate splits tokens by whitespace."""
    ref = "HSD: 2028-01-14"
    words = PhysicalOCREvaluationHarness.normalize_text(ref).split()
    assert words == ["HSD:", "2028-01-14"]


# ============================================================================
# 3. Hand-Calculated Mathematical Test Cases
# ============================================================================

def test_hand_calculated_exact_match():
    """Identical strings: CER = 0.0, WER = 0.0."""
    text = "Lô SX: LOT-TG2026-001"
    assert PhysicalOCREvaluationHarness.compute_cer(text, text) == 0.0
    assert PhysicalOCREvaluationHarness.compute_wer(text, text) == 0.0


def test_hand_calculated_single_substitution():
    """Ref: 'LOT-TG2026-001' (14 chars, 1 word).
    Hyp: 'LOT-TG2028-001' (14 chars, 1 word).
    Edit distance = 1 ('6' -> '8').
    CER = 1 / 14 = 0.071428...
    WER = 1 / 1 = 1.0
    """
    ref = "LOT-TG2026-001"
    hyp = "LOT-TG2028-001"

    cer = PhysicalOCREvaluationHarness.compute_cer(ref, hyp)
    wer = PhysicalOCREvaluationHarness.compute_wer(ref, hyp)

    assert pytest.approx(cer, 1e-4) == 1.0 / 14.0
    assert wer == 1.0


def test_hand_calculated_single_deletion():
    """Ref: 'HSD: 2028-01-14' (15 chars, 2 words: ['HSD:', '2028-01-14']).
    Hyp: 'HSD 2028-01-14'  (14 chars, 2 words: ['HSD', '2028-01-14']).
    Deleted ':' (1 deletion).
    CER = 1 / 15 = 0.066666...
    Words: 'HSD:' replaced by 'HSD' -> 1 word substitution.
    WER = 1 / 2 = 0.50
    """
    ref = "HSD: 2028-01-14"
    hyp = "HSD 2028-01-14"

    cer = PhysicalOCREvaluationHarness.compute_cer(ref, hyp)
    wer = PhysicalOCREvaluationHarness.compute_wer(ref, hyp)

    assert pytest.approx(cer, 1e-4) == 1.0 / 15.0
    assert wer == 0.50


def test_hand_calculated_insertion():
    """Ref: 'NSX: 2026' (9 chars, 2 words: ['NSX:', '2026']).
    Hyp: 'NSX: A 2026' (11 chars, 3 words: ['NSX:', 'A', '2026']).
    Inserted ' A' (2 chars: space + 'A').
    Levenshtein distance = 2.
    CER = 2 / 9 = 0.222222...
    Words: Inserted 'A' into sequence -> 1 insertion edit.
    WER = 1 / 2 = 0.50
    """
    ref = "NSX: 2026"
    hyp = "NSX: A 2026"

    dist = PhysicalOCREvaluationHarness.calculate_levenshtein(
        PhysicalOCREvaluationHarness.normalize_text(ref),
        PhysicalOCREvaluationHarness.normalize_text(hyp),
    )
    assert dist == 2

    cer = PhysicalOCREvaluationHarness.compute_cer(ref, hyp)
    wer = PhysicalOCREvaluationHarness.compute_wer(ref, hyp)

    assert pytest.approx(cer, 1e-4) == 2.0 / 9.0
    assert wer == 0.50


def test_hand_calculated_transposition():
    """Standard Levenshtein treats transposition of adjacent characters as 1 deletion + 1 insertion (cost 2)
    or 2 substitutions (cost 2).
    Ref: 'AB'
    Hyp: 'BA'
    Dist = 2.
    CER = 2 / 2 = 1.0
    """
    ref = "AB"
    hyp = "BA"
    assert PhysicalOCREvaluationHarness.calculate_levenshtein(ref, hyp) == 2
    assert PhysicalOCREvaluationHarness.compute_cer(ref, hyp) == 1.0


# ============================================================================
# 4. Boundary Cases (Empty strings, whitespace only, zero denominators)
# ============================================================================

def test_empty_reference_and_empty_hypothesis():
    """Both empty: CER = 0.0, WER = 0.0."""
    assert PhysicalOCREvaluationHarness.compute_cer("", "") == 0.0
    assert PhysicalOCREvaluationHarness.compute_wer("", "") == 0.0


def test_empty_reference_and_non_empty_hypothesis():
    """Empty reference with non-empty hypothesis: CER = 1.0, WER = 1.0."""
    assert PhysicalOCREvaluationHarness.compute_cer("", "non empty") == 1.0
    assert PhysicalOCREvaluationHarness.compute_wer("", "non empty") == 1.0


def test_non_empty_reference_and_empty_hypothesis():
    """Non-empty reference with empty hypothesis: CER = 1.0, WER = 1.0."""
    assert PhysicalOCREvaluationHarness.compute_cer("expected text", "") == 1.0
    assert PhysicalOCREvaluationHarness.compute_wer("expected text", "") == 1.0


def test_whitespace_only_reference_treated_as_empty():
    """Reference containing only spaces/newlines: normalized to empty string."""
    assert PhysicalOCREvaluationHarness.compute_cer("   \n\t  ", "") == 0.0
    assert PhysicalOCREvaluationHarness.compute_wer("   \n\t  ", "") == 0.0
    assert PhysicalOCREvaluationHarness.compute_cer("   \n\t  ", "something") == 1.0


def test_cer_upper_bound_capped_at_one():
    """Massive insertions cannot blow up CER beyond 1.0."""
    ref = "A"
    hyp = "A" + "B" * 100
    cer = PhysicalOCREvaluationHarness.compute_cer(ref, hyp)
    assert cer == 1.0


def test_wer_upper_bound_capped_at_one():
    """Massive word insertions cannot blow up WER beyond 1.0."""
    ref = "ONE"
    hyp = "ONE TWO THREE FOUR FIVE SIX SEVEN EIGHT"
    wer = PhysicalOCREvaluationHarness.compute_wer(ref, hyp)
    assert wer == 1.0


# ============================================================================
# 5. Multi-Sample Aggregation Mathematics (Macro vs Micro)
# ============================================================================

def test_aggregation_macro_vs_micro_averaging():
    """Verify the mathematical distinction between unweighted macro-average and corpus micro-average.
    
    Sample 1 (short):
      Ref: "LOT1" (4 chars, 1 word)
      Hyp: "LOT2" (4 chars, 1 word)
      CER_1 = 1/4 = 0.25
      WER_1 = 1/1 = 1.0
      
    Sample 2 (long):
      Ref: "CONG TY DUOC PHAM TERRA VIET NAM" (32 chars, 7 words)
      Hyp: "CONG TY DUOC PHAM TERRA VIET NAM" (exact match)
      CER_2 = 0/32 = 0.0
      WER_2 = 0/7 = 0.0
      
    Macro-average:
      Macro CER = (0.25 + 0.0) / 2 = 0.125 (12.5%)
      Macro WER = (1.0 + 0.0) / 2 = 0.50 (50.0%)
      
    Micro-average (Corpus-level):
      Total char edit distance = 1 + 0 = 1
      Total ref chars = 4 + 32 = 36
      Micro CER = 1 / 36 = 0.02777... (2.78%)
      
      Total word edit distance = 1 + 0 = 1
      Total ref words = 1 + 7 = 8
      Micro WER = 1 / 8 = 0.125 (12.5%)
    """
    sample1_ref = "LOT1"
    sample1_hyp = "LOT2"
    sample2_ref = "CONG TY DUOC PHAM TERRA VIET NAM"
    sample2_hyp = "CONG TY DUOC PHAM TERRA VIET NAM"

    cer1 = PhysicalOCREvaluationHarness.compute_cer(sample1_ref, sample1_hyp)
    wer1 = PhysicalOCREvaluationHarness.compute_wer(sample1_ref, sample1_hyp)
    cer2 = PhysicalOCREvaluationHarness.compute_cer(sample2_ref, sample2_hyp)
    wer2 = PhysicalOCREvaluationHarness.compute_wer(sample2_ref, sample2_hyp)

    # Macro averages
    macro_cer = (cer1 + cer2) / 2
    macro_wer = (wer1 + wer2) / 2
    assert macro_cer == 0.125
    assert macro_wer == 0.50

    # Micro accumulators
    dist1_c = PhysicalOCREvaluationHarness.calculate_levenshtein(
        PhysicalOCREvaluationHarness.normalize_text(sample1_ref),
        PhysicalOCREvaluationHarness.normalize_text(sample1_hyp),
    )
    dist2_c = PhysicalOCREvaluationHarness.calculate_levenshtein(
        PhysicalOCREvaluationHarness.normalize_text(sample2_ref),
        PhysicalOCREvaluationHarness.normalize_text(sample2_hyp),
    )
    total_ref_chars = len(PhysicalOCREvaluationHarness.normalize_text(sample1_ref)) + len(PhysicalOCREvaluationHarness.normalize_text(sample2_ref))
    micro_cer = (dist1_c + dist2_c) / total_ref_chars
    assert pytest.approx(micro_cer, 1e-4) == 1.0 / 36.0

    dist1_w = PhysicalOCREvaluationHarness.calculate_levenshtein(
        PhysicalOCREvaluationHarness.normalize_text(sample1_ref).split(),
        PhysicalOCREvaluationHarness.normalize_text(sample1_hyp).split(),
    )
    dist2_w = PhysicalOCREvaluationHarness.calculate_levenshtein(
        PhysicalOCREvaluationHarness.normalize_text(sample2_ref).split(),
        PhysicalOCREvaluationHarness.normalize_text(sample2_hyp).split(),
    )
    total_ref_words = len(PhysicalOCREvaluationHarness.normalize_text(sample1_ref).split()) + len(PhysicalOCREvaluationHarness.normalize_text(sample2_ref).split())
    micro_wer = (dist1_w + dist2_w) / total_ref_words
    assert micro_wer == 1.0 / 8.0

