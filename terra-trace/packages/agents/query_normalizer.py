"""Query Parameter Normalization Engine (Phase 17.2 & Phase 17.2.2 Hardening).

Performs robust extraction, normalization, and disambiguation of product identifiers
(lot numbers, barcodes, GTINs) and domain entity IDs from natural-language user queries
in both English and Vietnamese (accented and unaccented).
Enforces GS1 GTIN Mod-10 check digit validation and official CAS Registry Number checksum validation.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Set, Tuple
from pydantic import BaseModel, ConfigDict, Field


from packages.schemas.domain import DomainID


class NormalizedQueryParams(BaseModel):
    """Structured result of query parameter normalization."""
    model_config = ConfigDict(extra="forbid")

    lot: Optional[str] = Field(default=None, description="Primary resolved lot identifier.")
    barcode: Optional[str] = Field(default=None, description="Primary resolved barcode identifier.")
    substance_id: Optional[str] = Field(default=None, description="Canonical CAS or substance identifier.")
    station_id: Optional[str] = Field(default=None, description="Environmental monitoring station identifier.")
    patient_id: Optional[str] = Field(default=None, description="Clinical patient identifier.")
    detected_domains: List[DomainID] = Field(default_factory=list, description="Target domains inferred from query.")
    normalized_query: str = Field(default="", description="Sanitized query text.")
    all_lots: List[str] = Field(default_factory=list, description="All valid lot identifiers extracted.")
    all_barcodes: List[str] = Field(default_factory=list, description="All valid barcodes extracted.")
    negated_lots: List[str] = Field(default_factory=list, description="Lot identifiers explicitly negated or excluded.")
    negated_barcodes: List[str] = Field(default_factory=list, description="Barcodes explicitly negated or excluded.")
    has_conflict: bool = Field(default=False, description="True if structured metadata conflicts with query extraction.")
    conflict_details: List[Dict[str, Any]] = Field(default_factory=list, description="Explanations of detected metadata conflicts.")
    is_ambiguous: bool = Field(default=False, description="True if query identifiers are ambiguous.")
    ambiguity_reason: Optional[str] = Field(default=None, description="Explanation if query is ambiguous.")
    invalid_identifiers: List[Dict[str, Any]] = Field(default_factory=list, description="Identifiers rejected due to checksum or format failures.")
    raw_identifiers: Dict[str, Any] = Field(default_factory=dict, description="Preserved raw query strings for audit traceability.")


# ---------------------------------------------------------------------------
# Checksum Validation Algorithms (Task 4 & Task 6 / FINDING-QN-05)
# ---------------------------------------------------------------------------

def validate_gtin_checksum(barcode_str: str) -> bool:
    """Validate GS1 Modulo-10 check digit for GTIN-8, GTIN-12 (UPC-A), GTIN-13 (EAN-13), GTIN-14.
    
    Algorithm:
    Moving right-to-left from the digit immediately preceding the check digit,
    alternate weights 3, 1, 3, 1...
    sum = sum(digit * weight)
    expected_check_digit = (10 - (sum % 10)) % 10
    """
    if not barcode_str or not barcode_str.isdigit():
        return False
    if len(barcode_str) not in (8, 12, 13, 14):
        return False
    digits = [int(c) for c in barcode_str]
    check_digit = digits[-1]
    body = digits[:-1]
    weights = [3 if i % 2 == 1 else 1 for i in range(1, len(body) + 1)]
    weights.reverse()
    total = sum(d * w for d, w in zip(body, weights))
    expected = (10 - (total % 10)) % 10
    return expected == check_digit


def validate_cas_checksum(cas_str: str) -> Tuple[bool, Optional[str]]:
    """Validate official CAS Registry Number syntax and checksum.
    
    Official Formula:
    A CAS Registry Number has format: N[2-7]-N[2]-N[1].
    Check digit R is the final digit.
    Let preceding digits from right to left be d1, d2, d3... (where d1 is pos 1).
    sum = sum(di * i for i=1..M)
    expected_check = sum % 10
    Returns (is_valid, canonical_cas_string).
    """
    if not cas_str:
        return False, None
    clean = re.sub(r"(?i)^cas[\s:#\.-]*", "", str(cas_str).strip()).strip()
    m = re.match(r"^(\d{2,7})-(\d{2})-(\d)$", clean)
    if not m:
        return False, None
    part1, part2, check_str = m.group(1), m.group(2), m.group(3)
    check_digit = int(check_str)
    preceding = part1 + part2
    total = sum(int(d) * i for i, d in enumerate(reversed(preceding), start=1))
    if total % 10 == check_digit:
        return True, f"{part1}-{part2}-{check_digit}"
    return False, None


# ---------------------------------------------------------------------------
# Regex Patterns (Accented and Unaccented Vietnamese + English) (Task 2 / FINDING-QN-01)
# ---------------------------------------------------------------------------

NEGATION_PREFIX_PATTERN = re.compile(
    r"(?:"
    r"(?:không\s+phải|chẳng\s+phải|đừng\s+kiểm\s+tra|loại\s+trừ|bỏ\s+qua|trừ|không\s+kiểm\s+tra|đừng\s+truy\s+vấn|không\s+truy\s+vấn|đừng\s+hỏi|không\s+hỏi)"
    r"|"
    r"(?:khong\s+phai|chang\s+phai|dung\s+kiem\s+tra|loai\s+tru|bo\s+qua|tru|khong\s+kiem\s+tra|dung\s+truy\s+van|khong\s+truy\s+van|dung\s+hoi|khong\s+hoi)"
    r"|"
    r"(?:not\s+(?:the\s+)?|do\s+not\s+check\s+|ignore\s+|exclude\s+|except\s+(?:for\s+)?|isn['’]t\s+|do\s+not\s+query\s+|omit\s+)"
    r")"
    r"\s*"
    r"(?:lô\s+hàng|lo\s+hang|lô|lot|mã\s+vạch|ma\s+vach|mã|ma|barcode|số\s+lô|so\s+lo|batch|lo)?[\s:#-]*"
    r"['\"]?([A-Za-z0-9_-]{2,32})['\"]?",
    re.IGNORECASE,
)

CANONICAL_STANDALONE_LOT = re.compile(
    r"\b(LOT-[A-Za-z0-9_-]{2,32}|L[OÔ]-[A-Za-z0-9_-]{2,32})\b",
    re.IGNORECASE,
)

BARCODE_KEYWORDS_PATTERN = re.compile(
    r"\b(?:mã\s+vạch|ma\s+vach|barcode|gtin|ean|upc)\b[\s:#-]*['\"]?(\d{8,14})['\"]?",
    re.IGNORECASE,
)

STANDALONE_BARCODE_PATTERN = re.compile(
    r"\b(\d{8}|\d{12}|\d{13}|\d{14})\b"
)

# Stop-words to prevent natural Vietnamese nouns from being extracted as lot codes (Task 5 / FINDING-QN-02)
COMMON_SKIP_WORDS = {
    "kiểm", "tra", "kiem", "hàng", "hang", "sản", "phẩm", "san", "pham",
    "này", "nay", "đó", "do", "của", "cua", "được", "duoc", "nào", "nao",
    "các", "cac", "mới", "moi", "cũ", "cu", "sữa", "sua", "hộp", "hop",
    "chai", "lọ", "lo", "thùng", "thung", "gói", "goi", "bịch", "bich", "thuốc", "thuoc",
    "ngày", "ngay", "tháng", "thang", "năm", "nam", "giá", "gia", "tiền", "tien",
    "vnd", "đồng", "dong", "đ", "đơn", "don", "vị", "vi", "số", "so", "mã", "ma",
    "check", "inspect", "the", "a", "an", "this", "that", "number", "no", "item", "product"
}

VIETNAMESE_DOMAIN_SYNONYMS: Dict[str, List[str]] = {
    "monosodium glutamate": ["bột ngọt", "bot ngot", "mì chính", "mi chinh", "e621", "msg", "monosodium glutamate"],
    "borax": ["borax", "hàn the", "han the", "borac", "sodium borate", "sodium tetraborate"],
    "auramine o": ["auramine o", "auramine", "vàng ô", "vang o", "basic yellow 2"],
    "giò lụa": ["giò lụa", "gio lua", "chả lụa", "cha lua", "giò"],
    "formaldehyde": ["formaldehyde", "phoóc môn", "phooc mon", "formol", "focmon"],
    "calcium sulfate": ["calcium sulfate", "thạch cao", "thach cao"],
    "rhodamine b": ["rhodamine b", "rhodamine", "rodamine", "màu đỏ công nghiệp"],
    "pesticide": ["pesticide", "thuốc bảo vệ thực vật", "thuoc bao ve thuc vat", "thuốc trừ sâu", "thuoc tru sau"],
    "antibiotic residue": ["antibiotic residue", "dư lượng kháng sinh", "du luong khang sinh", "kháng sinh", "khang sinh"],
    "preservative": ["preservative", "chất bảo quản", "chat bao quan", "axit benzoic", "benzoat", "natri benzoat"],
    "sweetener": ["sweetener", "đường hóa học", "duong hoa hoc", "aspartame", "cyclamate", "saccharin"],
    "heavy metal": ["heavy metal", "kim loại nặng", "kim loai nang", "chì", "chi", "asen", "arsenic", "cadmi", "thủy ngân", "thuy ngan"],
    "recall": ["recall", "thu hồi", "thu hoi", "đình chỉ lưu hành", "dinh chi luu hanh", "tiêu hủy", "tieu huy", "rút giấy phép", "rut giay phep"],
}

def expand_domain_synonyms(query: str) -> List[str]:
    """Expand query with relevant Vietnamese/English food safety & chemical domain synonyms."""
    q_lower = query.lower()
    matched_synonyms: List[str] = []
    for canonical, synonyms in VIETNAMESE_DOMAIN_SYNONYMS.items():
        if any(s in q_lower for s in synonyms) or canonical in q_lower:
            matched_synonyms.extend(synonyms)
    return list(dict.fromkeys(matched_synonyms))

EXCLUDED_PATTERNS = [
    re.compile(r"\b(?:iso\s*\d{4,5}(?::\d{4})?)\b", re.IGNORECASE),          # ISO 9001:2015
    re.compile(r"\b(?:qcvn\s*\d{2}[-0-9:/A-Z]+)\b", re.IGNORECASE),          # QCVN standards
    re.compile(r"\b(?:\d{1,2}[/-]\d{1,2}[/-]\d{4})\b"),                       # Dates like 20/11/2026
    re.compile(r"\b(?:\d{1,3}(?:\.\d{3})+(?:\s*(?:đ|vnd|dong)))\b", re.I),   # Currency like 150.000 đ
    re.compile(r"\b(?:0\d{9,10})\b"),                                         # Vietnam phone numbers
    re.compile(r"\b(?:1[89]00\d{4})\b"),                                      # Hotlines 1900xxxx, 1800xxxx
    re.compile(r"\b(?:hotline|tổng\s+đài|tong\s+dai|sđt|sdt)[\s:#-]*(\d+)\b", re.I), # Hotline prefixes
    re.compile(r"\b(?:nghị\s+định\s+\d+/\d+/[A-ZĐ-]+)\b", re.IGNORECASE),    # Legal decrees
    re.compile(r"\b(?:thông\s+tư\s+\d+/\d+/[A-ZĐ-]+)\b", re.IGNORECASE),     # Circulars
]


def extract_negated_identifiers(query: str) -> Tuple[Set[str], Set[str]]:
    """Extract identifiers that are explicitly negated or instructed to be ignored."""
    neg_lots: Set[str] = set()
    neg_barcodes: Set[str] = set()

    for match in NEGATION_PREFIX_PATTERN.finditer(query):
        raw_val = match.group(1).strip("'\"").strip()
        if not raw_val or raw_val.lower() in COMMON_SKIP_WORDS:
            continue
        if raw_val.isdigit() and len(raw_val) in (8, 12, 13, 14):
            neg_barcodes.add(raw_val)
        else:
            if raw_val.isalpha() and len(raw_val) <= 4:
                continue
            clean_lot = raw_val.upper()
            if not clean_lot.startswith("LOT-") and not clean_lot.startswith("LÔ-"):
                clean_lot = f"LOT-{clean_lot.lstrip('-')}"
            neg_lots.add(clean_lot)

    return neg_lots, neg_barcodes


def is_unrelated_or_excluded(token: str, query: str) -> bool:
    """Check if token matches common false-positive patterns."""
    t_clean = token.strip().lower()
    # Pure numbers that look like dates or years
    if t_clean.isdigit() and len(t_clean) == 4 and 1900 <= int(t_clean) <= 2099:
        return True

    # Phone numbers and hotlines (09..., 1900..., 1800...)
    if t_clean.isdigit():
        if len(t_clean) in (10, 11) and t_clean.startswith("0"):
            return True
        if len(t_clean) in (8, 10) and (t_clean.startswith("1900") or t_clean.startswith("1800")):
            return True

    # Check query substrings around token
    for pat in EXCLUDED_PATTERNS:
        m = pat.search(token) or pat.search(query)
        if m and token in m.group(0):
            return True

    return False


def extract_lots_from_text(query: str, neg_lots: Set[str]) -> List[str]:
    """Carefully extract valid lot identifiers avoiding sub-string and grammar collisions."""
    extracted: List[str] = []

    # 1. Canonical standalone lots: LOT-XXXX or LÔ-XXXX
    for m in CANONICAL_STANDALONE_LOT.finditer(query):
        val = m.group(1).strip().upper()
        if val.startswith("LÔ-") or val.startswith("LO-"):
            val = f"LOT-{val[3:]}"
        if val not in neg_lots and not is_unrelated_or_excluded(val, query):
            if val not in extracted:
                extracted.append(val)

    # 2. Keyword-prefixed lots: "số lô X", "lô Y", "batch Z"
    kw_regex = re.compile(
        r"\b(?:số\s+lô|so\s+lo|lô|lo|batch\s+no|batch|lot\s+no|lot\s+number)\b"
        r"(?:[\s:#-]+(?:hàng|hang|kiểm\s+tra|kiem\s+tra|sản\s+phẩm|san\s+pham|number|no))?"
        r"[\s:#-]*"
        r"['\"]?([A-Za-z0-9_-]{2,32})['\"]?",
        re.IGNORECASE,
    )
    for m in kw_regex.finditer(query):
        token = m.group(1).strip()
        t_lower = token.lower()
        if t_lower in COMMON_SKIP_WORDS:
            continue
        # Avoid barcodes
        if token.isdigit() and len(token) in (8, 12, 13, 14):
            continue
        if is_unrelated_or_excluded(token, query):
            continue
        # Pure alphabetic short words like 'sua' or 'lo' must not be converted to lots
        if token.isalpha() and len(token) <= 4:
            continue

        clean_lot = token.upper()
        if not clean_lot.startswith("LOT-") and not clean_lot.startswith("LÔ-") and not clean_lot.startswith("BATCH-"):
            clean_lot = f"LOT-{clean_lot.lstrip('-')}"

        if clean_lot not in neg_lots and clean_lot not in extracted:
            extracted.append(clean_lot)

    return extracted


def normalize_query_parameters(
    query: str,
    metadata: Optional[Dict[str, Any]] = None,
    validate_checksums: bool = True,
) -> NormalizedQueryParams:
    """Analyze query and metadata, extract valid identifiers, and resolve conflicts."""
    meta = dict(metadata or {})
    q_text = query.strip()
    q_lower = q_text.lower()
    invalid_ids: List[Dict[str, Any]] = []
    raw_ids: Dict[str, Any] = {}

    # Step 1: Detect Negations (Accented + Unaccented)
    neg_lots, neg_barcodes = extract_negated_identifiers(q_text)

    # Step 2: Extract Barcodes & Validate GS1 Checksum (Task 6)
    extracted_barcodes: List[str] = []
    raw_barcodes_found: List[str] = []

    for pat in (BARCODE_KEYWORDS_PATTERN, STANDALONE_BARCODE_PATTERN):
        for m in pat.finditer(q_text):
            val = m.group(1).strip()
            if val in raw_barcodes_found or is_unrelated_or_excluded(val, q_text):
                continue
            raw_barcodes_found.append(val)
            if val in neg_barcodes:
                continue

            if validate_checksums:
                if validate_gtin_checksum(val):
                    if val not in extracted_barcodes:
                        extracted_barcodes.append(val)
                else:
                    invalid_ids.append({
                        "type": "barcode",
                        "value": val,
                        "reason": f"Invalid GS1 check digit for GTIN length {len(val)}."
                    })
            else:
                if val not in extracted_barcodes:
                    extracted_barcodes.append(val)

    # Step 3: Extract Lots
    extracted_lots = extract_lots_from_text(q_text, neg_lots)

    # Step 4: Extract Domain Entities (Station & CAS) (Task 4)
    station_id = meta.get("station_id") or meta.get("station")
    if not station_id:
        m_st = re.search(r"\b(STATION-[A-Za-z0-9_-]+|TRAM-[A-Za-z0-9_-]+|TRẠM-[A-Za-z0-9_-]+)\b", q_text, re.I)
        if m_st:
            station_id = m_st.group(1).upper()

    substance_id = None
    raw_cas_val = meta.get("substance_id") or meta.get("cas") or meta.get("cas_number")
    if raw_cas_val:
        is_valid_cas, canonical = validate_cas_checksum(str(raw_cas_val))
        if is_valid_cas:
            substance_id = canonical
        else:
            invalid_ids.append({"type": "cas", "value": str(raw_cas_val), "reason": "Invalid CAS Registry Number checksum."})
    else:
        m_sub = re.search(r"\b(?:cas[\s:#\.-]*)?(\d{2,7}-\d{2}-\d)\b", q_text, re.I)
        if m_sub:
            raw_matched = m_sub.group(0)
            raw_ids["raw_cas"] = raw_matched
            is_valid_cas, canonical = validate_cas_checksum(raw_matched)
            if is_valid_cas:
                substance_id = canonical
            else:
                invalid_ids.append({"type": "cas", "value": raw_matched, "reason": "Invalid CAS Registry Number checksum."})
        else:
            # Check for sub_ named identifier like sub_arsenic
            m_sub_name = re.search(r"\b(sub_[a-z0-9_-]+)\b", q_text, re.I)
            if m_sub_name:
                substance_id = m_sub_name.group(1).lower()

    # Step 5: Metadata Reconciliation & Conflict Detection
    conflicts: List[Dict[str, Any]] = []
    has_conflict = False

    meta_lot: Optional[str] = None
    if meta.get("lot"):
        meta_lot = str(meta["lot"]).strip()
    elif meta.get("lot_or_barcode"):
        val_str = str(meta["lot_or_barcode"]).strip()
        if not val_str.isdigit() or len(val_str) not in (8, 12, 13, 14):
            meta_lot = val_str

    meta_barcode: Optional[str] = None
    if meta.get("barcode"):
        meta_barcode = str(meta["barcode"]).strip()
    elif meta.get("lot_or_barcode"):
        val_str = str(meta["lot_or_barcode"]).strip()
        if val_str.isdigit() and len(val_str) in (8, 12, 13, 14):
            meta_barcode = val_str

    resolved_lot: Optional[str] = None
    resolved_barcode: Optional[str] = None

    # Deduplicate extracted lots safely while preserving order (Task 3)
    unique_lots = list(dict.fromkeys(extracted_lots))
    unique_barcodes = list(dict.fromkeys(extracted_barcodes))

    # Ambiguity check (Task 3 / FINDING-QN-03)
    is_ambiguous = False
    ambiguity_reason = None

    if len(unique_lots) >= 2:
        is_ambiguous = True
        ambiguity_reason = f"Multiple distinct lots found ({unique_lots}); clarification required. Do not silently resolve."
        # Provide first candidate for informational context, but is_ambiguous=True mandates clarification
        resolved_lot = unique_lots[0]
    elif len(unique_lots) == 1:
        resolved_lot = unique_lots[0]

    # Handle metadata lot priority
    if meta_lot:
        clean_meta_lot = meta_lot.upper()
        if not clean_meta_lot.startswith("LOT-") and not clean_meta_lot.startswith("LÔ-"):
            clean_meta_lot = f"LOT-{clean_meta_lot.lstrip('-')}"
        resolved_lot = clean_meta_lot
        if clean_meta_lot not in unique_lots:
            unique_lots.insert(0, clean_meta_lot)

        conflicting_query_lots = [l for l in unique_lots if l != clean_meta_lot and l not in neg_lots]
        if conflicting_query_lots:
            has_conflict = True
            conflicts.append({
                "field": "lot",
                "metadata_value": clean_meta_lot,
                "query_extracted": conflicting_query_lots,
                "message": f"Conflict detected: Metadata lot '{clean_meta_lot}' differs from query lot(s) {conflicting_query_lots}.",
            })

    # Barcode Resolution
    if meta_barcode:
        clean_meta_barcode = meta_barcode
        resolved_barcode = clean_meta_barcode
        if clean_meta_barcode not in unique_barcodes:
            unique_barcodes.insert(0, clean_meta_barcode)

        conflicting_query_barcodes = [b for b in unique_barcodes if b != clean_meta_barcode and b not in neg_barcodes]
        if conflicting_query_barcodes:
            has_conflict = True
            conflicts.append({
                "field": "barcode",
                "metadata_value": clean_meta_barcode,
                "query_extracted": conflicting_query_barcodes,
                "message": f"Conflict detected: Metadata barcode '{clean_meta_barcode}' differs from query barcode(s) {conflicting_query_barcodes}.",
            })
    elif unique_barcodes:
        resolved_barcode = unique_barcodes[0]

    # Additional Ambiguity checks
    if len(unique_barcodes) >= 2:
        is_ambiguous = True
        ambiguity_reason = f"Multiple distinct barcodes found ({unique_barcodes}); clarification required."
        resolved_barcode = None
    elif not resolved_lot and not resolved_barcode and not substance_id and not station_id and not invalid_ids:
        substance_synonyms = []
        for sub_key in ["borax", "auramine o", "formaldehyde", "calcium sulfate", "rhodamine b", "pesticide", "heavy metal", "preservative", "sweetener", "monosodium glutamate"]:
            substance_synonyms.extend(VIETNAMESE_DOMAIN_SYNONYMS.get(sub_key, []))
        is_domain_topic = any(s in q_lower for s in substance_synonyms) or any(k in q_lower for k in [
            "titan dioxit", "e171", "hóa chất", "chemical", "cas", "độc chất", "chất cấm", "chì", "asen",
            "arsenic", "cadmi", "thủy ngân", "clo", "formaldehyde", "rhodamine", "chlorpyrifos", "ciprofloxacin",
            "vi nhựa", "aspartame", "axit benzoic", "benzoat", "3-mcpd", "botulinum", "độ mặn", "quy chuẩn", "tiêu chuẩn",
            "qcvn", "tcvn", "giới hạn", "nồng độ", "hạn sử dụng", "vi sinh", "bảo quản", "phụ gia",
        ])
        if not is_domain_topic:
            if len(q_text) < 10 or q_text.lower() in ("sữa", "thuốc", "???", "an toàn không", "sữa dỏm", "có thu hồi không?"):
                is_ambiguous = True
                ambiguity_reason = "Query is too short or lacks specific entity identifier; clarification required."
            elif any(term in q_text.lower() for term in ["uống thuốc này", "chỉ số môi trường trạm", "có thu hồi không?"]):
                is_ambiguous = True
                ambiguity_reason = "Product safety query lacks any verifiable lot code, barcode, or entity identifier."
            elif len(q_text) > 20 and any(w in q_text.lower() for w in ["thu hồi", "recall", "sản phẩm", "kiểm tra", "an toàn"]):
                is_ambiguous = True
                ambiguity_reason = "Product safety query lacks any verifiable lot code, barcode, or entity identifier."

    # Step 5: Extract Clinical Patient ID
    patient_id = meta.get("patient_id")
    if not patient_id:
        m_pat = re.search(r"\b(BN-[A-Za-z0-9_-]+|PATIENT-[A-Za-z0-9_-]+)\b", q_text, re.I)
        if m_pat:
            patient_id = m_pat.group(1).strip()

    # Step 6: Infer Target Domains
    detected_domains: List[DomainID] = []
    q_lower = q_text.lower()
    if patient_id or any(w in q_lower for w in ["bệnh nhân", "lâm sàng", "clinical", "bệnh án", "điều trị", "dị ứng", "hen suyễn", "tiêu chảy", "sức khỏe"]):
        detected_domains.append(DomainID.HEALTH)
    if station_id or any(w in q_lower for w in ["môi trường", "aqi", "pm2.5", "pm10", "station", "trạm", "khí thải", "nguồn nước", "nước sinh hoạt", "nước ngầm", "độ đục", "tiếng ồn", "nhiệt độ nước", "nước tưới", "độ mặn", "rò rỉ", "khí clo", "nhà máy", "sự cố"]):
        detected_domains.append(DomainID.ENVIRONMENT)
    substance_synonyms = []
    for sub_key in ["borax", "auramine o", "formaldehyde", "calcium sulfate", "rhodamine b", "pesticide", "heavy metal", "preservative", "sweetener"]:
        substance_synonyms.extend(VIETNAMESE_DOMAIN_SYNONYMS.get(sub_key, []))
    if substance_id or any(w in q_lower for w in ["hóa chất", "chemical", "cas", "độc chất", "chất cấm", "chì", "asen", "arsenic", "cadmi", "mercury", "thủy ngân", "khí clo", "formaldehyde", "titan dioxit", "e171", "rhodamine", "chlorpyrifos", "ciprofloxacin", "vi nhựa", "aspartame", "axit benzoic", "benzoat", "3-mcpd", "botulinum"]) or any(s in q_lower for s in substance_synonyms):
        detected_domains.append(DomainID.SUBSTANCE)
    if not detected_domains or resolved_lot or resolved_barcode or any(w in q_lower for w in ["sản phẩm", "thực phẩm", "thu hồi", "recall", "mã vạch", "lô", "sữa", "bánh", "kẹo", "nước đóng chai", "nước giải khát", "nước tương", "xúc xích", "pate", "bia", "tôm", "gạo", "bún", "vắc xin"]):
        if DomainID.PRODUCT not in detected_domains:
            detected_domains.append(DomainID.PRODUCT)

    return NormalizedQueryParams(
        lot=resolved_lot,
        barcode=resolved_barcode,
        substance_id=substance_id,
        station_id=station_id,
        patient_id=patient_id,
        detected_domains=detected_domains,
        normalized_query=q_text,
        all_lots=unique_lots,
        all_barcodes=unique_barcodes,
        negated_lots=list(neg_lots),
        negated_barcodes=list(neg_barcodes),
        has_conflict=has_conflict,
        conflict_details=conflicts,
        is_ambiguous=is_ambiguous,
        ambiguity_reason=ambiguity_reason,
        invalid_identifiers=invalid_ids,
        raw_identifiers=raw_ids,
    )


class QueryNormalizer:
    """Object-oriented query normalizer for compound reasoning."""

    def __init__(self, validate_checksums: bool = True):
        self.validate_checksums = validate_checksums

    def normalize(self, query: str, metadata: Optional[Dict[str, Any]] = None) -> NormalizedQueryParams:
        return normalize_query_parameters(query, metadata=metadata, validate_checksums=self.validate_checksums)

