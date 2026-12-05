# TERRA TRACE — PHASE 17.2.2: TASK 4 REPORT
## CAS REGISTRY NUMBER & GTIN BARCODE CHECKSUM VERIFICATION

**Auditor / Verification Lead:** Principal AI Systems Architect & Chemical Informatics Engineer  
**Date:** 2026-11-20  
**Target Module:** `packages/agents/query_normalizer.py`  
**Test Suites:**
- `tests/phase17_2_2/test_barcode_validation.py` (21 tests)
- `tests/phase17_2_2/test_cas_validation.py` (18 tests)  
**Status:** **100% PASS (39/39)**

---

### 1. Mathematical Algorithms Implemented

#### 1.1 GS1 Modulo-10 Checksum Algorithm (`validate_gtin_checksum`)
Applicable to GTIN-8 (EAN-8), GTIN-12 (UPC-A), GTIN-13 (EAN-13), and GTIN-14.
- **Rule:** Moving right-to-left from the digit immediately preceding the check digit, alternating weights of 3 and 1 are applied.
- **Formula:**
  $$\text{Sum} = \sum_{k=1}^{N-1} d_k \cdot w_k$$
  $$\text{Expected Check Digit} = (10 - (\text{Sum} \bmod 10)) \bmod 10$$
- If the final digit equals the expected check digit, the GTIN is mathematically valid.

#### 1.2 Official CAS Registry Number Checksum Algorithm (`validate_cas_checksum`)
Applicable to chemical substance identifiers of format $N_{1..7}-N_{2}-R$.
- **Rule:** The number has three hyphen-delimited numeric segments. Let $R$ be the final check digit. Moving right-to-left through the preceding digits, each digit $d_i$ is multiplied by its 1-based position weight $i \in \{1, 2, \dots, M\}$.
- **Formula:**
  $$R = \left(\sum_{i=1}^M i \cdot d_i\right) \bmod 10$$
- **Prefix Normalization:** Any prefix such as `CAS `, `cas:`, `cas-` is stripped, guaranteeing clean canonical formatting.

---

### 2. Implementation Details in `packages/agents/query_normalizer.py`

```python
def validate_gtin_checksum(barcode_str: str) -> bool:
    if not barcode_str or not barcode_str.isdigit() or len(barcode_str) not in (8, 12, 13, 14):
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
    if not cas_str:
        return False, None
    clean = re.sub(r"^(?:CAS[\s:#-]*)?", "", cas_str.strip(), flags=re.IGNORECASE).strip()
    m = re.match(r"^(\d{2,7})-(\d{2})-(\d)$", clean)
    if not m:
        return False, None
    part1, part2, check_digit_str = m.groups()
    check_digit = int(check_digit_str)
    all_digits = [int(c) for c in (part1 + part2)]
    all_digits.reverse()
    total = sum(d * (i + 1) for i, d in enumerate(all_digits))
    if total % 10 == check_digit:
        return True, f"{part1}-{part2}-{check_digit}"
    return False, None
```

---

### 3. Verification & Adversarial Test Evidence

#### 3.1 Barcode GTIN Results (`test_barcode_validation.py`)
- Standard Vietnamese EAN-13 `8935049500018`: **VALID**
- EAN-13 with calculated check digit `8931111111113`: **VALID**
- EAN-8 `12345670`: **VALID**
- UPC-A (12 digits) `012345678905`: **VALID**
- GTIN-14 `10012345678902`: **VALID**
- Invalid check digits (`8935049500019`, `8931111111111`, `12345671`, `012345678904`): **REJECTED** into `invalid_identifiers`
- Invalid lengths (7, 9, 10, 11, 15 digits) & non-numeric strings: **REJECTED**

#### 3.2 CAS Registry Number Results (`test_cas_validation.py`)
- Formaldehyde `50-00-0`: **VALID**
- Arsenic `7440-38-2`: **VALID**
- Water `7732-18-5`: **VALID**
- Ethanol `64-17-5`: **VALID**
- Caffeine `58-08-2`: **VALID**
- Corrupted check digits (`50-00-9`, `7440-38-9`): **REJECTED** into `invalid_identifiers`
- Prefix stripping (`CAS 50-00-0`, `cas: 7440-38-2`, `CAS-64-17-5`): Canonical string returned without `"cas"` prefix
- Malformed syntax (`50000`, `50-0-0`, `123-4567-8`): **REJECTED**

Total tests passed: **39 / 39 (100%)**.
