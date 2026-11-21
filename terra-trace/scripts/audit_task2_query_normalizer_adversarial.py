import sys
sys.path.insert(0, '.')
from packages.agents.query_normalizer import normalize_query_parameters

scenarios = [
    ("1. Valid lot code", "Kiem tra lo LOT-TH-2026-088", None),
    ("2. Lot in negation", "Khong kiem tra lo LOT-OLD-999, hay kiem tra lo LOT-NEW-111", None),
    ("3. Lot in quotes", 'Vui long xem xet lo "LOT-QUOTED-456"', None),
    ("4. Conflicting lots", "Kiem tra ca hai lo LOT-A-123 va lo LOT-B-999", None),
    ("5. Valid barcode (EAN-13)", "Tra cuu ma vach 8934567890123", None),
    ("6. Barcode wrong checksum", "Tra cuu ma vach 8934567890128", None),
    ("7. Valid CAS number", "Kiem tra chat formaldehyde CAS 50-00-0", None),
    ("8. CAS wrong checksum", "Kiem tra chat formaldehyde CAS 50-00-9", None),
    ("9. Metadata differs from query", "Kiem tra lo LOT-QUERY-2", {"lot": "LOT-META-1"}),
    ("10. Metadata missing fields", "Kiem tra lo LOT-TH-01", {}),
    ("11. Multiple identifier types", "Kiem tra lo LOT-TH-2026-088 ma vach 8934567890123 CAS 50-00-0 tram STATION-HN-01", None),
    ("12. Random string resembling ID", "Tieu chuan ISO 9001:2015 ngay 20/11/2026 gia 150.000 dong sdt 0912345678", None),
    ("13. Vietnamese no accents", "Kiem tra lo sua LOT-TH-2026-088 chat luong the nao", None),
    ("14. Vietnamese with accents", "Kiểm tra lô sữa LOT-TH-2026-088 chất lượng thế nào", None),
    ("15. English query", "Please verify batch LOT-TH-2026-088 for any recall notices", None),
    ("16. Query without identifiers", "Xin chao, thoi tiet hom nay the nao?", None),
]

for name, q, meta in scenarios:
    res = normalize_query_parameters(q, meta)
    print(f"=== {name} ===")
    print(f"  lot: {res.lot}")
    print(f"  barcode: {res.barcode}")
    print(f"  substance_id: {res.substance_id}")
    print(f"  station_id: {res.station_id}")
    print(f"  all_lots: {res.all_lots}")
    print(f"  negated_lots: {res.negated_lots}")
    print(f"  has_conflict: {res.has_conflict}")
    print(f"  is_ambiguous: {res.is_ambiguous}")
    print(f"  ambiguity_reason: {res.ambiguity_reason}")
    print()
