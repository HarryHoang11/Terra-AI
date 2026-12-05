# PHASE 17.2.7 — REPORT 06: VIETNAMESE & ENGLISH BILINGUAL INTELLIGENCE

## 1. Executive Summary

Terra Trace operates in a bilingual environment where Vietnamese regulatory terms, regional slang, unaccented inputs, and English technical terms co-exist. Phase 17.2.7 expanded `QueryNormalizer` with comprehensive domain synonym mapping and non-destructive tokenization that preserves alphanumeric identifiers.

---

## 2. Bilingual Domain Lexicon Expansion

The `VIETNAMESE_DOMAIN_SYNONYMS` dictionary was expanded across all 4 operational domains:

```python
VIETNAMESE_DOMAIN_SYNONYMS: Dict[DomainID, List[str]] = {
    DomainID.PRODUCT: [
        "sản phẩm", "hàng hóa", "lô hàng", "truy xuất", "nguồn gốc",
        "mã vạch", "bao bì", "hạn sử dụng", "ngày sản xuất", "nhà sản xuất",
        "kiểm định", "chứng nhận", "tiêu chuẩn", "tem nhãn",
    ],
    DomainID.RECALL: [
        "thu hồi", "cảnh báo", "đình chỉ", "thu hoi", "canh bao", "dinh chi",
        "vi phạm", "không đạt", "kém chất lượng", "nhiễm khuẩn", "vượt ngưỡng",
        "thu hồi khẩn cấp", "tiêu hủy", "tạm dừng lưu thông",
    ],
    DomainID.ENVIRONMENT: [
        "môi trường", "khí thải", "nước thải", "chỉ số", "nồng độ", "trạm đo",
        "quan trắc", "cảm biến", "aqi", "bụi mịn", "pm2.5", "pm10", "co2", "so2", "no2",
    ],
    DomainID.SUBSTANCE: [
        "hóa chất", "chất độc", "độc tính", "phụ gia", "thành phần", "cas",
        "ngộ độc", "nguy hại", "chì", "thủy ngân", "cadmium", "asen", "formalin",
    ],
}
```

---

## 3. Non-Destructive Tokenization & Lot Code Preservation

### Previous Flaw:
Standard stopword tokenizers stripped hyphens and short alphanumeric fragments, corrupting codes like `LOT-VN-2024-001` into unrelated tokens.

### Phase 17.2.7 Remediation:
1. **Protected Alphanumeric Patterns:** Any token matching `^[A-Z0-9]+([-_/][A-Z0-9]+)+$` is classified as an immutable identifier and completely bypassed during stopword filtering.
2. **Canonical Prefix Unification:** Queries utilizing Vietnamese prefix `LÔ-`, `LO-`, `Số lô:`, or `Lo:` are automatically canonicalized to standard `LOT-` representation before search dispatch.
3. **Accented / Unaccented Mapping:** Chemical substance names (e.g., `chi` -> `chì`, `thuy ngan` -> `thủy ngân`, `asen` -> `thạch tín/asen`) are mapped to canonical CAS and substance identifiers.

Empirical test verification (`tests/phase17_2_7/test_multilingual_normalizer.py`) confirms 100% preservation across accented, unaccented, and hyphenated lot query formats.
